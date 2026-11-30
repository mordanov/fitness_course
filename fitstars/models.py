"""Data contracts shared by sections, run, assets, manifest and render."""

from typing import Literal, NotRequired, TypedDict


class AssetSpec(TypedDict):
    id: str                          # primary source URL; unique key within an item
    kind: Literal["image", "video"]
    sources: list[str]               # tried in order (video: kinescope HLS, then YouTube)


class AssetState(AssetSpec):
    s3_key: str
    status: Literal["pending", "done", "failed", "drm"]
    size: NotRequired[int]
    error: NotRequired[str]
    source: NotRequired[str]         # video: the source that was actually downloaded
    verified: NotRequired[bool]      # video: passed verify.py completeness check


class Item(TypedDict, total=False):
    key: str                         # "<section>/<slug>" or "<section>/<slug>/<training_id>"
    section: str
    slug: str
    title: str
    status: Literal["ok", "failed", "locked"]
    error: str
    hash: str
    source_url: str
    data: dict
    assets: dict[str, AssetState]


Normalised = tuple[dict, list[AssetSpec]]


def url_of(value) -> str:
    """URL from an API image field: dict with url/path, plain string, or None."""
    if isinstance(value, dict):
        value = value.get("url") or value.get("path") or ""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if value.startswith("//"):
        value = "https:" + value
    return value if value.startswith("http") else ""


def image_specs(urls) -> list[AssetSpec]:
    seen, out = set(), []
    for u in urls:
        u = url_of(u)
        if u and u not in seen:
            seen.add(u)
            out.append({"id": u, "kind": "image", "sources": [u]})
    return out


def video_spec(*sources) -> AssetSpec | None:
    srcs = [s for s in (url_of(x) for x in sources) if s]
    srcs = list(dict.fromkeys(srcs))
    return {"id": srcs[0], "kind": "video", "sources": srcs} if srcs else None


def short_error(exc: BaseException | str) -> str:
    text = str(exc).strip()
    if not text and isinstance(exc, BaseException):
        text = type(exc).__name__
    return text.splitlines()[0][:200] if text else "error"
