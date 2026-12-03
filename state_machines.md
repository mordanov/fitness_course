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

## TV pairing and session

- **States:** Pending, approved, redeemed, expired; TV session active, expired, revoked.
- **Initial:** Pending when the TV requests a pairing.
- **Transitions:** A signed-in browser approves a valid code. Only the initiating device can redeem approval once and create an active session. Expiry prevents redemption or session use; only the primary web account can revoke an active TV session.
- **Source:** `server/pairing.py`.

## Web playback recovery

- **States:** Playing or paused, restoring, awaiting explicit retry.
- **Initial:** The browser opens the authenticated media URL.
- **Transitions:** A failed load automatically requests a fresh URL once. After metadata loads, the player restores the position and resumes if appropriate. Further failure exposes an explicit retry.
- **Source:** `templates/player.js`.

## TV update

- **States:** No candidate, downloading, verified, deferred, awaiting Android confirmation.
- **Initial:** No candidate.
- **Transitions:** Outside playback, a newer release starts a download. Failed verification discards it. A verified APK may be deferred or handed off to the Android installer; cancellation leaves the running version intact. The feed requires HTTPS except in debug builds configured for HTTP `127.0.0.1` with an explicit port.
- **Source:** `android-tv/app/src/main/java/ru/fitstars/tv/Updates.kt`, `android-tv/app/src/main/java/ru/fitstars/tv/MainActivity.kt`.

## Storage privacy cutover

- **States:** Legacy public ACLs effective; public ACLs blocked at bucket level.
- **Transition:** After authenticated playback is verified, enable the bucket block and confirm direct unsigned requests are denied while signed reads continue to work.
- **Rollback:** Reverting the application does not remove the bucket block.
- **Source:** `DEPLOY.md`.
