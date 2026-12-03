import hashlib
import re
import sqlite3
import time

from fastapi.testclient import TestClient

from fitstars.manifest import Manifest
from fitstars.publish import publish
from server.main import create_app


def published_catalogue(tmp_path):
    items = {
        f"courses/course-{i}": {
            "status": "ok", "section": "courses", "slug": f"course-{i}",
            "data": {"title": f"Course {i}", "categories": ["Last"] if i == 101 else ["First"],
                     "trainings": [{"id": str(j), "title": f"Training {j}"} for j in range(1, 103)]
                     if i == 101 else []},
        } for i in range(102)
    }
    keys = list(items)
    for i in (1, 2):
        items[f"courses/course-101/{i}"] = {
            "status": "ok", "section": "courses", "slug": str(i),
            "data": {"title": f"Training {i}", "video": "vid"},
            "assets": {"vid": {"status": "done", "s3_key": f"video/{i}.mp4"}},
        }
    target = tmp_path / "release"
    publish(Manifest(tmp_path / "manifest.json", items, {"courses": keys}), target)
    return target


def test_catalogue_exposes_filter_and_tv_navigation(tmp_path):
    release = published_catalogue(tmp_path)
    index = (release / "site/courses/index.html").read_text()
    assert 'href="/tv/pair"' in index
    assert "Все категории" in index and "Last" in index
    assert index.count('class="card"') == 102
    assert '<template id="catalogue-items">' in index
    pack = (release / "site/courses/course-101/index.html").read_text()
    assert '<template id="catalogue-items">' in pack


def test_profiles_are_isolated_and_tv_records_the_exact_video(tmp_path, monkeypatch):
    monkeypatch.setenv("FITSTARS_WEB_USERS_JSON", '{"other":"test-other"}')
    release = published_catalogue(tmp_path)
    settings = dict(release_dir=release, state_dir=tmp_path / "state", user="owner",
                    password="test-pass", secret="test-key-with-no-real-credentials", secure_cookies=False)
    app = create_app(**settings)
    with TestClient(app) as web, TestClient(app) as other, TestClient(app) as tv:
        assert web.get("/api/profile/history", follow_redirects=False).status_code in (302, 401)
        assert web.post("/login", data={"email": "owner", "password": "test-pass"}).status_code == 200
        assert other.post("/login", data={"email": "other", "password": "test-other"}).status_code == 200
        assert web.get("/api/profile/history").status_code == 200
        pair = tv.post("/api/tv/v1/pairings").json()
        csrf = re.search(r'name="csrf" value="([^"]+)"', web.get("/tv/pair").text)[1]
        assert web.post("/tv/pair", data={"csrf": csrf, "code": pair["code"]}).status_code == 200
        token = tv.post("/api/tv/v1/pairings/redeem", json={"device_secret": pair["device_secret"]}).json()["token"]
        tv.headers["Authorization"] = f"Bearer {token}"
        prefix = "/api/tv/v1"
        assert tv.get(prefix + "/categories?section=courses").json()["categories"] == ["First", "Last"]
        filtered = tv.get(prefix + "/packs?section=courses&category=Last").json()
        assert [p["slug"] for p in filtered["items"]] == ["course-101"]
        favorite = {"key": "courses/course-101", "enabled": True}
        assert web.post("/api/profile/favorite", json=favorite).status_code == 403
        assert web.post("/api/profile/favorite", json=favorite,
                        headers={"X-FitStars-CSRF": csrf}).json() == {"enabled": True}
        assert tv.get(prefix + "/profile/favorites").json()["items"][0]["key"] == favorite["key"]
        assert not other.get("/api/profile/favorites").json()["items"]
        assert tv.post(prefix + "/profile/watch", json={"key": favorite["key"]}).status_code == 404
        for i in (1, 2, 1):
            assert tv.post(prefix + "/profile/watch", json={"key": f'{favorite["key"]}/{i}'}).status_code == 200
        history = web.get("/api/profile/history?limit=1").json()
        assert history["next_offset"] == 1
        assert history["items"][0]["href"] == "/courses/course-101/1/index.html"
        assert not other.get("/api/profile/history").json()["items"]
        assert tv.post(prefix + "/profile/favorite", json={**favorite, "enabled": False}).json() == {"enabled": False}
        assert not web.get("/api/profile/favorites").json()["items"]
        assert web.post("/logout").status_code == 403
        assert web.post("/logout", headers={"X-FitStars-CSRF": csrf}).status_code == 204
        assert web.get("/api/profile/history", follow_redirects=False).status_code in (302, 401)
        assert tv.get(prefix + "/profile/history").status_code == 200
        assert tv.post(prefix + "/logout").status_code == 204
        assert tv.get(prefix + "/profile/history").status_code == 401
    with TestClient(create_app(**settings)) as restarted:
        restarted.post("/login", data={"email": "owner", "password": "test-pass"})
        history = restarted.get("/api/profile/history").json()["items"]
        assert [item["training_id"] for item in history] == ["1", "2"]
        log = restarted.get("/tv/pair").text
        assert "Подключил: owner" in log and "Отключил: owner (на ТВ)" in log


def test_legacy_tv_sessions_keep_catalogue_without_access_to_any_profile(tmp_path):
    token = "test-legacy-token"
    with sqlite3.connect(tmp_path / "tv.sqlite3") as db:
        db.execute("CREATE TABLE session(id TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE, expires REAL NOT NULL)")
        db.execute("INSERT INTO session VALUES (?, ?, ?)",
                   ("legacy", hashlib.sha256(token.encode()).hexdigest(), time.time() + 60))
        db.execute("INSERT INTO session VALUES (?, ?, ?)", ("expired", "expired-digest", time.time() - 60))
    with TestClient(create_app(state_dir=tmp_path, release_dir=published_catalogue(tmp_path), user="owner",
                               password="test-pass", secret="test-key-with-no-real-credentials",
                               secure_cookies=False)) as client:
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/tv/v1/packs?section=courses", headers=headers).status_code == 200
        assert client.get("/api/tv/v1/profile/history", headers=headers).status_code == 409
        assert client.post("/api/tv/v1/pairings").status_code == 200
        client.post("/login", data={"email": "owner", "password": "test-pass"})
        history = client.get("/tv/pair").text
        assert history.count("Подключил: неизвестно") == 2
        assert "Срок подключения истёк" in history
        assert history.count("Отключить ТВ") == 1
