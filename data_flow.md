# Data Flow — FitStars

> Sources, transformations and sinks at project boundaries.

## Downloader and web

- **Source:** Authenticated catalogue calls initiated by `download.py`.
- **Sink:** `offline/manifest.json`, Hetzner objects, and rendered HTML.
- **Transformations:** Normalize section results into items, merge and transfer assets, save the manifest atomically, and render pages from it. FastAPI serves the generated site after web login.
- **Shape:** Upstream JSON → `Item` and asset records → manifest, content-addressed image/video objects, and HTML.
- **Evidence:** `download.py`, `fitstars/run.py`, `fitstars/manifest.py`, `fitstars/render.py`, `server/main.py`.

## TV pairing

- **Source:** The TV requests a pairing and presents the short code; a signed-in browser submits the code and a CSRF token.
- **Sink:** SQLite pairing and session records; a bearer token in the TV's encrypted preferences.
- **Transformations:** The browser approves the code; the initiating TV redeems its separate secret once. Only token and secret digests are persisted on the server.
- **Evidence:** `server/main.py`, `server/pairing.py`, `server/tv_api.py`, `android-tv/app/src/main/java/ru/fitstars/tv/MainActivity.kt`.

## TV catalogue and playback

- **Source:** A versioned TV snapshot file, TV session, and an opaque media ID. Manifest export is not yet implemented.
- **Sink:** Android TV catalogue and player.
- **Transformations:** Validate the TV session, return a page or pack, resolve an allowlisted media ID, and issue a temporary media link. The player obtains bytes from storage directly.
- **Shape:** `Snapshot` → `PackPage` or `Pack`; media ID → `MediaLink`.
- **Evidence:** `server/tv_api.py`, `server/media.py`, `android-tv/app/src/main/java/ru/fitstars/tv/PlaybackScreen.kt`.
