# CLAUDE.md

## Project

Personal-use grabber that builds a private **online clone** of the fitstars.ru content I
paid for. It covers four sections: `/blog/catalog`, `/recipes/catalog`, `/courses/catalog`
and `/programs/catalog`.
- Data comes from the core API (`https://core.fitstars.ru/api/v4`). Playwright is used only
  to log in and capture the API headers.
- Media (images and videos ≤720p, including YouTube) is uploaded to a public-read S3 bucket.
- Only HTML/CSS is written locally, to `./offline/`. It is served by the JWT-gated FastAPI
  app in `server/` (see `DEPLOY.md`).

The user owns a paid account. This is for private, personal viewing only.

Design: `docs/superpowers/specs/2026-11-23-fitstars-clone-design.md`,
plan: `docs/superpowers/plans/2026-11-23-fitstars-clone.md`.

## Communication

- Reply to the user in **Russian**. Code, comments, commits, logs: English.
- Be concise. Ask before making decisions not covered by this file or the spec.

## Hard rules

- **Never** commit or print secrets. Credentials live only in `.env`
  (`GC_EMAIL`, `GC_PASSWORD`, `S3_MEDIA_BASE_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`).
  Browser state lives in `.auth/`.
- `.gitignore` must contain: `.env`, `.auth/`, `offline/`, `recon/`, `.tmp/`, `.venv/`,
  `__pycache__/`, `*.log`.
- **Do not bypass DRM.** DRM-protected streams are marked `drm` and skipped.
- Be polite: one API worker, random 1–3 s pause between API calls, `MEDIA_CONCURRENCY`
  (2) parallel media transfers, exponential backoff on 429/5xx. Never parallelise logins.
  Stop the run if two re-logins happen with no successful call in between.
- Read-only: the only form ever submitted is login. Never call mutating endpoints
  (likes, progress, comments, "complete" buttons).
- Big files never stay on disk: videos go through `.tmp/` and are deleted after upload.

## Stack

- Python 3 in `.venv`, deps in `requirements.txt` (playwright, httpx, boto3, jinja2,
  beautifulsoup4, python-dotenv). System `yt-dlp` + `ffmpeg` (Homebrew), checked at startup.
- Entry point: `python download.py`, **no CLI options**. `python verify.py` checks S3 media and re-queues broken videos. Tunables are constants in `config.py`.
- Code: `fitstars/` (api, auth, assets, s3, manifest, run, render, html, models,
  `sections/{recipes,blog,packs}.py`), templates in `templates/`.

## Domain glossary

- **Section** — one of `blog`, `recipes`, `courses`, `programs`.
- **Post** — a blog article (`/blog/<category>/<slug>`).
- **Recipe** — `/recipes/<slug>`: ingredients, steps, nutrition, optional video.
- **Pack** — a course or program (`/courses/<slug>`, `/programs/<slug>`) holding trainings.
- **Training** — one workout/lesson inside a pack; item key `<section>/<slug>/<id>`.
- **Locked** — visible in the catalog but not available to the account; listed greyed out
  as "недоступно".
- **Asset** — an image or video of an item, stored in S3 under a content-addressed key
  (`img/<sha1>.<ext>`, `video/<sha1>.mp4`).
- **Manifest** — `offline/manifest.json`, the source of truth for incremental runs.

## Behaviour requirements

- Failures: skip, log, continue. Pages show a placeholder with a link to the original for
  any missing video. A summary is printed and `offline/failures.json` is written.
- Incremental: existing ok items are skipped, a pack is re-fetched when its trainings count
  changes, and S3 objects that already exist are never re-uploaded. Atomic writes
  (`*.part` → rename).

## Workflow

- No automated tests. Verify on one item, then one pack, then everything
  (`SLUG_FILTER` / `SECTION_FILTER` / `LIMIT_ITEMS`).
- Commit after each working milestone with a clear message.
