from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from server.contracts import MediaLink
from server.main import create_app


def test_signing_requires_authentication_and_known_asset(tmp_path):
    class Storage:
        def sign(self, key: str) -> MediaLink:
            assert key == "video/fixture.mp4"
            return MediaLink(url="https://storage.example/fixture.mp4", expires_at=datetime.now(timezone.utc))

    app = create_app(
        secret="test-key-with-no-real-credentials",
        user="test@example.com",
        password="test-password",
        state_dir=tmp_path / "state",
        release_dir=tmp_path / "release",
        fixture_path=Path("server/tv_contract.json"),
        media_keys={"fixture-video": "video/fixture.mp4"},
        signer=Storage(),
    )
    client = TestClient(app, base_url="https://fitstars.example", follow_redirects=False)
    assert client.get("/api/tv/v1/media/fixture-video").status_code == 401
    assert client.get("/media/fixture-video").status_code == 401
    client.post("/login", data={"email": "test@example.com", "password": "test-password"})
    assert client.get("/media/unknown").status_code == 404
    response = client.get("/media/fixture-video")
    assert response.status_code == 307
    assert response.headers["location"] == "https://storage.example/fixture.mp4"
    assert response.headers["cache-control"] == "no-store"
