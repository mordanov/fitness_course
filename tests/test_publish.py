import json

import pytest

from fitstars.manifest import Manifest
from fitstars.publish import publish
from server.tv_api import SnapshotCatalogue


def test_release_exposes_only_catalogue_pages_and_allowlisted_assets(tmp_path):
    manifest = Manifest(tmp_path / "manifest.json", {
        "programs/test": {
            "status": "ok", "slug": "test", "data": {
                "title": "Programme", "card_image": "cover",
                "trainings": [
                    {"id": "1", "title": "First"},
                    {"id": "2", "title": "Unavailable", "image": "list-preview"},
                    {"id": "3", "title": "No preview", "image": "failed-preview"},
                ],
            }, "assets": {
                "cover": {"status": "done", "s3_key": "img/cover.jpg"},
                "list-preview": {"status": "done", "s3_key": "img/list-preview.jpg"},
                "failed-preview": {"status": "failed", "s3_key": "img/failed.jpg"},
            },
        },
        "programs/test/1": {
            "status": "ok", "data": {"title": "First", "video": "vid", "card_image": "detail-preview"},
            "assets": {
                "vid": {"status": "done", "s3_key": "video/training.mp4"},
                "detail-preview": {"status": "done", "s3_key": "img/detail-preview.jpg"},
            },
        },
        "courses/locked": {"status": "locked", "slug": "locked", "data": {}},
        "recipes/test": {"status": "locked", "slug": "test", "data": {}},
        "blog/test": {"status": "locked", "slug": "test", "data": {}},
    }, {section: [key] for section, key in (
        ("programs", "programs/test"), ("courses", "courses/locked"),
        ("recipes", "recipes/test"), ("blog", "blog/test"),
    )})
    manifest.save()
    release = tmp_path / "release"
    publish(manifest, release)

    snapshot = json.loads((release / "tv.json").read_text())
    pack, = snapshot["packs"]
    assert pack["slug"] == "test"
    first, unavailable, no_preview = pack["trainings"]
    assert unavailable["video_media"] is None
    index = json.loads((release / "media.json").read_text())
    catalogue = SnapshotCatalogue.load(release / "tv.json", release / "media.json")
    assert catalogue.media_key(first["cover_media"], tv_only=True) == "img/detail-preview.jpg"
    assert catalogue.media_key(unavailable["cover_media"], tv_only=True) == "img/list-preview.jpg"
    assert no_preview["cover_media"] is None
    profile = json.loads((release / "profile.json").read_text())
    assert profile["history"]["programs/test/1"]["cover_media"] == first["cover_media"]
    assert index[first["video_media"]] == "video/training.mp4"
    assert index[pack["cover_media"]] == "img/cover.jpg"
    site = release / "site"
    assert f'/media/{first["video_media"]}' in (site / "programs/test/1/index.html").read_text()
    assert all((site / section / "index.html").is_file() for section in manifest.order)
    assert not (site / "manifest.json").exists()
    assert not (site / "media.json").exists()

    previous = release.resolve()
    manifest.items["programs/test"].pop("slug")
    with pytest.raises(KeyError):
        publish(manifest, release)
    assert release.resolve() == previous
