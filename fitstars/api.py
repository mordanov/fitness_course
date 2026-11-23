"""httpx client for core.fitstars.ru: pacing, backoff, re-login on 401/403, pagination."""

import asyncio
import random

import httpx

from config import API_DELAY, API_URL, MAX_RETRIES, SITE_URL
from fitstars.auth import capture_headers


class ApiDenied(Exception):
    """401/403/404 after a header refresh: the item is not accessible."""


class SessionLost(Exception):
    """Two logins in a row without a successful call in between."""


class Api:
    def __init__(self, headers: dict[str, str]):
        self.client = httpx.AsyncClient(timeout=60, follow_redirects=True)
        self._set_headers(headers)
        self._refreshes_without_success = 0
        self.calls = 0

    @classmethod
    async def create(cls) -> "Api":
        headers, _ = await capture_headers()
        return cls(headers)

    def _set_headers(self, headers: dict[str, str]) -> None:
        self.client.headers.clear()
        self.client.headers.update({**headers, "accept": "application/json",
                                    "content-type": "application/json",
                                    "origin": SITE_URL, "referer": SITE_URL + "/"})

    async def _refresh(self) -> None:
        self._refreshes_without_success += 1
        if self._refreshes_without_success >= 2:
            raise SessionLost("session lost twice in a row")
        print("  refreshing API session...")
        headers, _ = await capture_headers()
        self._set_headers(headers)

    async def _pace(self) -> None:
        await asyncio.sleep(random.uniform(*API_DELAY))

    async def request(self, method: str, path: str, body: dict | None = None) -> dict:
        refreshed = False
        attempt = 0
        while True:
            await self._pace()
            self.calls += 1
            try:
                r = await self.client.request(method, API_URL + path, json=body)
            except httpx.TransportError as e:
                r, err = None, e
            if r is not None and r.status_code < 400:
                self._refreshes_without_success = 0
                return r.json()
            if r is not None and r.status_code in (401, 403) and not refreshed:
                refreshed = True
                await self._refresh()
                continue
            if r is not None and r.status_code in (401, 403, 404):
                raise ApiDenied(f"HTTP {r.status_code} {method} {path}")
            retriable = r is None or r.status_code == 429 or r.status_code >= 500
            if not retriable or attempt >= MAX_RETRIES:
                raise RuntimeError(f"HTTP {r.status_code if r is not None else err!r} {method} {path}")
            wait = min(10 * 2 ** attempt, 300)
            print(f"  {r.status_code if r is not None else type(err).__name__} on {path}, retry in {wait}s")
            await asyncio.sleep(wait)
            attempt += 1

    async def get(self, path: str) -> dict:
        return await self.request("GET", path)

    async def post(self, path: str, body: dict) -> dict:
        return await self.request("POST", path, body)

    async def paginate(self, path: str, list_key: str, sort: dict | None, max_pages: int = 0):
        """Yield list entries page by page until links.next is null."""
        page = 1
        while True:
            body = {"page": page}
            if sort:
                body["sort"] = sort
            data = await self.post(path, body)
            for entry in data.get(list_key) or []:
                yield entry
            if not (data.get("links") or {}).get("next") or (max_pages and page >= max_pages):
                return
            page += 1

    async def close(self) -> None:
        await self.client.aclose()
