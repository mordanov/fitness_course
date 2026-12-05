# Data Flow — FitStars

> Sources, transformations and sinks at project boundaries.

## Downloader and web

- **Source:** Authenticated catalogue calls initiated by `download.py`.
- **Sink:** `offline/manifest.json`, Hetzner objects, and the published release under `offline/release`.
- **Transformations:** Normalize section results into items, merge and transfer assets, save the manifest atomically, and render pages from it. FastAPI serves the generated site after web login.
- **Shape:** Upstream JSON → `Item` and asset records → manifest, content-addressed image/video objects, and HTML.
- **Evidence:** `download.py`, `fitstars/run.py`, `fitstars/manifest.py`, `fitstars/publish.py`, `fitstars/render.py`, `server/main.py`.

## TV pairing

- **Source:** The TV requests a pairing and presents the short code; a signed-in browser submits the code and a CSRF token.
- **Sink:** SQLite pairing and session records; a bearer token in the TV's encrypted preferences.
- **Transformations:** The browser authenticates as the primary or an additional web account. Its account name is retained through pairing and redemption; only the digests of the TV token and pairing secret are stored.
- **Evidence:** `server/main.py`, `server/pairing.py`, `server/tv_api.py`, `android-tv/app/src/main/java/ru/fitstars/tv/MainActivity.kt`.

## TV connection history

- **Source:** TV session redemption, web disconnection by the primary account, or logout by the TV.
- **Sink:** Connection records in `tv.sqlite3`; the primary account reads a paged journal at `/tv/pair`.
- **Transformations:** Persist connection and explicit disconnection timestamps and the associated web accounts, without storing credentials in the journal. Recover existing session timestamps from their fixed lifetime and leave missing account names unknown.
- **Evidence:** `server/pairing.py`, `server/main.py`, `server/tv_api.py`.

## TV catalogue and playback

- **Source:** A versioned TV snapshot exported by the local publisher, TV session, and an opaque media ID.
- **Sink:** Android TV catalogue and player.
- **Transformations:** The server validates the TV session and filters packs by category before paginating. The publisher uses the training detail image, then the pack's training-list image, when an uploaded preview is available. The TV resolves allowlisted preview and playback IDs through the authenticated media endpoint and fetches bytes directly from storage.
- **Shape:** `Snapshot` → `PackPage` or `Pack`; training `cover_media` is optional; an allowlisted media ID → `MediaLink`.
- **Evidence:** `fitstars/publish.py`, `server/tv_api.py`, `server/media.py`, `android-tv/app/src/main/java/ru/fitstars/tv/MainActivity.kt`.

## Release publication and web playback

- **Source:** The local manifest; generation needs no upstream API or storage access.
- **Sink:** A single release containing `site/`, `tv.json`, `media.json`, and `profile.json`; only `site/` is mounted as static files.
- **Transformations:** The publisher maps object keys to opaque media IDs and atomically switches the release symlink. FastAPI pins one release on startup. Web pages request `/media/{media_id}`; authenticated requests receive short-lived redirects to storage.
- **Evidence:** `fitstars/publish.py`, `server/main.py`, `templates/player.js`.

## Personal lists

- **Source:** An authenticated browser or an account-bound TV session, a course selection or a playback event, and the published profile index.
- **Sink:** `profiles.sqlite3` in the persistent state directory; paginated personal lists served with `no-store`.
- **Transformations:** Validate the key against published courses or playable videos. Web writes require a cookie-bound CSRF token; TV writes use the bearer session's account. Both clients read the same account's records; TV history excludes videos outside the TV catalogue.
- **Evidence:** `fitstars/publish.py`, `server/profile.py`, `server/tv_api.py`, `templates/profile.js`.

## TV update

- **Source:** CI produces a signed, versioned APK when Android release inputs change. The production HTTPS origin serves it and `latest.json`. A debug build can also read a synthetic feed through ADB reverse on HTTP `127.0.0.1`.
- **Sink:** The TV's private cache and then the Android package installer.
- **Transformations:** Select a newer same-origin version, download with size bounds, verify checksum, package and signing certificate, then hand the app to Android with a read-only content URI.
- **Signing migration:** The first release after version 3 uses a pinned replacement certificate and is installed manually after uninstalling version 3. Later releases keep the same certificate for in-place updates.
- **Evidence:** `.github/scripts/release-tv.sh`, `.github/scripts/publish-tv.py`, `server/main.py`, `android-tv/app/src/main/java/ru/fitstars/tv/Updates.kt`.

## First-time TV app download

- **Source:** The published `latest.json` and the versioned APK on the updates volume.
- **Sink:** The login page and the public `/updates/tv/download` endpoint.
- **Transformations:** If the feed names an existing local APK for that version, the login page displays a link and a QR code for the stable endpoint. The endpoint issues a non-cacheable redirect to that APK. No web account or TV session is required for downloading the installer.
- **Evidence:** `server/main.py`.

## Storage privacy cutover

- **Source:** Object and bucket ACLs and the explicit read-only signer policy in the dedicated Hetzner bucket.
- **Sink:** `IgnorePublicAcls` suppresses effective access from all public ACLs, including on new objects. Existing object data and ACL metadata need not change.
- **Transformations:** Verify the scoped signer on a private object, apply the bucket controls, then verify unsigned denial and signed range reads. The optional ACL rewrite retains its independent public-policy and versioning guards.
- **Evidence:** `DEPLOY.md`, `fitstars/privacy_migration.py`.
