import re
from pathlib import Path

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
