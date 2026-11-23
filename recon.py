#!/usr/bin/env python3
"""Throwaway recon for fitstars.ru: login, visit catalogs + sample items, dump HTML/screens/JSON API."""

import asyncio
import json
import random
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
import os
from playwright.async_api import async_playwright

load_dotenv()
EMAIL, PASSWORD = os.getenv("GC_EMAIL", ""), os.getenv("GC_PASSWORD", "")
BASE = "https://fitstars.ru"
AUTH = Path(".auth/fitstars.json")
OUT = Path("recon")
SECTIONS = ["blog", "recipes", "courses", "programs"]
ITEMS_PER_SECTION = 2


def slug(url: str) -> str:
    p = urlparse(url)
    return re.sub(r"[^a-zA-Z0-9]+", "_", (p.path + "_" + p.query).strip("/_"))[:120] or "root"


async def pause():
    await asyncio.sleep(random.uniform(1.5, 3.0))


async def login(page):
    await page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000); await page.wait_for_timeout(5000)
    await page.screenshot(path=OUT / "login.png", full_page=True)
    (OUT / "login.html").write_text(await page.content(), encoding="utf-8")
    try:
        await page.locator("input[type=email], input[name*=mail], input[name*=login], input[type=text]").first.fill(EMAIL, timeout=5000)
        await page.locator("input[type=password]").first.fill(PASSWORD, timeout=5000)
        await page.locator("input[type=password]").first.press("Enter")
    except Exception as e:
        print(f"auto-fill failed ({e}); please log in manually in the browser window")
    print("waiting for login to complete (up to 3 min)...")
    for _ in range(180):
        await asyncio.sleep(1)
        if "/login" not in page.url:
            break
    else:
        sys.exit("login did not complete")
    await page.wait_for_timeout(4000)
    await page.context.storage_state(path=str(AUTH))
    print("logged in, state saved")


async def visit(page, url: str, net: list) -> str:
    net.clear()
    await page.goto(url, wait_until="domcontentloaded", timeout=60000); await page.wait_for_timeout(5000)
    for _ in range(4):  # trigger lazy loading
        await page.mouse.wheel(0, 3000)
        await page.wait_for_timeout(700)
    name = slug(url)
    (OUT / f"{name}.html").write_text(await page.content(), encoding="utf-8")
    await page.screenshot(path=OUT / f"{name}.png", full_page=True)
    frames = [f.url for f in page.frames[1:]]
    (OUT / f"{name}_network.json").write_text(
        json.dumps({"url": url, "final_url": page.url, "iframes": frames, "requests": net}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"  saved {name}: {len(net)} requests, {len(frames)} iframes")
    await pause()
    return name


async def run():
    OUT.mkdir(exist_ok=True)
    (OUT / "api").mkdir(exist_ok=True)
    net: list = []
    api_count = 0

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)
        ctx = await browser.new_context(**({"storage_state": str(AUTH)} if AUTH.exists() else {}))
        page = await ctx.new_page()

        async def on_response(resp):
            nonlocal api_count
            req = resp.request
            entry = {"url": resp.url, "type": req.resource_type, "status": resp.status,
                     "method": req.method, "ctype": resp.headers.get("content-type", "")}
            if any(k in resp.url for k in (".m3u8", ".mpd", "kinescope", "vimeo", "youtube", "player")):
                entry["headers"] = dict(req.headers)
            net.append(entry)
            if "json" in entry["ctype"] and req.resource_type in ("xhr", "fetch"):
                try:
                    body = await resp.text()
                    api_count += 1
                    f = OUT / "api" / f"{api_count:04d}_{slug(resp.url)}.json"
                    f.write_text(body, encoding="utf-8")
                    entry["saved"] = f.name
                except Exception:
                    pass

        page.on("response", on_response)

        await page.goto(f"{BASE}/profile", wait_until="domcontentloaded", timeout=60000); await page.wait_for_timeout(5000)
        if "/login" in page.url or not AUTH.exists():
            await login(page)
        await visit(page, f"{BASE}/profile", net)

        for sec in SECTIONS:
            print(f"== {sec}")
            await visit(page, f"{BASE}/{sec}/catalog", net)
            hrefs = await page.eval_on_selector_all(
                f"a[href^='/{sec}/'], a[href^='{BASE}/{sec}/']", "els => els.map(e => e.href)")
            items = [h for h in dict.fromkeys(hrefs) if "/catalog" not in h][:ITEMS_PER_SECTION]
            print(f"  {len(set(hrefs))} links, sampling {items}")
            for item in items:
                await visit(page, item, net)
                # one level deeper for courses/programs (lessons / workouts)
                if sec in ("courses", "programs"):
                    sub = await page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
                    sub = [h for h in dict.fromkeys(sub)
                           if h.startswith(item.rstrip("/") + "/") and h != item][:1]
                    for s in sub:
                        await visit(page, s, net)
                        for fr in page.frames[1:]:
                            try:
                                v = fr.locator("video, button[aria-label*='lay'], .play-button").first
                                if await v.count():
                                    await v.click(timeout=2000)
                            except Exception:
                                pass
                        await page.wait_for_timeout(5000)
                        await visit(page, s, net)  # re-dump with player requests

        await ctx.storage_state(path=str(AUTH))
        await browser.close()
    print(f"done; {api_count} JSON API responses in recon/api/")


asyncio.run(run())
