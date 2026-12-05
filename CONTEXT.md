# FitStars

A private web catalogue and Android TV client. The downloader maintains the content used by both.

## Language

**Section**:
One of Blog, Recipes, Courses, or Programs. TV only includes Courses and Programs.
<!-- source: fitstars/render.py:15, server/contracts.py:6 -->

**Item**:
A manifest record for a post, recipe, pack, or training. Its status says whether its content is available.
<!-- source: fitstars/models.py -->

**Pack**:
A course or program containing trainings.
_Avoid_: Playlist
<!-- source: fitstars/sections/packs.py, server/contracts.py:23 -->

**Training**:
A workout or lesson within a pack. Its video and preview image may be unavailable independently.
<!-- source: fitstars/sections/packs.py, server/contracts.py:9 -->

**Asset**:
An image or video associated with an item and uploaded separately from the page.
<!-- source: fitstars/models.py, fitstars/assets.py -->

**Manifest**:
The downloader's persistent record of items, section order, and asset state.
_Avoid_: TV snapshot
<!-- source: fitstars/manifest.py -->

**TV snapshot**:
The versioned read-only view of TV packs and trainings, separate from the downloader's manifest.
<!-- source: server/contracts.py -->

**TV pairing**:
The one-time process that lets a signed-in web user approve an initiating TV and grant it a TV session.
<!-- source: server/contracts.py, docs/superpowers/specs/2026-12-03-fitstars-web-android-tv-design.md -->

**Web account**:
A login for the private catalogue that can approve TV pairing. The primary web account also manages existing TV sessions.
<!-- source: server/main.py -->

**TV session**:
A TV's revocable authorization, separate from the browser login. New sessions retain the approving web account for access to its personal lists.
<!-- source: server/contracts.py, docs/superpowers/specs/2026-12-03-fitstars-web-android-tv-design.md -->

**TV connection history**:
The primary web account's record of TV sessions, their connection times and approving accounts, and any explicit disconnection. Session expiry is not a disconnection by a user.
<!-- source: server/pairing.py, server/main.py -->

**Catalogue category**:
A saved label used to filter one section. For recipes this is the dish type.
<!-- source: fitstars/render.py -->

**Favorites**:
A web account's saved courses, shared with TVs paired under that account.
<!-- source: server/profile.py -->

**Watch history**:
A web account's recently watched individual videos, newest first. TV shows only trainings it can play.
<!-- source: server/profile.py -->

**TV release**:
A newer, signed APK for the same installed TV application, advertised by the update feed.
<!-- source: server/contracts.py, android-tv/app/src/main/java/ru/fitstars/tv/Updates.kt -->
