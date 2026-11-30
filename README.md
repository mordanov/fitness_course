# FitStars Clone

Private online copy of the fitstars.ru content I have paid access to. It covers four sections:
`/blog/catalog`, `/recipes/catalog`, `/courses/catalog` and `/programs/catalog`.

The grabber reads fitstars' core API (`core.fitstars.ru/api/v4`). It uploads all media (images and
videos up to 720p) to a public-read S3 bucket (Hetzner Object Storage). Then it renders a clean static
HTML site into `./offline/`, and that site loads media straight from S3. The site is served by the
JWT-gated FastAPI server in `server/` (see `DEPLOY.md`).

## Requirements

- Python 3 with `.venv`, `pip install -r requirements.txt`, `playwright install chromium`
- `brew install yt-dlp ffmpeg` (keep yt-dlp current: `brew upgrade yt-dlp`; YouTube needs its `deno` dependency)
- `.env` (see `.env.example`): `GC_EMAIL`, `GC_PASSWORD` (fitstars login), `S3_MEDIA_BASE_URL`
  (`https://<endpoint>/<bucket>`), `S3_ACCESS_KEY`, `S3_SECRET_KEY`

## Usage

```bash
.venv/bin/python download.py | tee -a run.log
.venv/bin/python verify.py | tee -a verify.log   # check S3 media; broken ones are re-queued
cd offline && python -m http.server 8000   # local preview
```

A Chromium window opens once to log in. After that, headers are captured and the run goes through the API.
The run is incremental: re-running only fetches new, failed or changed packs, and S3 objects that
already exist are never uploaded again. Interrupting with Ctrl-C is safe.
On network errors (DNS, connection) media workers wait for the network to come back and retry
instead of failing; yt-dlp aborts on missing HLS fragments, so incomplete videos are never uploaded.

`verify.py` checks every `done` asset: it must exist in S3 with the recorded size, and videos must be
complete (ffprobe frame counts vs container duration vs source duration). Broken objects are deleted
and set to `pending`; re-run `download.py` to fetch them. Stale multipart uploads are aborted.

## Configuration (`config.py`, no CLI options)

| Constant | Default | Meaning |
|---|---|---|
| `SECTION_FILTER` | `()` | sync only these sections, e.g. `("recipes",)` |
| `LIMIT_ITEMS` | `0` | max items per section and trainings per pack (0 = all) |
| `SLUG_FILTER` | `""` | sync only the item with this slug |
| `REFETCH_EXISTING` | `False` | re-fetch items already in the manifest |
| `API_DELAY` | `(1.0, 3.0)` | random pause between API calls, seconds |
| `MEDIA_CONCURRENCY` | `2` | parallel media transfers |
| `YTDLP_FORMAT` | ≤720p | yt-dlp format selector |

## Output

```
offline/
  index.html, style.css, favicon.*
  <section>/index.html                 card grid with search
  <section>/<slug>/index.html          post / recipe / course / program
  <section>/<slug>/<training>/index.html
  manifest.json                        incremental state (source of truth)
  failures.json                        failed items and media of the last run
S3: img/<sha1>.<ext>, video/<sha1>.mp4  (content-addressed, immutable)
```

## Constraints

- No DRM bypass: DRM streams are marked `drm` and skipped.
- Read-only: the only form ever submitted is the login form.
- Polite: one API worker with random delays, backoff on 429/5xx, and the run stops after two failed re-logins.
