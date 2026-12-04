import hashlib
import json

from fastapi.testclient import TestClient

from server.main import create_app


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
