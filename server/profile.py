import json
import secrets
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field

NO_STORE = {"Cache-Control": "no-store"}
Kind = Literal["favorites", "history"]


class Watch(BaseModel):
    key: str = Field(min_length=1, max_length=512)


class Favorite(Watch):
    enabled: bool


class PrivateRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def no_store(request):
            response = await handler(request)
            response.headers.update(NO_STORE)
            return response

        return no_store


class Profiles:
    def __init__(self, path: Path, index: Path):
        self.path = path
        self.index = json.loads(index.read_bytes()) if index.is_file() else {"favorites": {}, "history": {}}
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS entry (
                    account TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, updated INTEGER NOT NULL,
                    PRIMARY KEY (account, kind, key)
                );
                CREATE INDEX IF NOT EXISTS entry_recent ON entry(account, kind, updated DESC);
            """)

    def item(self, kind: Kind, key: str, *, tv: bool):
        item = self.index[kind].get(key)
        if tv and kind == "history" and item and not item["training_id"]:
            return None
        return item

    def contains(self, account: str, key: str) -> bool:
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT 1 FROM entry WHERE account=? AND kind='favorites' AND key=?",
                              (account, key)).fetchone() is not None

    def save(self, account: str, kind: Kind, key: str, enabled: bool = True):
        with closing(sqlite3.connect(self.path)) as db, db:
            if enabled:
                db.execute("""
                    INSERT INTO entry VALUES (?, ?, ?, ?)
                    ON CONFLICT(account, kind, key) DO UPDATE SET updated=excluded.updated
                """, (account, kind, key, time.time_ns()))
            else:
                db.execute("DELETE FROM entry WHERE account=? AND kind=? AND key=?", (account, kind, key))

    def page(self, account: str, kind: Kind, offset: int, limit: int, *, tv: bool):
        with closing(sqlite3.connect(self.path)) as db:
            keys = db.execute("SELECT key FROM entry WHERE account=? AND kind=? ORDER BY updated DESC, rowid DESC",
                              (account, kind))
            items = (self.item(kind, key, tv=tv) for key, in keys)
            page = []
            skipped = 0
            for item in items:
                if item is None:
                    continue
                if skipped < offset:
                    skipped += 1
                else:
                    page.append(item)
                    if len(page) > limit:
                        break
        return {"items": page[:limit], "next_offset": offset + limit if len(page) > limit else None}


def profile_router(store: Profiles, account: Callable[[Request], str], *, tv: bool = False,
                   csrf: Callable[[Request], str] | None = None) -> APIRouter:
    router = APIRouter(prefix="/profile" if tv else "/api/profile", route_class=PrivateRoute)

    def actor(request: Request, *, write: bool = False) -> str:
        name = account(request)
        if write and csrf and not secrets.compare_digest(
            request.headers.get("X-FitStars-CSRF", "").encode(), csrf(request).encode(),
        ):
            raise HTTPException(403, headers=NO_STORE)
        return name

    if csrf:
        @router.get("/csrf")
        def csrf_token(request: Request):
            actor(request)
            return {"csrf": csrf(request)}

    @router.get("/favorite")
    def favorite_status(request: Request, key: str = Query(min_length=1, max_length=512)):
        name = actor(request)
        if not store.item("favorites", key, tv=tv):
            raise HTTPException(404, headers=NO_STORE)
        return {"enabled": store.contains(name, key)}

    @router.post("/favorite")
    def favorite(request: Request, body: Favorite):
        name = actor(request, write=True)
        if not store.item("favorites", body.key, tv=tv):
            raise HTTPException(404, headers=NO_STORE)
        store.save(name, "favorites", body.key, body.enabled)
        return {"enabled": body.enabled}

    @router.post("/watch")
    def watch(request: Request, body: Watch):
        name = actor(request, write=True)
        if not store.item("history", body.key, tv=tv):
            raise HTTPException(404, headers=NO_STORE)
        store.save(name, "history", body.key)
        return {"saved": True}

    @router.get("/{kind}")
    def page(request: Request, kind: Kind, offset: int = Query(0, ge=0),
             limit: int = Query(100, ge=1, le=100)):
        return store.page(actor(request), kind, offset, limit, tv=tv)

    return router
