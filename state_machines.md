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
- **Transitions:** A signed-in browser approves a valid code. Only the initiating device can redeem approval once and create an active session. The primary web account can revoke any TV session; a TV can revoke its own session on logout. Old sessions can still browse and play but must re-pair for personal lists.
- **History:** Redeeming creates a connection record. Explicit revocation records its time and actor in the same transaction that invalidates the session. Expiry leaves the record intact and is reported separately from explicit revocation.
- **Source:** `server/pairing.py`.

## Web login and personal lists

- **Transitions:** Login sets a browser cookie. CSRF-protected logout clears the cookie without affecting TV sessions. A course can be added to or removed from favorites. Ten seconds of playback or ending a shorter video records a watch; watching it again moves the existing record to the top.
- **Source:** `server/main.py`, `server/profile.py`, `templates/profile.js`, `android-tv/app/src/main/java/ru/fitstars/tv/PlaybackScreen.kt`.

## Web playback recovery

- **States:** Playing or paused, restoring, awaiting explicit retry.
- **Initial:** The browser opens the authenticated media URL.
- **Transitions:** A failed load automatically requests a fresh URL once. After metadata loads, the player restores the position and resumes if appropriate. Further failure exposes an explicit retry.
- **Source:** `templates/player.js`.

## TV lesson navigation

- **Transitions:** Selecting a lesson with video starts playback directly. Selecting a lesson without video opens an unavailable message instead. Back from either screen returns to the same lesson tile.
- **Source:** `android-tv/app/src/main/java/ru/fitstars/tv/MainActivity.kt`.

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
