#!/usr/bin/env python3
"""Check uploaded media against the manifest and re-queue broken objects for the next download.py run.

Usage: python verify.py   (no options; do not run while download.py is running)

- every `done` asset must exist in S3 with the recorded size;
- every `done` video must be complete: per-stream frame coverage (read from the mp4 header with
  ffprobe, no full download) must match the container duration, and the container duration must
  match the source (HLS playlist, or yt-dlp metadata for YouTube);
- stale multipart uploads (left by interrupted uploads) are aborted.

Broken objects are deleted from S3 and their assets set to `pending`, so the next download.py run
fetches them again. Checked videos are marked `verified` and skipped next time; Ctrl-C is safe.
"""

import json
import re
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx

import config
from fitstars.assets import NET_RETRIES, is_network
from fitstars.manifest import Manifest
from fitstars.models import AssetState, short_error
from fitstars.s3 import S3

TOLERANCE = 2.0                  # seconds of allowed mismatch
STALE_UPLOAD = timedelta(hours=12)
_net_lock = threading.Lock()


def abort_stale_uploads(s3: S3) -> int:
    cutoff = datetime.now(timezone.utc) - STALE_UPLOAD
    n = 0
    for page in s3.client.get_paginator("list_multipart_uploads").paginate(Bucket=s3.bucket):
        for u in page.get("Uploads", []):
            if u["Initiated"] < cutoff:
                s3.client.abort_multipart_upload(Bucket=s3.bucket, Key=u["Key"], UploadId=u["UploadId"])
                n += 1
    return n


def list_objects(s3: S3) -> dict[str, int]:
    out = {}
    for page in s3.client.get_paginator("list_objects_v2").paginate(Bucket=s3.bucket):
        for o in page.get("Contents", []):
            out[o["Key"]] = o["Size"]
    return out


def hls_duration(client: httpx.Client, url: str) -> float:
    text = client.get(url).raise_for_status().text
    if "#EXT-X-STREAM-INF" in text:
        variant = next(ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#"))
        url = str(httpx.URL(url).join(variant.strip()))
        text = client.get(url).raise_for_status().text
    return sum(float(x) for x in re.findall(r"#EXTINF:([\d.]+)", text))


def source_duration(client: httpx.Client, url: str) -> float | None:
    if urlparse(url).path.endswith(".m3u8"):
        return hls_duration(client, url)
    out = subprocess.run(["yt-dlp", "--skip-download", "--no-warnings", "--print", "duration",
                          "--referer", config.SITE_URL + "/", url],
                         capture_output=True, text=True, timeout=180)
    try:
        return float(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


def coverage(stream: dict) -> float | None:
    """Seconds of media actually present in a stream, from its frame count."""
    try:
        n = int(stream["nb_frames"])
        if stream["codec_type"] == "video":
            num, den = (int(x) for x in stream["r_frame_rate"].split("/"))
            return n * den / num
        if stream["codec_type"] == "audio" and stream.get("codec_name") == "aac":
            return n * 1024 / int(stream["sample_rate"])
    except (KeyError, ValueError, ZeroDivisionError):
        pass
    return None


def check_video(client: httpx.Client, s3: S3, asset: AssetState) -> str:
    """'' if the S3 video is complete, otherwise the reason. Raises when it cannot be checked."""
    out = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_entries",
                          "stream=codec_type,codec_name,nb_frames,r_frame_rate,sample_rate:format=duration",
                          s3.url(asset["s3_key"])], capture_output=True, text=True, timeout=300)
    if out.returncode:
        raise RuntimeError(f"ffprobe: {short_error(out.stderr)}")
    info = json.loads(out.stdout)
    total = float(info["format"]["duration"])
    problems = []
    for st in info.get("streams", []):
        cov = coverage(st)
        if cov is not None and cov < total - TOLERANCE:
            problems.append(f"{st['codec_type']} {cov:.0f}s of {total:.0f}s")
    try:
        expected = source_duration(client, asset.get("source") or asset["sources"][0])
    except Exception as e:  # noqa: BLE001  source gone: rely on the internal check
        if is_network(e):
            raise
        expected = None
    if expected and total < expected - TOLERANCE:
        problems.append(f"duration {total:.0f}s, source {expected:.0f}s")
    return "; ".join(problems)


def wait_online(s3: S3) -> None:
    with _net_lock:
        started = time.monotonic()
        while True:
            time.sleep(30)
            try:
                for host in (urlparse(s3.base).hostname, "kinescope.io"):
                    socket.getaddrinfo(host, 443)
                break
            except OSError:
                print(f"  ⚠ offline for {(time.monotonic() - started) / 60:.0f} min, waiting...")


def check_with_retry(client: httpx.Client, s3: S3, asset: AssetState) -> str:
    for attempt in range(NET_RETRIES + 1):
        try:
            return check_video(client, s3, asset)
        except Exception as e:  # noqa: BLE001
            if attempt == NET_RETRIES or not is_network(e):
                raise
            wait_online(s3)
    return ""


def download_running() -> bool:
    return subprocess.run(["pgrep", "-f", "download.py"], capture_output=True).returncode == 0


def main() -> int:
    if download_running():
        print("download.py is running; stop it first")
        return 1
    s3 = S3(config.S3_MEDIA_BASE_URL, config.S3_ACCESS_KEY, config.S3_SECRET_KEY)
    s3.check()
    manifest = Manifest.load(config.OUTPUT_DIR / "manifest.json")
    print(f"aborted {abort_stale_uploads(s3)} stale multipart uploads")
    objects = list_objects(s3)
    print(f"S3: {len(objects)} objects, {sum(objects.values()) / 1e9:.0f} GB")

    by_key: dict[str, list[AssetState]] = {}
    for item in manifest.items.values():
        for a in (item.get("assets") or {}).values():
            if a.get("status") == "done":
                by_key.setdefault(a["s3_key"], []).append(a)

    def requeue(key: str, reason: str) -> None:
        if key in objects:
            s3.delete(key)
        for a in by_key[key]:
            a.update(status="pending", error=f"verify: {reason}")
            a.pop("verified", None)
            a.pop("source", None)

    bad, to_check = [], []
    for key, assets in by_key.items():
        size = objects.get(key)
        if size is None:
            bad.append((key, "missing in S3"))
        elif any(a.get("size") and a["size"] != size for a in assets):
            bad.append((key, f"size {size} != manifest"))
        elif assets[0]["kind"] == "video" and not all(a.get("verified") for a in assets):
            to_check.append(key)
    for key, reason in bad:
        print(f"  ✗ {key}: {reason}")
        requeue(key, reason)
    print(f"{len(bad)} missing/size mismatches; checking {len(to_check)} videos...")

    broken = unchecked = 0
    try:
        with httpx.Client(timeout=30, follow_redirects=True,
                          headers={"referer": config.SITE_URL + "/", "user-agent": "Mozilla/5.0"}) as client, \
                ThreadPoolExecutor(config.MEDIA_CONCURRENCY) as pool:
            futures = {pool.submit(check_with_retry, client, s3, by_key[k][0]): k for k in to_check}
            for n, fut in enumerate(as_completed(futures), 1):
                key = futures[fut]
                try:
                    reason = fut.result()
                except Exception as e:  # noqa: BLE001
                    unchecked += 1
                    print(f"  ? {key}: {short_error(e)}")
                    continue
                if reason:
                    broken += 1
                    print(f"  ✗ {key}: {reason}")
                    requeue(key, reason)
                else:
                    for a in by_key[key]:
                        a["verified"] = True
                if n % 100 == 0:
                    print(f"  … {n}/{len(to_check)} checked, {broken} broken, {unchecked} unchecked", flush=True)
                    manifest.save()
    finally:
        manifest.save()
    print(f"\n{len(bad)} missing/size mismatches, {broken} broken videos re-queued, "
          f"{unchecked} could not be checked (re-run verify.py). Run download.py to re-fetch.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\ninterrupted; progress saved, re-run to continue")
        sys.exit(130)
