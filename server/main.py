"""FitStars web and TV entry point."""
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

import jwt
import qrcode
from fastapi import FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from qrcode.image.svg import SvgPathImage
from starlette.middleware.base import BaseHTTPMiddleware

from .contracts import MediaSigner
from .media import HetznerSigner
from .pairing import PairingExpired, PairingThrottled, SQLitePairings, TvConnection
from .profile import NO_STORE, Profiles, profile_router
from .tv_api import SnapshotCatalogue, media_link, tv_router

_LOGIN_HTML = """\
<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Вход — FitStars</title>
<style>
  *, *::before, *::after {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 1rem;
    min-height: 100dvh;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #f0faf9;
    font: 16px/1.5 system-ui, -apple-system, sans-serif;
  }}
  .login-card {{
    width: 100%;
    max-width: 360px;
    padding: 2rem;
    background: #fff;
    border-radius: 12px;
    box-shadow: 0 2px 16px #0d948820;
  }}
  h1 {{ margin: 0 0 1.5rem; font-size: 1.25rem; color: #134e4a; }}
  label {{ display: block; font-size: .875rem; color: #555; margin-bottom: .25rem; }}
  input {{
    display: block; width: 100%; padding: .625rem .75rem;
    border: 1px solid #d1d5db; border-radius: 6px;
    font-size: 1rem; margin-bottom: 1rem;
    outline: none; transition: border-color .15s;
  }}
  input:focus {{ border-color: #0d9488; }}
  button {{
    width: 100%; padding: .75rem;
    background: #0d9488; color: #fff;
    border: none; border-radius: 6px;
    font-size: 1rem; cursor: pointer;
    transition: background .15s;
  }}
  button:hover {{ background: #0f766e; }}
  .err {{ color: #dc2626; font-size: .875rem; margin-bottom: 1rem; }}
  .tv-download {{
    margin-top: 1.5rem;
    padding-top: 1rem;
    border-top: 1px solid #d1d5db;
    text-align: center;
  }}
  .tv-download h2 {{ margin: 0; font-size: 1rem; color: #134e4a; }}
  .tv-download svg {{ display: block; width: 9rem; height: auto; margin: auto; }}
  .tv-download a {{ color: #0f766e; }}
</style>
</head>
<body>
<main class="login-card">
<form method="post" action="/login">
  <h1>🏋️ FitStars</h1>
  {error}
  {continuation}
  <label for="email">Логин или email</label>
  <input id="email" name="email" type="text" autocomplete="username" autocapitalize="none" required>
  <label for="password">Пароль</label>
  <input id="password" name="password" type="password" autocomplete="current-password" required>
  <button type="submit">Войти</button>
</form>
{tv_download}
</main>
{script}
</body>
</html>"""

_COOKIE = "fitstars_token"
_DAYS = 30
_PAIR_URL = "/tv/pair"
_TV_UPDATES = "/updates/tv/"
_TV_DOWNLOAD = f"{_TV_UPDATES}download"
_TV_APK_NAME = re.compile(r"fitstars-tv-[1-9][0-9]{0,9}\.apk")
_REMEMBER_CODE = """<script>
try {
  const code = location.hash.slice(1);
  if (/^[0-9]{8}$/.test(code)) {
    sessionStorage.setItem('tv-pairing', code);
    history.replaceState(null, '', location.pathname + location.search);
  }
  const input = document.getElementById('pair-code');
  if (input) input.value = sessionStorage.getItem('tv-pairing') || '';
} catch (_) {}
</script>"""


def _web_passwords(owner: str, password: str) -> dict[str, bytes]:
    try:
        additional = json.loads(os.getenv("FITSTARS_WEB_USERS_JSON") or "{}")
    except ValueError:
        raise ValueError("FITSTARS_WEB_USERS_JSON must be a JSON object of logins and passwords") from None
    if not isinstance(additional, dict) or owner in additional or any(
        not name or not isinstance(value, str) or not value
        for name, value in additional.items()
    ):
        raise ValueError("Invalid additional web accounts in FITSTARS_WEB_USERS_JSON")
    return {name: value.encode() for name, value in {**additional, owner: password}.items()}


class _AuthMiddleware(BaseHTTPMiddleware):
    _public = {"/login", "/health", "/favicon.ico"}

    def __init__(self, app, secret: str, owner: str, accounts: frozenset[str]):
        super().__init__(app)
        self.secret = secret
        self.owner = owner
        self.accounts = accounts

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in self._public or path.startswith("/api/tv/v1/") or path.startswith("/updates/tv/"):
            return await call_next(request)
        try:
            claims = jwt.decode(request.cookies.get(_COOKIE, ""), self.secret,
                                algorithms=["HS256"], options={"require": ["exp"]})
            account = claims.get("sub", self.owner)
        except jwt.InvalidTokenError:
            account = None
        if account in self.accounts:
            request.state.account = account
            response = await call_next(request)
            if not path.startswith("/assets/"):
                response.headers.update(NO_STORE)
            return response
        if path.startswith(("/media/", "/api/")) or request.method not in {"GET", "HEAD"}:
            return Response(status_code=401, headers=NO_STORE)
        dest = "/login?next=pair" if path == _PAIR_URL else "/login"
        return RedirectResponse(dest, status_code=302, headers=NO_STORE)


def _login_page(error: str = "", *, tv_download: str = "", pair: bool = False,
                status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(
        _LOGIN_HTML.format(
            error=error,
            continuation='<input type="hidden" name="next" value="pair">' if pair else "",
            tv_download=tv_download,
            script=_REMEMBER_CODE if pair else "",
        ),
        status_code=status_code,
        headers=NO_STORE,
    )


def _published_file(path: Path) -> bool:
    return not path.is_symlink() and path.is_file()


def _latest_tv_apk(updates_dir: Path) -> str | None:
    feed = updates_dir / "latest.json"
    try:
        if not _published_file(feed):
            return None
        release = json.loads(feed.read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(release, dict):
        return None
    version = release.get("version_code")
    if type(version) is not int or not 1 <= version <= 9_999_999_999:
        return None
    filename = f"fitstars-tv-{version}.apk"
    path = f"{_TV_UPDATES}{filename}"
    if release.get("apk_path") == path and _published_file(updates_dir / filename):
        return path
    return None


def _csrf(secret: str, token: str) -> str:
    return hmac.digest(secret.encode(), f"tv-pair:{token}".encode(), hashlib.sha256).hex()


def _pair_page(body: str) -> HTMLResponse:
    return HTMLResponse(
        """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FitStars TV</title><link rel="stylesheet" href="/assets/style.css">
<style>
  .tv-form { display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; }
  .tv-form input, .tv-page button { font: inherit; padding: .5rem .75rem; border-radius: var(--radius);
    border: 1px solid var(--border-strong); }
  .tv-form input { width: 10ch; color: var(--text); background: var(--surface); }
  .tv-page button { cursor: pointer; color: var(--primary); background: var(--surface); }
  .tv-page button:hover { background: var(--primary-tint); }
  .tv-history { list-style: none; padding: 0; }
  .tv-history p { margin: .35rem 0; overflow-wrap: anywhere; }
  .tv-history form { margin-top: .75rem; }
</style></head><body><div class="page tv-page"><header><nav class="sections-nav" aria-label="Навигация">
<a href="/">← Каталог</a></nav><h1>Подключение FitStars TV</h1></header>"""
        f'<main>{body}</main></div></body></html>',
        headers=NO_STORE | {"Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"},
    )


def _time(timestamp: float) -> str:
    value = datetime.fromtimestamp(timestamp, timezone.utc)
    return f'<time datetime="{value.isoformat()}">{value:%d.%m.%Y %H:%M:%S} UTC</time>'


def _connection_row(connection: TvConnection, csrf: str) -> str:
    if connection.active:
        status = (
            '<p>Статус: подключён</p>'
            f'<form method="post" action="/tv/sessions/{escape(connection.id)}/revoke">'
            f'<input type="hidden" name="csrf" value="{csrf}"><button>Отключить ТВ</button></form>'
        )
    elif connection.disconnected is not None:
        actor = escape(connection.disconnected_by or "неизвестно")
        source = " (на ТВ)" if connection.source == "tv" else ""
        status = f'<p>Отключение: {_time(connection.disconnected)}</p><p>Отключил: {actor}{source}</p>'
    elif connection.expires <= datetime.now(timezone.utc).timestamp():
        status = f'<p>Срок подключения истёк: {_time(connection.expires)}</p>'
    else:
        status = '<p>Отключение не записано</p>'
    return (
        f'<li class="block"><h3>ТВ · {escape(connection.id[-8:])}</h3>'
        f'<p>Подключение: {_time(connection.connected)}</p>'
        f'<p>Подключил: {escape(connection.connected_by or "неизвестно")}</p>{status}</li>'
    )


def create_app(
    *,
    secret: str | None = None,
    user: str | None = None,
    password: str | None = None,
    state_dir: Path | None = None,
    release_dir: Path | None = None,
    updates_dir: Path | None = None,
    fixture_path: Path | None = None,
    media_keys: dict[str, str] | None = None,
    signer: MediaSigner | None = None,
    secure_cookies: bool = True,
) -> FastAPI:
    secret = secret if secret is not None else os.environ["JWT_SECRET"]
    user = user if user is not None else os.environ["GC_EMAIL"]
    password = password if password is not None else os.environ["GC_PASSWORD"]
    passwords = _web_passwords(user, password)
    state_dir = state_dir or Path(os.getenv("FITSTARS_STATE_DIR", "offline/state"))
    release_dir = (release_dir or Path(os.getenv("FITSTARS_RELEASE_DIR", "offline/release"))).resolve()
    updates_dir = (updates_dir or Path(os.getenv("FITSTARS_UPDATES_DIR", "offline/updates"))).resolve()
    snapshot = fixture_path or release_dir / "tv.json"
    catalogue = SnapshotCatalogue.load(snapshot, release_dir / "media.json", media_keys)
    if signer is None and (base := os.getenv("S3_MEDIA_BASE_URL")):
        signer = HetznerSigner(base, os.environ["S3_ACCESS_KEY"], os.environ["S3_SECRET_KEY"])
    pairings = SQLitePairings(state_dir / "tv.sqlite3")
    profiles = Profiles(state_dir / "profiles.sqlite3", release_dir / "profile.json")

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    accounts = frozenset(passwords)
    app.add_middleware(_AuthMiddleware, secret=secret, owner=user, accounts=accounts)
    app.include_router(tv_router(catalogue, pairings, signer, profiles, accounts))

    def csrf_token(request: Request) -> str:
        return _csrf(secret, request.cookies[_COOKIE])

    app.include_router(profile_router(profiles, lambda request: request.state.account, csrf=csrf_token))

    qr = qrcode.make(f"https://fitness.miveralta.ru{_TV_DOWNLOAD}", image_factory=SvgPathImage)
    download_block = (
        '<section class="tv-download"><h2>FitStars для Android TV</h2>'
        f'<div aria-hidden="true">{qr.to_string().decode()}</div>'
        f'<a href="{_TV_DOWNLOAD}" download>Скачать APK</a></section>'
    )

    def tv_download_section() -> str:
        return download_block if _latest_tv_apk(updates_dir) else ""

    @app.get("/login", response_class=HTMLResponse)
    def login_page(next: str = ""):
        return _login_page(pair=next == "pair", tv_download=tv_download_section())

    @app.post("/login")
    def login(email: str = Form(...), password_input: str = Form(alias="password"),
              next: str = Form("")):
        expected = passwords.get(email)
        if expected is None or not secrets.compare_digest(password_input.encode(), expected):
            return _login_page('<p class="err">Неверный логин или пароль.</p>',
                               tv_download=tv_download_section(), pair=next == "pair", status_code=401)
        token = jwt.encode(
            {"sub": email, "exp": datetime.now(timezone.utc) + timedelta(days=_DAYS),
             "jti": secrets.token_urlsafe(16)},
            secret, algorithm="HS256",
        )
        response = RedirectResponse(_PAIR_URL if next == "pair" else "/", status_code=303, headers=NO_STORE)
        response.set_cookie(_COOKIE, token, httponly=True, secure=secure_cookies,
                            samesite="lax", max_age=_DAYS * 86400)
        return response

    @app.get(_PAIR_URL, response_class=HTMLResponse)
    def pair_page(request: Request, page: int = Query(1, ge=1, le=1_000_000)):
        csrf = _csrf(secret, request.cookies[_COOKIE])
        history = ""
        if request.state.account == user:
            size = 100
            connections = pairings.history((page - 1) * size, size + 1)
            rows = "".join(_connection_row(connection, csrf) for connection in connections[:size])
            previous = f'<a href="?page={page - 1}">Назад</a>' if page > 1 else ""
            following = f'<a href="?page={page + 1}">Далее</a>' if len(connections) > size else ""
            nav = f'<nav class="pagination">{previous}{following}</nav>' if previous or following else ""
            history = (
                '<section><h2>История подключений</h2>'
                + (f'<ul class="tv-history">{rows}</ul>' if rows else '<p>Нет записей.</p>')
                + nav + '</section>'
            )
        return _pair_page(
            '<form class="tv-form" method="post" action="/tv/pair">'
            f'<input type="hidden" name="csrf" value="{csrf}">'
            '<label for="pair-code">Код с экрана ТВ</label> '
            '<input name="code" id="pair-code" inputmode="numeric" pattern="[0-9]{8}" required> '
            '<button>Подтвердить подключение</button></form>'
            f'{history}{_REMEMBER_CODE}'
        )

    def check_csrf(request: Request, csrf: str) -> None:
        if not secrets.compare_digest(csrf.encode(), csrf_token(request).encode()):
            raise HTTPException(403, headers=NO_STORE)

    @app.post("/logout", status_code=204)
    def logout(request: Request):
        check_csrf(request, request.headers.get("X-FitStars-CSRF", ""))
        response = Response(status_code=204, headers=NO_STORE)
        response.delete_cookie(_COOKIE, secure=secure_cookies, httponly=True, samesite="lax")
        return response

    @app.post(_PAIR_URL)
    def approve(request: Request, code: str = Form(...), csrf: str = Form("")):
        check_csrf(request, csrf)
        try:
            pairings.approve(code if re.fullmatch(r"[0-9]{8}", code) else "", request.state.account)
        except PairingExpired:
            raise HTTPException(410, headers=NO_STORE) from None
        except PairingThrottled:
            raise HTTPException(429, headers=NO_STORE | {"Retry-After": "600"}) from None
        return _pair_page("<p>Готово. Вернитесь к телевизору.</p><p><a href=\"/tv/pair\">К подключению ТВ</a></p>"
                          "<script>sessionStorage.removeItem('tv-pairing');</script>")

    @app.post("/tv/sessions/{session_id}/revoke")
    def revoke(request: Request, session_id: str, csrf: str = Form("")):
        if request.state.account != user:
            raise HTTPException(403, headers=NO_STORE)
        check_csrf(request, csrf)
        if not pairings.revoke(session_id, request.state.account, source="web"):
            raise HTTPException(404, headers=NO_STORE)
        return RedirectResponse(_PAIR_URL, status_code=303, headers=NO_STORE)

    @app.get("/media/{media_id}")
    def web_media(media_id: str):
        result = media_link(catalogue, signer, media_id, tv_only=False)
        return RedirectResponse(result.url, status_code=307, headers=NO_STORE)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get(_TV_DOWNLOAD, include_in_schema=False)
    def download_tv_apk():
        path = _latest_tv_apk(updates_dir)
        if path is None:
            raise HTTPException(404, headers=NO_STORE)
        return RedirectResponse(path, headers=NO_STORE)

    @app.get(f"{_TV_UPDATES}{{filename:path}}", include_in_schema=False)
    def tv_update(filename: str):
        if filename == "latest.json":
            content_type, headers = "application/json", NO_STORE
        elif _TV_APK_NAME.fullmatch(filename):
            content_type = "application/vnd.android.package-archive"
            headers = {"Cache-Control": "public, max-age=31536000, immutable"}
        else:
            raise HTTPException(404)
        path = updates_dir / filename
        if not _published_file(path):
            raise HTTPException(404)
        return FileResponse(path, media_type=content_type, headers=headers)

    web_root = release_dir / "site"
    if (web_root / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_root, html=True), name="static")
    else:
        @app.get("/", response_class=HTMLResponse)
        def not_ready():
            return "<html><body><h2>Сайт готовится к работе. Зайдите позже.</h2></body></html>"

    return app
