"""Publish a site and its private catalogue indexes from the local manifest."""
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from config import OUTPUT_DIR
from fitstars.manifest import Manifest
from fitstars.render import render_site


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

    def asset(item: dict, field: str) -> str | None:
        asset_id = (item.get("data") or {}).get(field)
        record = (item.get("assets") or {}).get(asset_id, {})
        return media_id(record["s3_key"]) if record.get("status") == "done" else None

    try:
        pages = render_site(manifest, release / "site", lambda key: f"/media/{media_id(key)}")
        packs = []
        for section in ("programs", "courses"):
            for key in manifest.order.get(section, []):
                item = manifest.items.get(key, {})
                if item.get("status") != "ok":
                    continue
                data = item["data"]
                trainings = []
                for training in data.get("trainings", []):
                    training_id = str(training["id"])
                    detail = manifest.items.get(f"{key}/{training_id}", {})
                    trainings.append({
                        "id": training_id,
                        "title": training.get("title") or (detail.get("data") or {}).get("title") or training_id,
                        "video_media": asset(detail, "video") if detail.get("status") == "ok" else None,
                    })
                packs.append({
                    "section": section, "slug": item["slug"], "title": data.get("title") or item["slug"],
                    "cover_media": asset(item, "card_image"), "trainings": trainings,
                })
        (release / "tv.json").write_text(json.dumps({"schema_version": 1, "packs": packs}, ensure_ascii=False),
                                         encoding="utf-8")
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
