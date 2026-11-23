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
- Catalog lists (POST, body `{"page": N, "sort": {"by": ..., "direction": "desc"}}`, paginated,
  stop when `links.next` is null): `/blog/posts` → `posts[]` (15/page, ~2600),
  `/recipes` → `recipes[]` (12/page, ~280), `/courses/filtered` → `courses[]` (53),
  `/programs/filter` → `packs[]` (16/page, 359). List entries carry `slug`; blog entries carry
  `main_category.slug`; pack entries carry `is_enabled_for_user` and `trainings_count`.
- Details (GET): `/blog/posts/<main_category.slug>/<slug>` → `post` (403 without the category),
  `/recipes/<slug>` → `recipe`, `/courses/<slug>` → `course`, `/programs/<slug>` → `pack`,
  `/courses|programs/<slug>/trainings/<id>` → `training`.
  Trainings of a pack: POST `/courses|programs/<slug>/trainings` `{"page":1}` → `trainings[]` (not paginated).
- Blog `content` contains Twig placeholders (`{{ banner_block|raw }}`, `{{ post_123|raw }}`) — stripped.
- The subscription enables everything: all 412 packs are `is_enabled_for_user=true`,
  ~5250 trainings, ~1840 h of video → ~2.5–3.5 TB in S3 at 720p.
- Video: Kinescope HLS, `hls_url` present in JSON (`training.video.hls_url`, `recipe.kinescope.hls_url`,
  `pack.kinescope.hls_url`), up to 1080p (we take **max 720p**), H.264/AAC, **no DRM**,
  manifest fetchable without cookies. Items may also have a
  YouTube link (`training.video.video`, `recipe.video_link`, `pack.video`), usually the same video.
- Images: `s.fitstars.ru`, `kinescopecdn.net`, `static.fitstars.ru`, `*.edgecore.ru`.

## Architecture

```
download.py              entry point, no CLI options
config.py                constants (BASE_URL, API_URL, OUTPUT_DIR, concurrency, delays, limits)
fitstars/models.py       data contracts (Item, AssetSpec, AssetState) + small constructors
fitstars/auth.py         Playwright login, storage state reuse, capture API headers
fitstars/api.py          httpx client: headers, polite delay, backoff on 429/5xx, logout detection
fitstars/html.py         clean API HTML (Twig, scripts), rewrite images/links at render time
fitstars/sections/       blog.py, recipes.py, packs.py (courses + programs) — list + fetch + normalise
fitstars/run.py          shared upsert: fetch → hash → normalise → merge assets → enqueue media
fitstars/assets.py       media queue: image (httpx, in memory) or video (yt-dlp → .tmp/) → S3 → delete
fitstars/s3.py           boto3 client (endpoint + bucket derived from S3_MEDIA_BASE_URL), multipart upload
fitstars/manifest.py     load/save offline/manifest.json atomically (throttled)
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
      "key": "recipes/<slug>", "section": "recipes", "slug": "...", "title": "...",
      "status": "ok|failed|locked", "error": "", "source_url": "https://fitstars.ru/...",
      "hash": "<sha256 of API JSON>", "data": { "...normalised fields..." },
      "assets": {
        "<primary source url>": {"kind": "image|video", "sources": ["hls", "youtube"],
                                 "s3_key": "img/<sha1>.png | video/<sha1>.mp4",
                                 "status": "pending|done|failed", "size": 0, "error": ""}
      }
    }
  },
  "order": {"blog": ["..."], "recipes": ["..."], "courses": ["..."], "programs": ["..."]}
}
```

Courses/programs store trainings as child items `courses/<slug>/<training_id>`.
Incremental: an existing `ok`/`locked` item is not re-fetched (`REFETCH_EXISTING = False`), except a
pack whose `trainings_count` in the catalog changed. `failed` items are retried every run.

## Media / S3

- Objects are uploaded with `ACL=public-read` (the bucket itself is private; verified 2026-11-23).
  URL = `S3_MEDIA_BASE_URL/<key>`. Keys are content-addressed by source URL, so they are stable,
  deduplicated across items, and unguessable without the source URL:
  images `img/<sha1(url)><ext>`, videos `video/<sha1(primary source url)>.mp4`.
- Asset done ⇔ status `done` in manifest. Before downloading, an S3 HEAD on the key skips work
  already uploaded (by another item or an interrupted run).
- Video source priority: Kinescope `hls_url` → YouTube URL → if both fail, placeholder with link
  to original. Both via `yt-dlp -f "bestvideo[height<=720]+bestaudio/best[height<=720]/best"
  --merge-output-format mp4` into `.tmp/`, upload (multipart), delete.
  Course/program promo video (`pack.kinescope.hls_url`, `pack.video`) is also downloaded.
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
- 429/5xx: exponential backoff. 401/403: re-capture headers (re-login if the browser session is
  gone) and retry once; still 401/403/404 → item `locked`. Two re-logins in a row without a
  successful API call in between → stop the run.
- DRM detected: fail with reason `drm`.

## Politeness / rules

One API worker, random 1–3 s between API calls, 2 concurrent media transfers, read-only
(GET details + listing POSTs only; login is the only form submit). Secrets only in `.env`.

## Verification (manual)

1. One recipe (`LIMIT_ITEMS=1`, `SECTION_FILTER="recipes"`) — page renders, image/video from S3 play.
2. One program with trainings. 3. Full run. 4. Re-run → zero downloads/uploads.

## Docs

Update CLAUDE.md, README.md, DEPLOY.md (service `fitstars-course`), `.env.example`.
Remove PROMPT.md, `gcd/`, `upload_media.py`, cooking-specific recon.
