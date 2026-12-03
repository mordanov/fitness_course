import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
from fastapi.testclient import TestClient

from server.main import create_app


def test_login_cookie_is_secure_even_behind_a_tls_terminating_proxy(tmp_path):
    client = TestClient(create_app(
        secret="test-key-with-no-real-credentials", user="test", password="test",
        state_dir=tmp_path / "state", release_dir=tmp_path / "release",
    ), base_url="http://internal-backend", follow_redirects=False)
    response = client.post("/login", data={"email": "test", "password": "test"})
    assert response.status_code == 303
    assert "; Secure" in response.headers["set-cookie"]


def test_browser_approval_and_device_session_protect_catalogue(tmp_path):
    origin = "https://fitstars.example"
    app = create_app(
        secret="test-key-with-no-real-credentials",
        user="test@example.com",
        password="test-password",
        state_dir=tmp_path / "state",
        release_dir=tmp_path / "release",
        fixture_path=Path("server/tv_contract.json"),
    )
    tv = TestClient(app, base_url=origin, follow_redirects=False)
    browser = TestClient(app, base_url=origin, follow_redirects=False)
    packs = "/api/tv/v1/packs?section=programs"
    req = tv.post("/api/tv/v1/pairings").json()
    assert tv.get(packs).status_code == 401
    assert browser.post("/tv/pair", data={"code": req["code"]}).status_code == 401
    assert tv.post("/api/tv/v1/pairings/redeem", json={"device_secret": req["device_secret"]}).json() == {
        "state": "pending"
    }

    assert browser.post("/login", data={"email": "test@example.com", "password": "test-password"}).status_code == 303
    page = browser.get("/tv/pair")
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
    assert browser.post("/tv/pair", data={"code": req["code"], "csrf": "forged"}).status_code == 403
    assert browser.post("/tv/pair", data={"code": req["code"], "csrf": csrf}).status_code == 200
    redeemed = tv.post("/api/tv/v1/pairings/redeem", json={"device_secret": req["device_secret"]})
    assert redeemed.status_code == 200
    auth = {"Authorization": f"Bearer {redeemed.json()['token']}"}
    assert tv.get(packs, headers=auth).json()["items"][0]["slug"] == "fixture"
    assert tv.get("/api/tv/v1/packs/programs/fixture", headers=auth).json()["trainings"][0]["id"] == "1"
    assert tv.get("/api/tv/v1/packs?section=courses", headers=auth).json()["items"] == []
    assert tv.post("/api/tv/v1/pairings/redeem", json={"device_secret": req["device_secret"]}).status_code == 410


def test_additional_logins_can_pair_but_cannot_manage_shared_tv_sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("FITSTARS_WEB_USERS_JSON", '{"sasha":"test-sasha","luda":"test-luda"}')
    secret = "test-key-with-no-real-credentials"
    app = create_app(
        secret=secret, user="owner@example.test", password="test-owner",
        state_dir=tmp_path / "state", release_dir=tmp_path / "release",
    )
    with TestClient(app, base_url="https://fitstars.example", follow_redirects=False) as browser:
        assert 'type="email"' not in browser.get("/login").text
        assert browser.post("/login", data={"email": "sasha", "password": "test-luda"}).status_code == 401
        for username, password in (("luda", "test-luda"), ("sasha", "test-sasha")):
            assert browser.post("/login", data={"email": username, "password": password}).status_code == 303
            assert browser.get("/tv/pair").status_code == 200
        pairing = browser.post("/api/tv/v1/pairings").json()
        csrf = re.search(r'name="csrf" value="([^"]+)"', browser.get("/tv/pair").text)[1]
        assert browser.post("/tv/pair", data={"code": pairing["code"], "csrf": csrf}).status_code == 200
        assert browser.post("/api/tv/v1/pairings/redeem", json={
            "device_secret": pairing["device_secret"],
        }).status_code == 200
        assert "Отключить ТВ" not in browser.get("/tv/pair").text
        assert "История подключений" not in browser.get("/tv/pair").text

        assert browser.post("/login", data={"email": "owner@example.test", "password": "test-owner"}).status_code == 303
        owner_page = browser.get("/tv/pair").text
        assert 'rel="stylesheet" href="/assets/style.css"' in owner_page
        assert "История подключений" in owner_page and "Подключил: sasha" in owner_page
        assert re.search(r'<time datetime="[^"]+">[^<]+ UTC</time>', owner_page)
        revoke = re.search(r'action="(/tv/sessions/[^"]+/revoke)"', owner_page)[1]
        assert browser.post("/login", data={"email": "luda", "password": "test-luda"}).status_code == 303
        csrf = re.search(r'name="csrf" value="([^"]+)"', browser.get("/tv/pair").text)[1]
        assert browser.post(revoke, data={"csrf": csrf}).status_code == 403

        legacy = jwt.encode({"exp": datetime.now(timezone.utc) + timedelta(minutes=5)}, secret, algorithm="HS256")
        browser.cookies.clear()
        browser.cookies.set("fitstars_token", legacy)
        csrf = re.search(r'name="csrf" value="([^"]+)"', browser.get("/tv/pair").text)[1]
        assert browser.post(revoke, data={"csrf": csrf}).status_code == 303
        history = browser.get("/tv/pair").text
        assert "Подключил: sasha" in history and "Отключил: owner@example.test" in history
        assert history.count("<time ") == 2
        assert "Отключить ТВ" not in history
        assert browser.post(revoke, data={"csrf": csrf}).status_code == 404
