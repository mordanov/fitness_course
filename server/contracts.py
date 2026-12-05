from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

Section = Literal["programs", "courses"]


class Training(BaseModel):
    id: str
    title: str
    video_media: str | None
    cover_media: str | None = None


class PackCard(BaseModel):
    section: Section
    slug: str
    title: str
    cover_media: str | None
    categories: list[str] = Field(default_factory=list)


class Pack(PackCard):
    trainings: list[Training]


class Snapshot(BaseModel):
    schema_version: Literal[1]
    packs: list[Pack]


class PackPage(BaseModel):
    items: list[PackCard]
    next_offset: int | None


class MediaLink(BaseModel):
    url: str
    expires_at: datetime


class Pairing(BaseModel):
    code: str
    device_secret: str
    expires_at: datetime


class RedeemPairing(BaseModel):
    device_secret: str


class PairingPending(BaseModel):
    state: Literal["pending"] = "pending"


class TvSession(BaseModel):
    token: str
    expires_at: datetime


class TvRelease(BaseModel):
    version_code: int
    apk_path: str
    sha256: str


class Pairings(Protocol):
    def create(self, client: str) -> Pairing: ...
    def approve(self, code: str, account: str) -> None: ...
    def redeem(self, device_secret: str) -> PairingPending | TvSession: ...
    def session_id(self, token: str) -> str | None: ...
    def revoke(self, session_id: str, account: str | None, *, source: str) -> bool: ...


class Catalogue(Protocol):
    def page(self, section: Section, offset: int, limit: int, category: str | None = None) -> PackPage: ...
    def categories(self, section: Section) -> list[str]: ...
    def pack(self, section: Section, slug: str) -> Pack | None: ...
    def media_key(self, media_id: str, *, tv_only: bool) -> str | None: ...


class MediaSigner(Protocol):
    def sign(self, key: str) -> MediaLink: ...
