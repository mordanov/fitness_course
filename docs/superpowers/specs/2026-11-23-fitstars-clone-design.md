# Fitstars online clone — design

## Goal

Private online copy of content available to my fitstars.ru account, in four sections:
`/blog/catalog`, `/recipes/catalog`, `/courses/catalog`, `/programs/catalog`.
Reuses the cooking-course downloader (design, manifest/render approach, JWT-gated server).
All media (images, video, files) goes to a public S3 bucket; only HTML/CSS is stored locally/on the VPS.

## Scope

- Blog and recipes: everything listed in the catalogs.
- Courses and programs: only items with `is_enabled_for_user == true`; trainings that are not
  accessible are listed greyed out as "недоступно".
- Not saved: comments, "similar"/"useful" blocks, banners, progress, favourites.

## Recon findings (2026-11-23)

- fitstars.ru is a Nuxt SPA backed by JSON API `https://core.fitstars.ru/api/v4`.
- API requires headers `authorization: Bearer …`, `api-token`, `x-device` (+ origin/referer).
  They are captured in memory from a live browser request after login; never logged or stored in git.
  Auth state persists in `.auth/fitstars.json`; login page `https://fitstars.ru/login`.
- Endpoints (GET): `/blog/posts/<category>/<slug>`, `/recipes/<slug>`, `/courses/<slug>`,
  `/programs/<slug>`, `/courses|programs/<slug>/trainings/<id>`. Catalog list endpoints
  (`/programs/filter`, `/courses/filtered`, blog/recipe lists) are called by the SPA with
  parameters/method still to be pinned down in implementation step 1.
- Video: Kinescope HLS, `hls_url` present in JSON (`training.video.hls_url`, `recipe.kinescope.hls_url`),
  up to 1080p, H.264/AAC, **no DRM**, manifest fetchable without cookies. Items may also have a
  YouTube link (`training.video.video`, `recipe.video_link`, `pack.video`), usually the same video.
- Images: `s.fitstars.ru`, `kinescopecdn.net`, `static.fitstars.ru`, `*.edgecore.ru`.

## Architecture

```
download.py              entry point, no CLI options
config.py                constants (BASE_URL, API_URL, OUTPUT_DIR, concurrency, delays, limits)
fitstars/auth.py         Playwright login, storage state reuse, capture API headers
fitstars/api.py          httpx client: headers, polite delay, backoff on 429/5xx, logout detection
fitstars/sections/       blog.py, recipes.py, courses.py, programs.py — list + fetch + normalise
fitstars/assets.py       download image/file (httpx) or video (yt-dlp) to .tmp/, upload, delete
fitstars/s3.py           boto3 client (endpoint + bucket derived from S3_MEDIA_BASE_URL), multipart upload
fitstars/manifest.py     load/save offline/manifest.json atomically
fitstars/render.py       Jinja2 → offline/ from manifest only
templates/               base, index, section, article, recipe, pack (course/program), training, style.css
server/main.py           FastAPI JWT login + static offline/ (unchanged except branding/cookie name)
```

Flow: login (browser) → capture headers → close browser → for each section: list items → fetch item
JSON → hash → if new/changed: normalise, register assets → process pending assets (2 concurrent)
→ save manifest after each item → render whole site → print failure summary.

## Manifest

```json
{
  "items": {
    "recipes/<slug>": {
      "section": "recipes", "slug": "...", "title": "...", "uuid": "<uuid4>",
      "hash": "<sha256 of API JSON>", "data": { "...normalised fields..." },
      "assets": {
        "<source_url>": {"kind": "image|video|file", "s3_key": "<uuid>/<name>",
                          "status": "pending|done|failed", "size": 0, "error": ""}
      }
    }
  },
  "order": {"blog": ["..."], "recipes": ["..."], "courses": ["..."], "programs": ["..."]}
}
```

Courses/programs store trainings as child items `courses/<slug>/<training_id>`.
`uuid` is stable across re-parses so S3 URLs never change.

## Media / S3

- Public bucket; URL = `S3_MEDIA_BASE_URL/<uuid>/<name>`; unguessable uuid per item.
- Asset done ⇔ status `done` in manifest (verified by S3 HEAD only if `size` missing).
- Video source priority: Kinescope `hls_url` → YouTube URL (only if no `hls_url`) → if both fail,
  placeholder with link to original. Both via `yt-dlp -f bestvideo+bestaudio --merge-output-format mp4`
  into `.tmp/`, upload, delete. Course/program promo video (`pack.video`, YouTube-only) is also downloaded.
  YouTube bot-check/sign-in errors → asset `failed`, no workarounds.
  Only one video occupies local disk at a time per worker.
- Images inside blog HTML are rewritten to S3 URLs.

## Output

```
offline/
  index.html                      4 section cards
  assets/style.css, favicons
  blog/index.html, blog/<slug>/index.html
  recipes/index.html, recipes/<slug>/index.html
  courses/index.html, courses/<slug>/index.html, courses/<slug>/<training_id>/index.html
  programs/ ... same as courses
  manifest.json, failures.json
```

All internal links relative; media from S3.

## Error handling

- Item/asset failure: skip, log, placeholder with link to original, entry in `failures.json`,
  retried on next run.
- 429/5xx: exponential backoff. 401/403: re-capture headers once; two consecutive logouts → stop.
- DRM detected: fail with reason `drm`.

## Politeness / rules

One API worker, random 1–3 s between item requests, 2 concurrent media transfers, read-only
(GET only; login is the only form submit). Secrets only in `.env`.

## Verification (manual)

1. One recipe (`LIMIT_ITEMS=1`, `SECTION_FILTER="recipes"`) — page renders, image/video from S3 play.
2. One program with trainings. 3. Full run. 4. Re-run → zero downloads/uploads.

## Docs

Update CLAUDE.md, README.md, DEPLOY.md (service `fitstars-course`), `.env.example`.
Remove PROMPT.md, `gcd/`, `upload_media.py`, cooking-specific recon.
