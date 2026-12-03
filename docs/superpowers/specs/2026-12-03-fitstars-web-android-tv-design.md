# FitStars: responsive web and Android TV

## Scope

Keep the existing web catalogue on desktop and make it comfortable to use on phones. Add a native Android TV app for Android 9 (API 28) and later. The web catalogue includes programs, courses, recipes, and blog posts. TV v1 includes programs, courses, and their trainings; it does not include recipes, blog posts, offline playback, or progress sync. Phones use the website, not a separate app.

Use fitstars.ru as a reference for catalogue hierarchy, card layout, typography, and spacing. Use the project's own styling and interface assets rather than copying the site's CSS, icons, or other brand assets. Adapt the design to each input method rather than sharing a screen layout between web and TV.

## First TV slice

On Android TV 9, the app shows a QR code and a short code. The user signs in on a phone and approves the TV. The app receives its own session, reads one test program and training from FastAPI, and plays one test video from private Hetzner storage. The same slice uses the real pairing, catalogue, and playback boundaries, with a single test record and asset. Using only the remote, the user can launch playback and press Back to return to the training, then return to the program catalogue with focus restored to the original card.

## Web experience

Keep the generated Jinja pages, existing URLs, and web sign-in. Adapt the navigation, catalogue cards, detail pages, and player for touch and small screens. All four sections remain reachable; typography and cards reflow without horizontal scrolling. The player retains inline playback and a fullscreen option. Missing assets show a placeholder; on the web, a missing video retains the link to the original page.

## TV experience

The app opens to Programs or Courses after pairing. The flow is catalogue → pack → training → fullscreen playback. Use large type, clear selection and focus indicators, and generous spacing for viewing from a distance. Arrows move between controls, OK selects, and Back returns one level and restores focus. Playback exposes pause and seek with the remote. Trainings without a playable video show an unavailable state; the TV app does not open a browser as a fallback.

## TV app updates

The first sideloaded APK supports in-app updates. From the catalogue, the app checks `https://fitness.miveralta.ru` for a newer build and downloads it automatically when no training is playing. It verifies the download checksum, package name, strictly newer version, and matching signing certificate before offering installation. Keep one stable application ID and signing key. The user can defer the update; accepting it opens the Android installer for confirmation. Android may also require the user to allow this install source the first time. No silent install, forced update, or interruption of an active training.

The update feed and APK contain no user or catalogue data. Keep them separate from the protected media and reachable even when the TV session expires; publish versioned artifacts over HTTPS and switch the feed only after the APK is available. If checking, downloading, verifying, or installing fails, keep the current app usable.

## Data and access

- The downloader and local manifest remain the source of truth. Publish a small, read-only snapshot for the TV API containing only programs, courses, trainings, and the fields needed to display and play them. Publish the snapshot atomically alongside the web update. Do not serve the raw manifest or failure report through the web document root. The TV app never contacts FitStars directly.
- Keep FastAPI as the access boundary. The phone pairing page uses the existing web sign-in and requires explicit approval of the displayed code. Pairing codes expire, are single-use, and have rate-limited attempts. The short code identifies the request; only the initiating TV, holding a separate secret, can redeem it. TV sessions are separate from web sessions, expire, and can be revoked. Protected API calls return `401` on session expiry instead of redirecting to an HTML login page; the app returns to pairing.
- Make stored media private in Hetzner. The generated web pages use same-origin media routes, and the TV app requests playback access for the selected training. FastAPI checks the session and resolves only known catalogue assets before issuing short-lived signed URLs. The storage endpoint serves media bytes directly, with range requests for seeking. Signed URLs are bearer links until expiry; do not log them or cache them in HTML. If a link expires, the clients request a fresh one and resume playback rather than restarting the training from the beginning.
- Publish and check the authenticated media path before closing public access. Apply private access to existing objects without re-downloading or re-uploading their contents, and stop marking future uploads `public-read`. Verify a direct unsigned URL is denied and the authenticated path works for both existing and newly uploaded objects.

## Failure handling and acceptance

- **Mobile web:** on narrow screens in iOS Safari and Android Chrome, reach all four sections, open a pack and training, and start and seek a video without horizontal page scrolling.
- **Android TV 9:** pair from a phone without typing a password on TV, browse both sections, open and play a training, pause and seek, and return with the remote to the previously focused card. The same flow must work on a newer Android TV version.
- **Recovery:** an expired pairing code offers a fresh code; a slow or unavailable network shows a retry action; a missing video shows an unavailable state; interrupted playback can resume from the current position when access and connectivity return.
- **Update:** on Android TV 9 and a newer version, go from a signed release to a higher version using the remote and system prompts, without re-pairing. Reject older, corrupt, wrong-package, and differently signed APKs.
- **Privacy:** unpaired TV clients and unauthenticated browsers cannot read the catalogue API or mint media links; private objects deny unsigned requests; signed URLs work only until expiry.
