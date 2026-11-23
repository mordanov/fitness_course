"""Render the whole static site in OUTPUT_DIR from the manifest only."""

import shutil
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader

from config import OUTPUT_DIR
from fitstars.html import rewrite_html
from fitstars.manifest import Manifest
from fitstars.models import Item

_TMPL = Path(__file__).parent.parent / "templates"
_STATIC = ("style.css", "favicon.svg", "favicon-32.png", "apple-touch-icon.png")
TITLES = {"programs": "Программы", "courses": "Курсы", "recipes": "Рецепты", "blog": "Блог"}
_TEMPLATE = {"blog": "article.html", "recipes": "recipe.html", "courses": "pack.html", "programs": "pack.html"}


class Media:
    """Resolves source URLs of one item to S3 URLs of uploaded assets."""

    def __init__(self, item: Item, s3_base: str):
        self.assets = item.get("assets") or {}
        self.base = s3_base

    def _url(self, aid: str) -> str | None:
        a = self.assets.get(aid)
        return f"{self.base}/{a['s3_key']}" if a and a.get("status") == "done" else None

    def img(self, url: str) -> str:
        return self._url(url) or url

    def video(self, aid: str) -> str | None:
        return self._url(aid)


class Links:
    """Maps fitstars.ru URLs to local pages that exist in the manifest."""

    def __init__(self, manifest: Manifest):
        self.ok = {k for k, v in manifest.items.items() if v.get("status") == "ok"}

    def local(self, url: str, root: str) -> str | None:
        parts = [p for p in urlparse(url).path.split("/") if p]
        if len(parts) >= 2 and parts[0] in ("recipes", "courses", "programs", "blog"):
            section, slug = parts[0], parts[-1] if parts[0] == "blog" else parts[1]
            key = f"{section}/{slug}"
            if section in ("courses", "programs") and len(parts) >= 4 and parts[2] == "training":
                key = f"{key}/{parts[3]}"
            if key in self.ok:
                return f"{root}{key}/index.html"
        return None


def _write(env: Environment, tmpl: str, out: Path, **ctx) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(env.get_template(tmpl).render(**ctx), encoding="utf-8")


def render_site(manifest: Manifest, s3_base: str, out_dir: Path = OUTPUT_DIR) -> int:
    env = Environment(loader=FileSystemLoader(str(_TMPL)), autoescape=True)
    links = Links(manifest)
    items = manifest.items
    (out_dir / "assets").mkdir(parents=True, exist_ok=True)
    for name in _STATIC:
        shutil.copy(_TMPL / name, out_dir / "assets" / name)

    def html(item: Item, m: Media, value: str, root: str) -> str:
        return rewrite_html(value, m.img, lambda u: links.local(u, root))

    pages = 0
    sections = []
    for section in TITLES:
        keys = [k for k in manifest.order.get(section, []) if k in items]
        if not keys:
            continue
        cards, cover = [], ""
        for key in keys:
            item = items[key]
            d, ok = item.get("data") or {}, item.get("status") == "ok"
            image = Media(item, s3_base).img(d.get("card_image", "")) if d.get("card_image") else ""
            cover = cover or (image if ok else "")
            cards.append({"href": f"{item['slug']}/index.html", "title": d.get("title") or item.get("title", ""),
                          "subtitle": d.get("subtitle", ""), "image": image, "locked": not ok})
        sections.append({"name": section, "title": TITLES[section], "count": len(keys), "cover": cover})
        _write(env, "section.html", out_dir / section / "index.html", root="../", title=TITLES[section], cards=cards)

        for key in keys:
            item = items[key]
            if item.get("status") != "ok":
                continue
            root, m, d = "../../", Media(item, s3_base), item["data"]
            ctx = dict(root=root, item=item, d=d, m=m, section_title=TITLES[section])
            if section == "blog":
                ctx["html"] = html(item, m, d.get("html", ""), root)
            elif section in ("courses", "programs"):
                ctx["html"] = html(item, m, d.get("description", ""), root)
                trainings = [{**t, "ok": items.get(f"{key}/{t['id']}", {}).get("status") == "ok"}
                             for t in d.get("trainings", [])]
                ctx["trainings"] = trainings
                pages += _render_trainings(env, out_dir, items, key, d, trainings, s3_base, links,
                                           TITLES[section])
            _write(env, _TEMPLATE[section], out_dir / key / "index.html", **ctx)
            pages += 1
        pages += 1

    _write(env, "index.html", out_dir / "index.html", root="", sections=sections)
    return pages + 1


def _render_trainings(env, out_dir, items, pack_key, pack, trainings, s3_base, links, section_title) -> int:
    ok = [t for t in trainings if t["ok"]]
    root = "../../../"
    for i, t in enumerate(ok):
        item = items[f"{pack_key}/{t['id']}"]
        m, d = Media(item, s3_base), item["data"]

        def h(v):
            return rewrite_html(v, m.img, lambda u: links.local(u, root))

        _write(env, "training.html", out_dir / pack_key / t["id"] / "index.html",
               root=root, item=item, d=d, m=m, pack=pack, section_title=section_title,
               attention=h(d.get("attention", "")), description=h(d.get("description", "")),
               steps_html=h(d.get("steps_html", "")),
               prev=ok[i - 1] if i > 0 else None, next=ok[i + 1] if i + 1 < len(ok) else None)
    return len(ok)
