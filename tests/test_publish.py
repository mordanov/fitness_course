import json

import pytest

from fitstars.manifest import Manifest
from fitstars.publish import publish


def test_release_exposes_only_catalogue_pages_and_allowlisted_assets(tmp_path):
    manifest = Manifest(tmp_path / "manifest.json", {
        "programs/test": {
            "status": "ok", "slug": "test", "data": {
                "title": "Programme", "card_image": "cover",
                "trainings": [{"id": "1", "title": "First"}, {"id": "2", "title": "Unavailable"}],
            }, "assets": {"cover": {"status": "done", "s3_key": "img/cover.jpg"}},
        },
        "programs/test/1": {
            "status": "ok", "data": {"title": "First", "video": "vid"},
            "assets": {"vid": {"status": "done", "s3_key": "video/training.mp4"}},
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
    first, unavailable = pack["trainings"]
    assert unavailable["video_media"] is None
    index = json.loads((release / "media.json").read_text())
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
