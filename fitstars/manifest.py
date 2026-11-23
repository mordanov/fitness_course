"""offline/manifest.json: source of truth for incremental runs. Saved atomically."""

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from config import MANIFEST_SAVE_INTERVAL
from fitstars.models import Item

VERSION = 1


@dataclass
class Manifest:
    path: Path
    items: dict[str, Item] = field(default_factory=dict)
    order: dict[str, list[str]] = field(default_factory=dict)
    _saved_at: float = 0.0

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        if not path.exists():
            return cls(path)
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("version") != VERSION:
            raise SystemExit(f"{path}: unsupported manifest version {raw.get('version')}")
        return cls(path, raw.get("items", {}), raw.get("order", {}))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".part")
        tmp.write_text(json.dumps({"version": VERSION, "items": self.items, "order": self.order},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)
        self._saved_at = time.monotonic()

    def maybe_save(self) -> None:
        if time.monotonic() - self._saved_at >= MANIFEST_SAVE_INTERVAL:
            self.save()

    def failures(self) -> list[dict]:
        out = []
        for key, item in self.items.items():
            if item.get("status") == "failed" or (item.get("status") == "ok" and item.get("error")):
                out.append({"key": key, "what": "item", "url": item.get("source_url", ""),
                            "error": item.get("error", "")})
            for a in (item.get("assets") or {}).values():
                if a.get("status") in ("failed", "drm"):
                    out.append({"key": key, "what": a["kind"], "url": a["id"],
                                "error": a.get("error") or a["status"]})
        return out
