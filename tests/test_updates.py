import hashlib
import json

from fastapi.testclient import TestClient

from server.main import create_app


def test_login_links_to_current_tv_apk_without_authentication(tmp_path):
    root = tmp_path / "updates"
    root.mkdir()
    client = TestClient(create_app(
        secret="test-key-with-no-real-credentials", user="test", password="test",
        state_dir=tmp_path / "state", release_dir=tmp_path / "release", updates_dir=root,
    ), follow_redirects=False)
    download = "/updates/tv/download"

    assert download not in client.get("/login").text

    for version in (2, 3):
        filename = f"fitstars-tv-{version}.apk"
        apk = f"fixture apk {version}".encode()
        (root / filename).write_bytes(apk)
        (root / "latest.json").write_text(json.dumps({
            "version_code": version, "apk_path": f"/updates/tv/{filename}",
            "sha256": hashlib.sha256(apk).hexdigest(),
        }))

        page = client.get("/login")
        assert f'href="{download}"' in page.text and "<svg" in page.text
        response = client.get(download)
        assert response.status_code == 307 and response.headers["cache-control"] == "no-store"
        assert response.headers["location"] == f"/updates/tv/{filename}"
        assert client.get(download, follow_redirects=True).content == apk

    failed_login = client.post("/login", data={"email": "test", "password": "wrong", "next": "pair"})
    assert failed_login.status_code == 401 and f'href="{download}"' in failed_login.text
    assert 'name="next" value="pair"' in failed_login.text
    assert client.get("/tv/pair").headers["location"] == "/login?next=pair"
    assert client.get("/").headers["location"] == "/login"

    (root / filename).unlink()
    assert download not in client.get("/login").text
    assert client.get(download).status_code == 404

    (root / "latest.json").write_text(json.dumps({
        "version_code": 2, "apk_path": "https://example.test/other.apk",
        "sha256": hashlib.sha256(apk).hexdigest(),
    }))
    assert client.get(download).status_code == 404


def test_update_feed_is_public_but_does_not_expose_other_files(tmp_path):
    root = tmp_path / "updates"
    root.mkdir()
    apk = b"fixture apk"
    (root / "fitstars-tv-2.apk").write_bytes(apk)
    (root / "private.json").write_text("{}")
    (root / "latest.json").write_text(json.dumps({
        "version_code": 2, "apk_path": "/updates/tv/fitstars-tv-2.apk",
        "sha256": hashlib.sha256(apk).hexdigest(),
    }))
    client = TestClient(create_app(
        secret="test-key-with-no-real-credentials", user="test", password="test",
        state_dir=tmp_path / "state", release_dir=tmp_path / "release", updates_dir=root,
    ), follow_redirects=False)
    feed = client.get("/updates/tv/latest.json")
    assert feed.status_code == 200 and feed.headers["cache-control"] == "no-store"
    assert client.get(feed.json()["apk_path"]).content == apk
    assert client.get("/updates/tv/private.json").status_code == 404
    assert client.get("/updates/tv/fitstars-tv-3.apk").status_code == 404
