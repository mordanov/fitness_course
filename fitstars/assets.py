"""Media queue: images (httpx, in memory) and videos (yt-dlp → .tmp → S3), content-addressed keys."""

import asyncio
import hashlib
import mimetypes
import shutil
import socket
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
from botocore.exceptions import BotoCoreError

from config import MEDIA_CONCURRENCY, SITE_URL, TMP_DIR, YTDLP_FORMAT
from fitstars.manifest import Manifest
from fitstars.models import AssetSpec, AssetState, Item, short_error
from fitstars.s3 import S3

_IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".avif"}
_FATAL = ("sign in to confirm", "private video", "video unavailable", "this video is not available",
          "has been removed", "http error 404", "http error 403")
_NETWORK = ("failed to resolve", "nodename nor servname", "name resolution", "could not connect to the endpoint",
            "connection reset", "connection refused", "connection aborted", "network is unreachable",
            "remote end closed", "timed out", "io error")
NET_RETRIES = 5  # per asset: wait for the network to come back and retry instead of failing


def is_network(e: BaseException) -> bool:
    if isinstance(e, (httpx.TransportError, ConnectionError, BotoCoreError)) and not isinstance(e, DrmError):
        return True
    return any(m in str(e).lower() for m in _NETWORK)


class DrmError(Exception):
    pass


def _sha1(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()


def image_key(url: str) -> str:
    ext = Path(urlparse(url).path).suffix.lower()
    return f"img/{_sha1(url)}{ext if ext in _IMG_EXT else ''}"


def video_key(asset_id: str) -> str:
    return f"video/{_sha1(asset_id)}.mp4"


def s3_key(spec: AssetSpec) -> str:
    return image_key(spec["id"]) if spec["kind"] == "image" else video_key(spec["id"])


def check_tools() -> None:
    missing = [t for t in ("yt-dlp", "ffmpeg") if not shutil.which(t)]
    if missing:
        raise SystemExit(f"missing tools: {', '.join(missing)}. Install with: brew install {' '.join(missing)}")


def _image_type(header: str, data: bytes, url: str) -> str:
    header = (header or "").split(";")[0].strip().lower()
    if header.startswith("image/"):
        return header
    magic = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG", "image/png"), (b"GIF8", "image/gif"))
    for sig, ctype in magic:
        if data.startswith(sig):
            return ctype
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.lstrip()[:5] in (b"<?xml", b"<svg ") or b"<svg" in data[:256]:
        return "image/svg+xml"
    return mimetypes.guess_type(urlparse(url).path)[0] or "application/octet-stream"


async def _yt_dlp(url: str, out: Path) -> None:
    cmd = ["yt-dlp", "--no-playlist", "--quiet", "--no-warnings", "--no-progress",
           "-f", YTDLP_FORMAT, "--merge-output-format", "mp4", "--concurrent-fragments", "4",
           "--retries", "10", "--fragment-retries", "10", "--abort-on-unavailable-fragments", "--referer", SITE_URL + "/",
           "-o", str(out), url]
    last = ""
    for attempt in range(3):
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.PIPE)
        _, err = await proc.communicate()
        if proc.returncode == 0 and out.exists() and out.stat().st_size > 0:
            return
        last = err.decode(errors="replace").strip() or f"yt-dlp exit {proc.returncode}"
        low = last.lower()
        if "drm" in low or "widevine" in low:
            raise DrmError("drm")
        if any(f in low for f in _FATAL):
            break
        await asyncio.sleep(10 * (attempt + 1))
    raise RuntimeError(last.splitlines()[-1] if last else "yt-dlp failed")


class MediaQueue:
    def __init__(self, s3: S3, manifest: Manifest):
        self.s3, self.manifest = s3, manifest
        self.queue: asyncio.Queue = asyncio.Queue()
        self.workers: list[asyncio.Task] = []
        self.locks: dict[str, asyncio.Lock] = {}
        self.queued: set[tuple[str, str]] = set()
        self.http = httpx.AsyncClient(timeout=60, follow_redirects=True,
                                      headers={"referer": SITE_URL + "/", "user-agent": "Mozilla/5.0"})
        self.done = self.failed = self.uploaded = 0
        self.active: dict[tuple, str] = {}
        self.net_lock = asyncio.Lock()

    def start(self) -> None:
        self.workers = [asyncio.create_task(self._worker()) for _ in range(MEDIA_CONCURRENCY)]

    def enqueue(self, item: Item) -> None:
        for aid, state in (item.get("assets") or {}).items():
            ref = (item["key"], aid)
            if state.get("status") != "done" and ref not in self.queued:
                self.queued.add(ref)
                self.queue.put_nowait(ref)

    async def drain(self) -> None:
        await self.queue.join()

    async def close(self) -> None:
        for w in self.workers:
            w.cancel()
        await asyncio.gather(*self.workers, return_exceptions=True)
        await self.http.aclose()

    async def _worker(self) -> None:
        while True:
            key, aid = await self.queue.get()
            try:
                item = self.manifest.items.get(key)
                state = (item or {}).get("assets", {}).get(aid)
                if state and state.get("status") != "done":
                    await self._process(item, state)
            finally:
                self.queued.discard((key, aid))
                self.queue.task_done()

    async def _process(self, item: Item, state: AssetState) -> None:
        lock = self.locks.setdefault(state["s3_key"], asyncio.Lock())
        async with lock:
            self.active[(item["key"], state["id"])] = f"{state['kind']} {item['key']}"
            try:
                for attempt in range(NET_RETRIES + 1):
                    try:
                        size = await self._transfer(state)
                        break
                    except DrmError:
                        raise
                    except Exception as e:  # noqa: BLE001
                        if attempt == NET_RETRIES or not is_network(e):
                            raise
                        print(f"  ⚠ network error for {item['key']}: {short_error(e)}")
                        await self._wait_online()
                state.update(status="done", size=size, error="")
                self.done += 1
            except DrmError:
                state.update(status="drm", error="drm")
                self.failed += 1
            except Exception as e:  # noqa: BLE001
                state.update(status="failed", error=short_error(e))
                self.failed += 1
                print(f"  ✗ {state['kind']} for {item['key']}: {state['error']}")
            finally:
                self.active.pop((item["key"], state["id"]), None)
            self.manifest.maybe_save()

    async def _transfer(self, state: AssetState) -> int:
        size = await asyncio.to_thread(self.s3.size, state["s3_key"])
        if not size:
            size = await (self._image(state) if state["kind"] == "image" else self._video(state))
            self.uploaded += 1
        return size

    async def _wait_online(self) -> None:
        """Block (all workers share one waiter) until S3 and kinescope are reachable again."""
        async with self.net_lock:
            started = time.monotonic()
            while True:
                await asyncio.sleep(30)
                try:
                    await asyncio.to_thread(socket.getaddrinfo, "kinescope.io", 443)
                    await asyncio.to_thread(self.s3.check)
                    break
                except Exception:  # noqa: BLE001
                    print(f"  ⚠ offline for {(time.monotonic() - started) / 60:.0f} min, waiting...")
            print(f"  ✓ network is back after {time.monotonic() - started:.0f} s, retrying")

    async def _image(self, state: AssetState) -> int:
        r = await self.http.get(state["sources"][0])
        r.raise_for_status()
        data = r.content
        if not data:
            raise RuntimeError("empty image")
        ctype = _image_type(r.headers.get("content-type", ""), data, state["id"])
        await asyncio.to_thread(self.s3.put_bytes, state["s3_key"], data, ctype)
        return len(data)

    async def _video(self, state: AssetState) -> int:
        TMP_DIR.mkdir(exist_ok=True)
        stem = _sha1(state["id"])[:16]
        out = TMP_DIR / f"{stem}.mp4"
        errors = []
        try:
            for src in state["sources"]:
                try:
                    await _yt_dlp(src, out)
                except DrmError:
                    raise
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{urlparse(src).hostname}: {short_error(e)}")
                    continue
                size = out.stat().st_size
                print(f"  ↑ uploading video {size / 1e6:.0f} MB → {state['s3_key']}")
                await asyncio.to_thread(self.s3.put_file, state["s3_key"], out, "video/mp4")
                state["source"] = src
                return size
            raise RuntimeError("; ".join(errors) or "no sources")
        finally:
            for f in TMP_DIR.glob(f"{stem}*"):
                f.unlink(missing_ok=True)
