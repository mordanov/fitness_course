"""Publish a site and its private catalogue indexes from the local manifest."""
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from config import OUTPUT_DIR
from fitstars.manifest import Manifest
from fitstars.render import categories, render_site


def publish(manifest: Manifest, current: Path) -> int:
    current.parent.mkdir(parents=True, exist_ok=True)
    if current.exists() and not current.is_symlink():
        raise ValueError(f"{current} must be a release symlink")
    release = Path(tempfile.mkdtemp(prefix=".release-", dir=current.parent))
    pointer = release.with_suffix(".link")
    assets: dict[str, str] = {}

    def media_id(key: str) -> str:
        opaque = hashlib.sha256(key.encode()).hexdigest()
        assets[opaque] = key
        return opaque

    def published_asset(item: dict, asset_id: str | None) -> str | None:
        record = (item.get("assets") or {}).get(asset_id, {})
        return media_id(record["s3_key"]) if record.get("status") == "done" else None

    def asset(item: dict, field: str) -> str | None:
        return published_asset(item, (item.get("data") or {}).get(field))

    try:
        pages = render_site(manifest, release / "site", lambda key: f"/media/{media_id(key)}")
        packs, favorites, videos = [], {}, {}

        def entry(key, section, slug, title, *, cover=None, video=None, training=None, pack_title=None):
            return dict(key=key, section=section, slug=slug, title=title, cover_media=cover,
                        video_media=video, training_id=training, pack_title=pack_title, href=f"/{key}/index.html")

        for section in ("programs", "courses"):
            for key in manifest.order.get(section, []):
                item = manifest.items.get(key, {})
                if item.get("status") != "ok":
                    continue
                data = item["data"]
                slug = item["slug"]
                title = data.get("title") or slug
                cover = asset(item, "card_image")
                if section == "courses":
                    favorites[key] = entry(key, section, slug, title, cover=cover)
                if trailer := asset(item, "video"):
                    videos[key] = entry(key, section, slug, title, cover=cover, video=trailer)
                trainings = []
                for training in data.get("trainings", []):
                    training_id = str(training["id"])
                    detail = manifest.items.get(f"{key}/{training_id}", {})
                    training_key = f"{key}/{training_id}"
                    training_title = (detail.get("data") or {}).get("title") or training.get("title") or training_id
                    video = asset(detail, "video") if detail.get("status") == "ok" else None
                    preview = asset(detail, "card_image") or published_asset(item, training.get("image"))
                    if video:
                        videos[training_key] = entry(training_key, section, slug, training_title, cover=preview or cover,
                                                     video=video, training=training_id, pack_title=title)
                    trainings.append({
                        "id": training_id,
                        "title": training.get("title") or training_title,
                        "video_media": video,
                        "cover_media": preview,
                    })
                packs.append({
                    "section": section, "slug": slug, "title": title, "categories": categories(section, data),
                    "cover_media": cover, "trainings": trainings,
                })
        for key in manifest.order.get("recipes", []):
            item = manifest.items.get(key, {})
            if item.get("status") == "ok" and (video := asset(item, "video")):
                slug = item["slug"]
                videos[key] = entry(key, "recipes", slug, item["data"].get("title") or slug,
                                    cover=asset(item, "card_image"), video=video)
        (release / "tv.json").write_text(json.dumps({"schema_version": 1, "packs": packs}, ensure_ascii=False),
                                         encoding="utf-8")
        (release / "profile.json").write_text(
            json.dumps({"favorites": favorites, "history": videos}, ensure_ascii=False), encoding="utf-8")
        (release / "media.json").write_text(json.dumps(assets), encoding="utf-8")
        pointer.symlink_to(release.name, target_is_directory=True)
        os.replace(pointer, current)
    except BaseException:
        pointer.unlink(missing_ok=True)
        if current.resolve() != release.resolve():
            shutil.rmtree(release)
        raise
    return pages


if __name__ == "__main__":
    source = OUTPUT_DIR / "manifest.json"
    if not source.is_file():
        raise SystemExit(f"Manifest not found: {source}")
    print(f"Published {publish(Manifest.load(source), OUTPUT_DIR / 'release')} pages")
