import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request, Response

from .contracts import (
    Catalogue, MediaLink, MediaSigner, Pack, PackCard, PackPage, Pairing, PairingPending,
    RedeemPairing, Section, Snapshot, TvSession,
)
from .pairing import PairingExpired, PairingThrottled, SQLitePairings
from .profile import NO_STORE, Profiles, profile_router


class SnapshotCatalogue:
    def __init__(self, snapshot: Snapshot, media_keys: dict[str, str]):
        self._packs = {(pack.section, pack.slug): pack for pack in snapshot.packs}
        self._media_keys = media_keys
        self._tv_media = {
            pack.cover_media for pack in self._packs.values() if pack.cover_media is not None
        }
        self._tv_media.update(
            asset for pack in self._packs.values() for training in pack.trainings
            for asset in (training.cover_media, training.video_media) if asset is not None
        )

    @classmethod
    def load(cls, snapshot: Path, media_index: Path, media_keys: dict[str, str] | None = None):
        if media_keys is None:
            media_keys = json.loads(media_index.read_text()) if media_index.is_file() else {}
        data = (Snapshot.model_validate_json(snapshot.read_bytes()) if snapshot.is_file()
                else Snapshot(schema_version=1, packs=[]))
        return cls(data, media_keys)

    def page(self, section: Section, offset: int, limit: int, category: str | None = None) -> PackPage:
        packs = [pack for pack in self._packs.values() if pack.section == section and
                 (not category or category in pack.categories)]
        cards = [PackCard(**pack.model_dump(exclude={"trainings"})) for pack in packs[offset:offset + limit]]
        return PackPage(items=cards, next_offset=offset + limit if offset + limit < len(packs) else None)

    def categories(self, section: Section) -> list[str]:
        return sorted({category for pack in self._packs.values() if pack.section == section
                       for category in pack.categories}, key=str.casefold)

    def pack(self, section: Section, slug: str) -> Pack | None:
        return self._packs.get((section, slug))

    def media_key(self, media_id: str, *, tv_only: bool) -> str | None:
        if tv_only and media_id not in self._tv_media:
            return None
        return self._media_keys.get(media_id)


def media_link(catalogue: Catalogue, signer: MediaSigner | None, media_id: str, *, tv_only: bool) -> MediaLink:
    key = catalogue.media_key(media_id, tv_only=tv_only)
    if key is None:
        raise HTTPException(404)
    if signer is None:
        raise HTTPException(503)
    return signer.sign(key)


def tv_router(catalogue: Catalogue, pairings: SQLitePairings, signer: MediaSigner | None,
              profiles: Profiles, accounts: frozenset[str]) -> APIRouter:
    router = APIRouter(prefix="/api/tv/v1")

    def require_tv(request: Request) -> tuple[str, str | None]:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        identity = pairings.identity(token) if scheme.lower() == "bearer" and 1 <= len(token) <= 64 else None
        if not identity or (identity[1] is not None and identity[1] not in accounts):
            raise HTTPException(401, headers=NO_STORE | {"WWW-Authenticate": "Bearer"})
        return identity

    def profile_account(request: Request) -> str:
        _, account = require_tv(request)
        if account is None:
            raise HTTPException(409, headers=NO_STORE)
        return account

    router.include_router(profile_router(profiles, profile_account, tv=True))

    @router.post("/logout", status_code=204)
    def logout(request: Request):
        session_id, account = require_tv(request)
        pairings.revoke(session_id, account, source="tv")
        return Response(status_code=204, headers=NO_STORE)

    def client(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    @router.post("/pairings")
    def pair(request: Request, response: Response) -> Pairing:
        response.headers.update(NO_STORE)
        try:
            return pairings.create(client(request))
        except PairingThrottled:
            raise HTTPException(429, headers=NO_STORE | {"Retry-After": "600"}) from None

    @router.post("/pairings/redeem")
    def redeem(req: RedeemPairing, request: Request, response: Response) -> PairingPending | TvSession:
        response.headers.update(NO_STORE)
        try:
            pairings.limit_redeem(client(request))
            if len(req.device_secret) != 43:
                raise PairingExpired
            return pairings.redeem(req.device_secret)
        except PairingExpired:
            raise HTTPException(410, headers=NO_STORE) from None
        except PairingThrottled:
            raise HTTPException(429, headers=NO_STORE | {"Retry-After": "60"}) from None

    @router.get("/packs")
    def packs(request: Request, response: Response, section: Section,
              offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=50),
              category: str | None = Query(None, max_length=200)) -> PackPage:
        require_tv(request)
        response.headers.update(NO_STORE)
        return catalogue.page(section, offset, limit, category)

    @router.get("/categories")
    def categories(request: Request, response: Response, section: Section):
        require_tv(request)
        response.headers.update(NO_STORE)
        return {"categories": catalogue.categories(section)}

    @router.get("/packs/{section}/{slug}")
    def pack(request: Request, response: Response, section: Section, slug: str) -> Pack:
        require_tv(request)
        response.headers.update(NO_STORE)
        result = catalogue.pack(section, slug)
        if result is None:
            raise HTTPException(404)
        return result

    @router.get("/media/{media_id}")
    def media(request: Request, response: Response, media_id: str) -> MediaLink:
        require_tv(request)
        response.headers.update(NO_STORE)
        return media_link(catalogue, signer, media_id, tv_only=True)

    return router
