#!/usr/bin/env python3
"""Grab fitstars.ru (blog, recipes, courses, programs) into a static site; media goes to S3.

Usage: python download.py   (no options; tunables live in config.py)
"""

import asyncio
import json
import os
import shutil
import sys
import time

import config
from fitstars.api import Api, SessionLost
from fitstars.assets import MediaQueue, check_tools
from fitstars.manifest import Manifest
from fitstars.publish import publish
from fitstars.run import Run
from fitstars.s3 import S3
from fitstars.sections import blog, packs, recipes


async def sync_section(run: Run, section: str) -> None:
    if section == "recipes":
        await recipes.sync(run)
    elif section == "blog":
        await blog.sync(run)
    else:
        await packs.sync(run, section)


def write_failures(manifest: Manifest) -> list[dict]:
    failures = manifest.failures()
    path = config.OUTPUT_DIR / "failures.json"
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(failures, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return failures


def tmp_bytes() -> int:
    try:
        return sum(f.stat().st_size for f in config.TMP_DIR.glob("*") if f.is_file())
    except OSError:
        return 0


async def heartbeat(run: Run, media: MediaQueue, started: float) -> None:
    while True:
        await asyncio.sleep(30)
        mins = (time.monotonic() - started) / 60
        active = "; ".join(media.active.values()) or "-"
        print(f"  … {mins:.0f} min | {run.section} {run.pos}/{run.total} | media queued {media.queue.qsize()}, "
              f"done {media.done}, uploaded {media.uploaded}, failed {media.failed} | "
              f"tmp {tmp_bytes() / 1e6:.0f} MB | active: {active}", flush=True)


async def main() -> int:
    started = time.monotonic()
    check_tools()
    s3 = S3(config.S3_MEDIA_BASE_URL, config.S3_ACCESS_KEY, config.S3_SECRET_KEY)
    s3.check()
    shutil.rmtree(config.TMP_DIR, ignore_errors=True)
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    manifest = Manifest.load(config.OUTPUT_DIR / "manifest.json")
    print(f"manifest: {len(manifest.items)} items")

    api = await Api.create()
    media = MediaQueue(s3, manifest)
    media.start()
    run = Run(api, manifest, media)
    code = 0
    hb = asyncio.create_task(heartbeat(run, media, started))
    try:
        for section in config.SECTION_FILTER or config.SECTIONS:
            print(f"== {section}")
            await sync_section(run, section)
            manifest.save()
        print(f"API done; waiting for {media.queue.qsize()} queued media...")
        await media.drain()
    except SessionLost as e:
        print(f"STOP: {e}")
        code = 1
    finally:
        hb.cancel()
        await media.close()
        await api.close()
        manifest.save()
        shutil.rmtree(config.TMP_DIR, ignore_errors=True)

    pages = publish(manifest, config.OUTPUT_DIR / "release")
    failures = write_failures(manifest)
    mins = (time.monotonic() - started) / 60
    print(f"\nfetched {run.fetched}, skipped {run.skipped}, failed {run.failed} items; "
          f"media done {media.done} (uploaded {media.uploaded}), failed {media.failed}; "
          f"{pages} pages; {api.calls} API calls; {mins:.0f} min")
    if failures:
        print(f"{len(failures)} failures (see {config.OUTPUT_DIR / 'failures.json'}):")
        for f in failures[:30]:
            print(f"  {f['key']} [{f['what']}] {f['error']}")
        if len(failures) > 30:
            print(f"  ... and {len(failures) - 30} more")
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)  # live output under `| tee`
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\ninterrupted; manifest saved, re-run to resume")
        sys.exit(130)
