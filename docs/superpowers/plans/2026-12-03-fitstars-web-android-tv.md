# FitStars Responsive Web and Android TV Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver, in one iteration, the responsive production site, a signed Android TV 9+ APK with in-app updates, and private access to the existing Hetzner media.

**Architecture:** Keep Jinja-generated pages and the downloader. Add a versioned catalogue snapshot, TV pairing and catalogue API to FastAPI; hand off media bytes to Hetzner after authorization. Build a native TV client against that API and ship the web/API/TV changes through one release checklist.

**Tech Stack:** Python 3.12, FastAPI, SQLite, Jinja, CSS, boto3, Docker/nginx, Kotlin, Compose for TV, Media3, Gradle/JDK 17, Android minSdk 28.

---

Design: [approved specification](../specs/2026-12-03-fitstars-web-android-tv-design.md). The walking skeleton is an early gate **inside** this iteration, not a separate deliverable. Production cutover is part of the iteration; if a gate fails, fix the failure before switching storage access. Do not copy upstream UI assets, run a new FitStars crawl for the release, or change DRM behavior.

## Inputs and release gates

- Production origin: `https://fitness.miveralta.ru`; integrate into existing `web-folders` using `documentation/onboarding.md`. Check DNS, TLS, container registry access and ability to publish a release and restart the service. Reuse provisioned access; no credentials in the plan or chat.
- The Hetzner bucket is dedicated to FitStars. Confirm its identity against the configured endpoint before migration. The runtime signer needs read access only; the migration operator needs permission to inspect/change applicable policy and ACLs. Verify capability on a dedicated test object before production changes. Do not use the downloader's write credentials in the web container.
- The installed `fa_tv` AVD is Android TV 12 (API 31, ARM64); reuse it for the newer runtime. Android TV 9 (API 28) acceptance still requires a device or working emulator/runner, which is not present in the inspected SDK. Use a release signing keystore stored outside Git and preserve the same key for future updates. If there is no existing key, generate one and arrange durable local storage and backup. First install by sideload, not through Google Play.
- JDK 17 is installed under `/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home`; Android SDK is at `/opt/homebrew/share/android-commandlinetools`. Verify `adb`, emulator boot and SSH before making changes that depend on them.

## Task 1: Lock the contracts

**Files:** `server/contracts.py`, `server/tv_contract.json`, `android-tv/app/src/main/java/ru/fitstars/tv/Contracts.kt`, `android-tv/settings.gradle.kts`, `android-tv/build.gradle.kts`, `android-tv/app/build.gradle.kts`.

- [ ] Define and version the persisted snapshot and HTTP responses. The initial contract is:

  ```text
  Snapshot  = {schema_version: 1, packs: Pack[]}
  Pack      = {section: "programs"|"courses", slug: string, title: string,
               cover_media: string|null, trainings: Training[]}
  Training  = {id: string, title: string, video_media: string|null}
  MediaLink = {url: string, expires_at: RFC3339 UTC timestamp}
  GET  /api/tv/v1/packs?section=&offset=&limit= -> {items: PackCard[], next_offset: int|null}
  GET  /api/tv/v1/packs/{section}/{slug}       -> Pack
  GET  /api/tv/v1/media/{media_id}           -> MediaLink
  GET  /media/{media_id}                     -> authenticated no-store redirect
  POST /api/tv/v1/pairings                   -> {code, device_secret, expires_at}
  POST /api/tv/v1/pairings/redeem {device_secret} -> {state: "pending"} | {token, expires_at}
  GET/POST /tv/pair                         -> signed-in confirmation page/form
  POST /tv/sessions/{id}/revoke              -> signed-in revocation
  GET  /updates/tv/latest.json               -> {version_code: int, apk_path: string, sha256: string}
  ```

  `PackCard` is `Pack` without `trainings`; IDs are opaque and are not user-provided S3 paths. Give API `401` on session failure, `404` for non-existent assets, `410` for expired pairing, and `429` for throttling. Bound pagination. Define the SQLite pairing/session interfaces, snapshot loader, media signer and Android API client against these types first.
- [ ] Add matching fixture-based contract checks (`python -m compileall -q server`; in `android-tv/`, `./gradlew :app:compileDebugKotlin`). Commit contracts and toolchain before implementation.

## Task 2: Prove the end-to-end TV slice

**Files:** `server/main.py`, `server/pairing.py`, `server/tv_api.py`, `server/media.py`, `server/requirements.txt`, `requirements-dev.txt`, `Dockerfile`, `tests/test_tv_api.py`, `tests/test_pairing.py`, `tests/test_media.py`, `android-tv/app/src/main/AndroidManifest.xml`, `android-tv/app/src/main/java/ru/fitstars/tv/{MainActivity,FitStarsApi,PlaybackScreen}.kt`.

- [ ] Add `pytest` in `requirements-dev.txt`, including the existing root and server requirements, and install with `.venv/bin/python -m pip install -r requirements-dev.txt`. Add boundary tests before handlers. With a temporary SQLite file, controllable clock, test snapshot and fake signer, check unauthenticated catalogue/mint → `401`; unauthenticated or forged approval → rejected; pending → approved → redeemed exactly once by the initiating device; expiry, throttling and revocation deny access; invalid or unknown media IDs never reach the signer. Run `.venv/bin/python -m pytest -q tests/test_pairing.py tests/test_tv_api.py tests/test_media.py`; expect failures of the new paths before implementation.
- [ ] Implement pairing with a short, expiring code and separate high-entropy device secret, hashed at rest. Require an authenticated phone session, explicit confirmation and CSRF protection. Redeem atomically; persist expiring, revocable hashed TV sessions in SQLite outside the static mount. Use the existing web login; preserve valid return-to-pairing behavior without external redirects. Exclude codes, tokens and signed URLs from logs.
- [ ] Implement authenticated API/media routes before mounting static content. Sign only allowlisted media and keep deployment secrets server-side. On Android use Keystore-backed session storage, HTTPS production origin, QR plus manual-code fallback, and paced polling. Enable the TV launcher and non-touch use. Play one authorized private test MP4 using Media3.
- [ ] Rerun the boundary suite. Install the debug slice with `adb install -r android-tv/app/build/outputs/apk/debug/app-debug.apk` and prove on API 28 that the remote alone can pair, play the test asset, and return to the original card with focus restored. Commit the working slice before broadening it.

## Task 3: Publish the real snapshot and move web media to authenticated URLs

**Files:** `fitstars/publish.py`, `fitstars/render.py`, `download.py`, `server/tv_api.py`, `server/media.py`, `templates/_macros.html`, `templates/player.js`, `tests/test_publish.py`, `tests/test_media.py`.

- [ ] Add tests with a small manifest containing all four sections, a locked pack, missing media and a shared asset. Expect only eligible TV records, a media allowlist spanning all web sections, and no raw manifest, upstream headers or failure report in the generated web root. Check an existing page path is retained and generated uploaded-asset URLs are same-origin.
- [ ] Implement a no-network publishing command (`.venv/bin/python -m fitstars.publish`) that rebuilds a staged release from the current local manifest. Export the versioned TV snapshot plus media index outside the HTML root, and publish them as one release with the site. Also call the publisher from the existing download flow. Test atomic replacement so a failed generation cannot replace the last valid release.
- [ ] Serve the generated web root alone, not `offline/` wholesale. Route generated image and video references through `/media/{media_id}`; preserve placeholders and the original-page link for a missing web video. Return `Cache-Control: no-store` for links/redirects. For a video request failing after link expiry, reload the authenticated route once, restore the position and respect paused state; offer manual retry if it fails again.
- [ ] Run `.venv/bin/python -m pytest -q tests/test_publish.py tests/test_media.py tests/test_tv_api.py`, generate the real release without FitStars access, and confirm its HTML and snapshot have no direct public storage links. On a private test MP4, verify a signed Range request returns `206` and seeking works. Commit the publisher and web media changes.

## Task 4: Finish mobile web and TV experiences

**Files:** `templates/{base,index,section,pack,training,_macros}.html`, `templates/style.css`, `android-tv/app/src/main/java/ru/fitstars/tv/{MainActivity,FitStarsApi,CatalogScreen,PackScreen,PlaybackScreen}.kt`, `android-tv/app/src/androidTest/java/ru/fitstars/tv/TvNavigationTest.kt`.

- [ ] Adapt existing site navigation and cards for touch and small screens; use the approved visual hierarchy and original styles. Preserve each section, search and existing URLs. On Safari/iOS and Chrome/Android at narrow widths, open all four sections and check no page overflow, then open a pack/training and verify video inline, fullscreen and seek.
- [ ] Wire both TV sections, paged cards, pack details and training selection to the production API contract. Persist per-screen focus/scroll while in the navigation stack. On playback errors or link expiry, request a fresh URL and restore the current position; show retry/unavailable states and return to pairing on `401`. Do not add progress sync.
- [ ] Add a TV instrumentation case for D-pad → pack → training → player → Back with focus restored, using a fixture backend. Run `./gradlew :app:testDebugUnitTest :app:connectedDebugAndroidTest` from `android-tv/`. Smoke-test pause, seek, network loss/retry, and an unavailable training on API 28 and a newer TV runtime. Commit mobile and TV work.

## Task 5: Add signed TV app updates

**Files:** `android-tv/app/src/main/java/ru/fitstars/tv/updates/{UpdateChecker,ApkVerifier,UpdateController}.kt`, `android-tv/app/src/main/AndroidManifest.xml`, `android-tv/app/src/main/res/xml/update_paths.xml`, `android-tv/app/build.gradle.kts`, `android-tv/app/src/test/java/ru/fitstars/tv/updates/UpdateControllerTest.kt`, `server/main.py`, `DEPLOY.md`.

- [ ] Lock the app's package ID and release signing setup. Define an update checker taking the installed version and returning a strictly newer release or no update; accept a relative versioned APK path only under `/updates/tv/` on the configured HTTPS origin. Add controller tests for no update, active playback deferral, successful download, checksum/signature/package/version failures, and retry after interruption. Run `./gradlew :app:testDebugUnitTest` from `android-tv/` before and after the implementation.
- [ ] Fetch the feed without the TV session; reject off-origin redirects, bound download size, save to a private temporary file, and promote only after checksum, package ID, exact advertised version, and installed release signer match. Auto-download only outside playback, let the user defer, and use a `FileProvider` URI and Android's installer on confirmation. Prompt for per-source installation permission only when required. Reuse the `family-archive` installer pattern as a reference, not its app identity or signing key.
- [ ] Publish a signed APK with a versioned immutable path, then atomically replace `latest.json` with a non-cached response. Serve only the APK release directory, not catalogue or media files, through the unauthenticated update routes. Verify two versions signed with the same key update via system prompts without losing the TV session on API 28 and API 31; confirm cancellation leaves the old app usable. Commit the updater and release instructions.

## Task 6: Stage, onboard, cut over, and accept production

**Files:** `fitstars/s3.py`, `fitstars/privacy_migration.py`, `tests/test_privacy_migration.py`, `DEPLOY.md`, `.env.example` (preserve pre-existing edits), VPS `web-folders` configuration, `android-tv/app/build.gradle.kts`.

- [ ] Test private upload options and migration with a fake S3 client: discovery is read-only, writes require explicit apply, only the approved bucket/scope is changed, reruns are idempotent and failures are resumable. Run `.venv/bin/python -m pytest -q tests` before and after the change. Remove `public-read` and public cache directives from new uploads; do not rewrite existing object bytes.
- [ ] Add deployment instructions, separate signer credentials and persistent pairing volume, and publish the site, index and snapshot as one release against a versioned container image. Keep the prior app and content release for rollback. On VPS, before changing public access, verify HTTPS, phone login, mobile site, TV pairing, unauthorized denial, and signed read/seek against an already-private test asset.
- [ ] Follow `web-folders/documentation/onboarding.md`: register `fitstars-course` in `sites.yaml`; add three nginx templates with no `/api/` rewrite; add the single FastAPI service, nginx integration, env placeholders, and deploy workflow template plus its FitStars copy. Keep SQLite on a dedicated volume; no Postgres or Redis. Add the required web icons and manifest, issue or reuse the certificate, validate Compose and nginx, and verify `https://fitness.miveralta.ru/health`.
- [ ] Inventory effective public access (policy, bucket/object ACLs, as supported by Hetzner), record resumable scope and audit counts, and apply private access only to that scope. Stop cutover on an unexpected policy, failed signed read or unaccounted public object. Use bounded, retryable metadata operations; do not redownload or upload media. Recheck effective permissions and probe unsigned image and video URLs from a fresh client; expect denial. Already cached public copies cannot be recalled. Roll back to a known-good **authenticated** release if needed; do not automatically re-open public access.
- [ ] Build `./gradlew :app:assembleRelease` with the production HTTPS origin and release key, and verify the resulting APK with `apksigner verify`. Sideload it on Android TV 9 and verify the full production flow and `401`/sign-in behavior against the real origin. Repeat a smoke test on newer TV, Safari and Android Chrome. Confirm an unsigned fetch fails and a signed fetch and seeking work for both an existing and a newly uploaded private test object.
- [ ] Commit code and deployment documentation (no secrets or APK in Git). Hand over the signed APK and checksum, production URL, tested Android versions, release revision and cutover result. Done means both client experiences work on production and the scoped Hetzner objects deny anonymous access.
