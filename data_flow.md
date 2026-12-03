# Data Flow — FitStars

> Sources, transformations and sinks at project boundaries.

## Downloader and web

- **Source:** Authenticated catalogue calls initiated by `download.py`.
- **Sink:** `offline/manifest.json`, Hetzner objects, and rendered HTML.
- **Transformations:** Normalize section results into items, merge and transfer assets, save the manifest atomically, and render pages from it. FastAPI serves the generated site after web login.
- **Shape:** Upstream JSON → `Item` and asset records → manifest, content-addressed image/video objects, and HTML.
- **Evidence:** `download.py`, `fitstars/run.py`, `fitstars/manifest.py`, `fitstars/render.py`, `server/main.py`.

## TV catalogue and playback (contract only)

- **Source:** Planned snapshot derived from the manifest, TV session, and an opaque media ID.
- **Sink:** Android TV catalogue and player.
- **Transformations:** Validate the TV session, return a page or pack, resolve an allowlisted media ID, and issue a temporary media link. The player obtains bytes from storage directly.
- **Shape:** `Snapshot` → `PackPage` or `Pack`; media ID → `MediaLink`.
- **Evidence:** `server/contracts.py`, `android-tv/app/src/main/java/ru/fitstars/tv/Contracts.kt` and the approved TV design.
