"""Shared per-item logic: list entries, fetch → hash → normalise → merge assets → enqueue media."""

import hashlib
import json
from typing import Awaitable, Callable

from config import LIMIT_ITEMS, LIST_SORT, REFETCH_EXISTING, SLUG_FILTER
from fitstars.api import Api, ApiDenied, SessionLost
from fitstars.assets import MediaQueue, s3_key
from fitstars.manifest import Manifest
from fitstars.models import AssetSpec, AssetState, Item, Normalised, short_error


def merge_assets(old: dict[str, AssetState], specs: list[AssetSpec]) -> dict[str, AssetState]:
    out: dict[str, AssetState] = {}
    for spec in specs:
        prev = old.get(spec["id"])
        if prev and prev.get("kind") == spec["kind"]:
            out[spec["id"]] = {**prev, "sources": spec["sources"]}
        else:
            out[spec["id"]] = {**spec, "s3_key": s3_key(spec), "status": "pending"}
    return out


class Run:
    def __init__(self, api: Api, manifest: Manifest, media: MediaQueue):
        self.api, self.manifest, self.media = api, manifest, media
        self.fetched = self.skipped = self.failed = 0
        self.section, self.pos, self.total = "", 0, 0

    async def list_entries(self, section: str, path: str, list_key: str) -> list[dict]:
        entries, seen = [], set()
        async for e in self.api.paginate(path, list_key, LIST_SORT.get(section)):
            slug = e.get("slug")
            if not slug or slug in seen or (SLUG_FILTER and slug != SLUG_FILTER):
                continue
            seen.add(slug)
            entries.append(e)
            if LIMIT_ITEMS and len(entries) >= LIMIT_ITEMS:
                break
        self.section, self.pos, self.total = section, 0, len(entries)
        print(f"{section}: {len(entries)} entries")
        return entries

    def locked(self, section: str, key: str, slug: str, source_url: str, title: str) -> Item:
        item = self.manifest.items.get(key) or {}
        if item.get("status") != "ok":
            item = {"key": key, "section": section, "slug": slug, "title": title, "status": "locked",
                    "error": "", "hash": "", "source_url": source_url, "data": {"title": title}, "assets": {}}
            self.manifest.items[key] = item
        return item

    async def upsert(self, section: str, key: str, slug: str, source_url: str,
                     fetch: Callable[[], Awaitable[dict]], normalise: Callable[[dict], Normalised],
                     title: str = "", force: bool = False) -> Item:
        self.pos += 1
        old = self.manifest.items.get(key)
        if old and old.get("status") in ("ok", "locked") and not (force or REFETCH_EXISTING):
            self.skipped += 1
            self.media.enqueue(old)
            return old
        item: Item = old or {"key": key, "section": section, "slug": slug, "title": title,
                             "status": "failed", "error": "", "hash": "", "source_url": source_url,
                             "data": {"title": title}, "assets": {}}
        item.update(section=section, slug=slug, source_url=source_url)
        try:
            raw = await fetch()
            digest = hashlib.sha256(json.dumps(raw, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            if digest != item.get("hash") or item.get("status") != "ok":
                data, specs = normalise(raw)
                item.update(title=data.get("title") or title, data=data, hash=digest,
                            assets=merge_assets(item.get("assets") or {}, specs))
            item.update(status="ok", error="")
            self.fetched += 1
            print(f"  ✓ [{self.pos}/{self.total}] {key}")
        except ApiDenied as e:
            item.update(status="locked", error=short_error(e))
            print(f"  🔒 {key}: {item['error']}")
        except SessionLost:
            raise
        except Exception as e:  # noqa: BLE001
            self.failed += 1
            item["error"] = short_error(e)
            if item.get("status") != "ok":
                item["status"] = "failed"
            print(f"  ✗ {key}: {item['error']}")
        self.manifest.items[key] = item
        self.media.enqueue(item)
        self.manifest.maybe_save()
        return item

    def set_order(self, section: str, keys: list[str]) -> None:
        if SLUG_FILTER or LIMIT_ITEMS:
            old = self.manifest.order.get(section, [])
            keys = keys + [k for k in old if k not in keys]
        self.manifest.order[section] = keys
