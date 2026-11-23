"""Log in with Playwright (reusing .auth state) and capture headers of a live core API request."""

import asyncio

from playwright.async_api import async_playwright

from config import AUTH_STATE, GC_EMAIL, GC_PASSWORD, LOGIN_URL, SITE_URL

KEEP = ("authorization", "api-token", "x-device", "user-agent", "accept-language")


async def _login(page) -> None:
    await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(4000)
    try:
        await page.locator("input[type=email], input[name*=mail], input[name*=login], input[type=text]") \
            .first.fill(GC_EMAIL, timeout=5000)
        await page.locator("input[type=password]").first.fill(GC_PASSWORD, timeout=5000)
        await page.locator("input[type=password]").first.press("Enter")
    except Exception as e:  # noqa: BLE001
        print(f"  auto-fill failed ({type(e).__name__}); log in manually in the browser window")
    for _ in range(180):
        await asyncio.sleep(1)
        if "/login" not in page.url:
            break
    else:
        raise SystemExit("login did not complete within 3 minutes")
    await page.wait_for_timeout(4000)


async def capture_headers() -> tuple[dict[str, str], bool]:
    """Return (API headers, whether a fresh login was performed)."""
    if not (GC_EMAIL and GC_PASSWORD):
        raise SystemExit("GC_EMAIL and GC_PASSWORD must be set in .env")
    AUTH_STATE.parent.mkdir(exist_ok=True)
    captured: asyncio.Future = asyncio.get_running_loop().create_future()

    async def on_request(request):
        if captured.done() or "core.fitstars.ru/api/" not in request.url:
            return
        try:
            headers = await request.all_headers()
        except Exception:  # noqa: BLE001 - page may already be closed
            return
        if headers.get("authorization", "").startswith("Bearer ") and headers.get("api-token"):
            if not captured.done():
                captured.set_result({k: v for k, v in headers.items() if k in KEEP})

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)
        ctx = await browser.new_context(storage_state=str(AUTH_STATE) if AUTH_STATE.exists() else None,
                                        locale="ru-RU")
        page = await ctx.new_page()
        await page.goto(f"{SITE_URL}/profile", wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(4000)
        logged_in = False
        if "/login" in page.url:
            print("  logging in...")
            await _login(page)
            logged_in = True
        page.on("request", lambda r: asyncio.ensure_future(on_request(r)))
        await page.goto(f"{SITE_URL}/recipes/catalog", wait_until="domcontentloaded", timeout=60000)
        try:
            headers = await asyncio.wait_for(captured, timeout=60)
        except asyncio.TimeoutError:
            raise SystemExit("could not capture authorised API headers (is the account logged in?)")
        await ctx.storage_state(path=str(AUTH_STATE))
        await browser.close()
    return headers, logged_in
