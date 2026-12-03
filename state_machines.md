# State Machines — FitStars

> Entity lifecycles, transitions and guards.

## Item

- **States:** `ok`, `locked`, `failed`.
- **Initial:** No record until the downloader records a result.
- **Transitions:** A successful fetch creates or refreshes `ok`; access denial records `locked`; other failures record `failed` unless there is already usable `ok` content. Incremental runs skip `ok` and `locked` unless a refetch is requested.
- **Source:** `fitstars/run.py`, `fitstars/models.py`.

## Asset

- **States:** `pending`, `done`, `failed`, `drm`.
- **Initial:** `pending`.
- **Transitions:** Upload success records `done`, transfer failure records `failed`, and a protected stream records `drm`. An integrity failure can requeue a video as `pending`.
- **Source:** `fitstars/run.py`, `fitstars/assets.py`, `verify.py`.

## TV pairing and session (contract only)

- **States:** Pending, approved, redeemed, expired; TV session active, expired, revoked.
- **Initial:** Pending when the TV requests a pairing.
- **Transitions:** A signed-in browser approves a valid code. Only the initiating device can redeem approval once and create an active session. Expiry prevents redemption or session use; revocation ends session use.
- **Source:** `server/contracts.py` and the approved TV design.
