# FitStars Clone Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Grab four fitstars.ru sections (blog, recipes, courses, programs) via its core API, push all media (images and videos up to 720p) to a public-read Hetzner S3 bucket, and render a clean static HTML site served by the existing JWT-gated FastAPI server.

**Architecture:**
- Playwright logs in once and captures the API headers (Bearer + api-token).
- An httpx `Api` client paginates the catalogs and fetches item details.
- Per-section normalisers turn raw JSON into template data and a list of `AssetSpec`s.
- A `MediaQueue` with 2 workers uploads images and videos to content-addressed S3 keys. Videos go through yt-dlp → `.tmp` → S3.
- `manifest.json` drives incremental runs. Jinja2 renders `offline/` with S3 URLs.

**Tech Stack:** Python 3 (.venv), Playwright, httpx, boto3, Jinja2, BeautifulSoup4, yt-dlp, ffmpeg, FastAPI (server).

**Spec:** `docs/superpowers/specs/2026-11-23-fitstars-clone-design.md`

**Testing:** By project rule (CLAUDE.md) there is no automated test suite. Each task ends with a stdin smoke script, run against `recon/` samples or one live call, with expected output given.

---

## File structure

| File | Responsibility |
|---|---|
| `config.py` | constants plus `.env` values (rewritten) |
| `fitstars/models.py` | TypedDicts `AssetSpec`, `AssetState`, `Item`; helpers `url_of`, `image_specs`, `video_spec`, `short_error` |
| `fitstars/html.py` | `clean_html`, `rewrite_html` (blog/pack HTML sanitising and URL rewriting) |
| `fitstars/sections/{recipes,blog,packs}.py` | `normalise*` and `async sync(run, ...)` per section |
| `fitstars/s3.py` | thin boto3 wrapper (public-read, immutable cache) |
| `fitstars/manifest.py` | load / atomic save / throttled save / failures |
| `fitstars/auth.py` | Playwright login and header capture |
| `fitstars/api.py` | httpx client: pacing, backoff, re-login, pagination |
| `fitstars/assets.py` | S3 keys, tool check, yt-dlp wrapper, `MediaQueue` |
| `fitstars/run.py` | `Run`: list_entries, upsert, set_order, merge_assets |
| `fitstars/render.py` | `render_site(manifest, s3_base)` |
| `templates/*` | base, _macros, index, section, article, recipe, pack, training, style.css, favicon |
| `download.py` | entry point (no CLI options) |
| `server/main.py` | rebrand only |
| `README.md`, `DEPLOY.md`, `CLAUDE.md` | docs |
| delete | `gcd/`, `recon.py`, `templates/lesson.html` |

Data contracts (Task 2) come first. Every later task codes against them.

---

### Task 1: Config, deps, spec commit
**Files:** rewrite `config.py`; modify `requirements.txt` (+`boto3`) and `.gitignore` (+`.tmp/`).

- [ ] Write `config.py`:
  - `load_dotenv(Path(__file__).with_name(".env"))`.
  - `SITE_URL="https://fitstars.ru"`, `API_URL="https://core.fitstars.ru/api/v4"`, `LOGIN_URL=SITE_URL+"/login"`, `AUTH_STATE=Path(".auth/fitstars.json")`, `OUTPUT_DIR=Path("offline")`, `TMP_DIR=Path(".tmp")`.
  - `GC_EMAIL`, `GC_PASSWORD`, `S3_MEDIA_BASE_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` from env.
  - `SECTIONS=("recipes","blog","courses","programs")`, `SECTION_FILTER=()`, `LIMIT_ITEMS=0`, `SLUG_FILTER=""`, `REFETCH_EXISTING=False`.
  - `LIST_SORT={"blog":{"by":"created_at","direction":"desc"}, "courses":…, "programs":…, "recipes":{"by":"id","direction":"desc"}}`.
  - `API_DELAY=(1.0,3.0)`, `MAX_RETRIES=4`, `MEDIA_CONCURRENCY=2`, `MANIFEST_SAVE_INTERVAL=60`.
  - `YTDLP_FORMAT="bestvideo[height<=720]+bestaudio/best[height<=720]/best"`.
- [ ] Verify: `.venv/bin/pip install -r requirements.txt -q && .venv/bin/python -c "import config,boto3;print(config.API_URL, bool(config.S3_ACCESS_KEY))"` prints the URL and `True`.
- [ ] Copy this plan to `docs/superpowers/plans/2026-11-23-fitstars-clone.md`. Commit the spec, plan and config: `chore: fitstars config, spec and plan`.

### Task 2: Contracts — `fitstars/models.py`
- [ ] `AssetSpec(TypedDict): id:str; kind:Literal["image","video"]; sources:list[str]`.
- [ ] `AssetState(AssetSpec, total=False): s3_key:str; status:Literal["pending","done","failed","drm"]; size:int; error:str`.
- [ ] `Item(TypedDict, total=False): key, section, slug, title, status:Literal["ok","failed","locked"], error, hash, source_url, data:dict, assets:dict[str,AssetState]`.
- [ ] `Normalised = tuple[dict, list[AssetSpec]]`.
- [ ] Helpers:
  - `url_of(v)`: accepts a dict with `url`/`path` or a str; turns `//x` into `https://x`; returns `""` for empty input.
  - `image_specs(urls)`: dedupe; `id=url`.
  - `video_spec(*sources)`: drops empty sources; `id` = first source; returns `None` if there are no sources.
  - `short_error(exc)`: first line, ≤200 chars.
- [ ] `fitstars/sections/__init__.py`: docstring with the section contract. `normalise(raw)->Normalised`, and the data must contain `title`, `subtitle`, `card_image`. `async sync(run)`.
- [ ] Verify: `python -c "from fitstars.models import *; print(url_of({'url':'//a/b'}), video_spec('', 'x'))"` → `https://a/b {'id': 'x', 'kind': 'video', 'sources': ['x']}`.
- [ ] Commit `feat: fitstars data contracts`.

### Task 3: `fitstars/html.py`
- [ ] `clean_html(html)->tuple[str,list[str]]`:
  - Regex-strip `{{…}}` and `{%…%}`.
  - BS4: remove `script`, `style`, `form`, `iframe` (except YouTube → keep a link), `noscript`.
  - Drop `srcset`/`sizes`; remove empty `<p>`.
  - Collect `img[src]` (absolutised).
- [ ] `rewrite_html(html, image_url:Callable[[str],str], link_url:Callable[[str],str|None])->str`:
  - `img src` → `image_url(src)`.
  - `a[href]` on fitstars.ru → `link_url` when it returns a value.
  - Other external `a` → `target=_blank rel=noopener`.
- [ ] Verify on `recon/probe4/015_*.json` `content`: no `{{` in the output; the image count is printed and > 0.
- [ ] Commit.

### Task 4: `sections/recipes.py`
- [ ] `normalise(raw)` returns data:
  - title; subtitle `"{type} · {N} мин"`; card_image/image.
  - cook_time, servings, portion_weight, portion, per100 (kcal/protein/fat/carbs).
  - `ingredients=[{name, amount:"{weight} {unit}"}]`.
  - `steps=[{n,text,image:url_of(gcore_image_link or step_image)}]`.
  - `video = video_spec(kinescope.hls_url, video_link)`.
  - Assets: `image_specs([image]+step images)` + video.
- [ ] `async sync(run)`: `entries = await run.list_entries("recipes","/recipes","recipes")`. For each entry: `run.upsert("recipes", f"recipes/{slug}", slug, f"{SITE_URL}/recipes/{slug}", fetch=lambda: api.get(f"/recipes/{slug}"), normalise=normalise)`. Then `run.set_order("recipes", keys)`.
- [ ] Verify: normalise the recon recipe sample; print the title, step count, ingredient count and the asset kinds.
- [ ] Commit.

### Task 5: `sections/blog.py`
- [ ] `category_slug(entry)` = `main_category.slug` or the first `categories[].slug`.
- [ ] `normalise(raw)`:
  - `clean_html(content)`.
  - Data: title, subtitle `"{cat} · {N} мин чтения"`, `date=created_at[:10]`, `toc=[{id,name}]`, html, card_image.
  - Assets: cover + body images.
- [ ] `sync`: list `/blog/posts` (list key from the probe4 `001` sample). Fetch `/blog/posts/{cat}/{slug}`; source_url is `{SITE_URL}/blog/{cat}/{slug}`.
- [ ] Verify on probe4 `015`. Commit.

### Task 6: `sections/packs.py` (courses + programs)
- [ ] `LISTS={"courses":("/courses/filtered","courses"),"programs":("/programs/filter","packs")}`.
- [ ] `training_card(t)` → `{id,title,image:url_of(t.image) or url_of(t.preview),meta:" · ".join(duration,level,type)}`.
- [ ] `normalise_pack(raw)`:
  - Input: `raw={"pack":…, "trainings":[…]}`.
  - Data: description (cleaned), banner_color, level, categories, `trainers=[{name,avatar}]`, `inventory=[{name,image}]`, `blocks=[{title,points}]`.
  - `video_spec(kinescope.hls_url, video)`, trainings_count, `trainings=[training_card]`.
- [ ] `normalise_training(raw)`: attention (cleaned), description, steps, inventory, trainer names, `video_spec(video.hls_url, video.video)`.
- [ ] `fetch_pack(api, section, slug)`: GET detail (key `course` or `pack`) + POST `…/{slug}/trainings {"page":1}` (paginate if `links.next`).
- [ ] `sync(run, section)`:
  - Keep only `is_enabled_for_user`.
  - `force=True` when the stored `trainings_count` differs.
  - Upsert the pack, then each training as `"{key}/{tid}"` (fetch GET `/trainings/{tid}`; up to LIMIT_ITEMS if set).
  - Non-enabled packs → `locked` placeholder items.
- [ ] Verify with `014_courses_sexual_health_2_trainings.json` plus the probe4 `007`/`010` list samples. Commit.

### Task 7: `fitstars/s3.py`
- [ ] `class S3(base_url, access, secret)`:
  - Parse the endpoint and bucket from the URL path.
  - boto3 client: `Config(request_checksum_calculation="when_required", response_checksum_validation="when_required", retries={"max_attempts":8,"mode":"standard"})`.
  - `TransferConfig(multipart_threshold=64MB, multipart_chunksize=64MB)`.
- [ ] Methods:
  - `url(key)` → `f"{base}/{key}"`.
  - `check()` → head_bucket.
  - `size(key)->int|None` (404 → None).
  - `put_bytes(key,data,ctype)` and `put_file(key,path,ctype)`, both with `ACL="public-read"`, `CacheControl="public, max-age=31536000, immutable"`.
  - `delete(key)`.
- [ ] Verify live: put `probe/x.txt` → public `httpx.get(url)` returns 200 → delete. Commit.

### Task 8: `fitstars/manifest.py`
- [ ] `Manifest`: `VERSION=1`; fields `items:dict[str,Item]` and `order:dict[str,list[str]]`.
- [ ] Methods:
  - `load(path)`: a missing file gives an empty manifest.
  - `save()`: write `.part`, then `os.replace`.
  - `maybe_save()`: throttled by `MANIFEST_SAVE_INTERVAL`.
  - `failures()`: `[{key,what,url,error}]` for failed items and failed/drm assets.
- [ ] Verify: round-trip into a temp dir. Commit.

### Task 9: `fitstars/auth.py` + `fitstars/api.py`
- [ ] auth `async capture_headers()->tuple[dict,bool]`:
  - Playwright Chromium, `headless=False`, `storage_state` if present.
  - goto `/profile`; if redirected to `/login`, fill the email/password selectors (from the old `recon.py`) and submit.
  - goto `/recipes/catalog`; capture the first `core.fitstars.ru` request carrying `authorization: Bearer …` and `api-token`.
  - Keep `authorization`, `api-token`, `x-device`, `user-agent`, `accept-language`; save `storage_state`.
  - Return `(headers, logged_in_now)`.
- [ ] api `class Api`:
  - `create()` classmethod.
  - `get(path)` and `post(path, json)`; `paginate(path, list_key, sort)` follows `links.next`.
  - `_pace()` sleeps a random `API_DELAY`.
  - 429/5xx/transport errors → backoff `min(10*2**n, 300)` up to `MAX_RETRIES`.
  - 401/403 → `_refresh()`, retry once; still 401/403/404 → `ApiDenied`.
  - Two consecutive logins with no successful call between → `SessionLost`.
- [ ] Verify live: `Api.create()`, then `paginate` with page size 1 per section (take the first page only); print the totals. This confirms the `LIST_SORT` bodies. Commit.

### Task 10: `fitstars/assets.py`
- [ ] `image_key(url)` = `img/<sha1(url)><ext or .jpg>`; `video_key(aid)` = `video/<sha1(aid)>.mp4`.
- [ ] `check_tools()`: when `yt-dlp` or `ffmpeg` is missing, print `brew install yt-dlp ffmpeg` and exit.
- [ ] Image content type: response header → magic bytes (jpeg/png/webp/gif/svg) → mimetypes.
- [ ] `_yt_dlp(url, out)`:
  - `yt-dlp -f YTDLP_FORMAT --merge-output-format mp4 --referer https://fitstars.ru/ -o out url`; 3 attempts.
  - Stderr mentions DRM/Widevine → `DrmError`.
  - YouTube "Sign in"/"Private"/"unavailable" → fatal, no retry.
- [ ] `MediaQueue(s3, manifest)`:
  - `start()` spawns `MEDIA_CONCURRENCY` workers; `enqueue(item)` queues assets whose status is not `done`.
  - Image: `s3.size(key)` → done; else httpx download → `put_bytes`.
  - Video: HEAD → done; else per source → `.tmp/<sha16>.mp4` → `put_file`; always unlink leftovers.
  - Sets status/size/error, calls `manifest.maybe_save()`; `drain()`, `close()`, `done`/`failed` counters.
- [ ] Verify live: one image and one short kinescope video from a recon recipe go to S3; the public URL returns 200. Commit.

### Task 11: `fitstars/run.py`
- [ ] `merge_assets(old, specs)`: keep the old state when the id matches; otherwise `{**spec, s3_key, status:"pending"}`.
- [ ] `class Run(api, manifest, media)`:
  - `list_entries(section, path, list_key, keep=None)`: paginate with `LIST_SORT[section]`; dedupe by slug; apply `SLUG_FILTER`/`LIMIT_ITEMS`.
  - `upsert(section,key,slug,source_url,fetch,normalise,force=False)`:
    - Skip when the item exists, its status is not `failed`, and neither `force` nor `REFETCH_EXISTING` is set (still enqueue pending assets).
    - Otherwise fetch → normalise → sha256 of the canonical JSON.
    - `ApiDenied` → `locked`. Other exceptions → `failed` with `short_error` (a previously ok item keeps its data and stays `ok` with an error note).
    - Enqueue media; `maybe_save`.
  - `set_order(section, keys)`.
- [ ] Verify: dry run with a fake api/media on recon samples. Commit.

### Task 12: Templates and CSS
- [ ] All templates receive `root`.
- [ ] `base.html`: header with a link back to the index; FitStars brand.
- [ ] `_macros.html`: `card(item, href)`, `video(url, original)` (placeholder when there is no URL), `people(list)`.
- [ ] `index.html`: 4 section tiles (cover + count).
- [ ] `section.html`: card grid + a small JS search filter; non-ok items greyed out as "недоступно".
- [ ] `article.html`, `recipe.html` (nutrition, ingredients, steps), `pack.html` (banner, video, blocks, trainers, inventory, training list), `training.html` (video, attention, steps, prev/next).
- [ ] `style.css`: `.page{max-width:1080px}`; add card/chips/nutrition/ingredients/steps/people/toc/attention/banner/hero styles.
- [ ] New dumbbell `favicon.svg`; regenerate the PNGs via a Playwright screenshot. Delete `lesson.html`.
- [ ] Jinja rule: never use dict keys named `items`, `keys`, `values` or `get` (use `entries`/`points`).
- [ ] Commit after Task 13 verifies the rendering.

### Task 13: `fitstars/render.py`
- [ ] `Media(item, s3_base)`:
  - `img(url)`: S3 URL when the asset is done, else the original URL.
  - `video(aid)`: S3 URL or None.
- [ ] `_Links(manifest)`: maps fitstars.ru URLs to the local paths of existing ok items.
- [ ] `render_site(manifest, s3_base)`:
  - Copy static assets.
  - `index.html`; `<section>/index.html`; `<section>/<slug>/index.html`.
  - Trainings at `<section>/<slug>/<tid>/index.html` with root `../../../`.
- [ ] Verify: build a manifest from recon samples (assets pending), render into a temp dir, and open it with `python -m http.server`. The pages show remote images and video placeholders. Commit templates + render.

### Task 14: `download.py` rewrite, cleanup
- [ ] Flow:
  - `check_tools` → `S3.check` → reset `.tmp` → `Manifest.load` → `Api.create` → `media.start`.
  - For each section in `SECTION_FILTER or SECTIONS`, run its sync.
  - `media.drain/close` → `manifest.save` → `render_site` → `offline/failures.json` → summary printout.
  - `SessionLost` → save and exit 1.
- [ ] `git rm -r gcd recon.py templates/lesson.html`.
- [ ] Verify: `python -c "import download"` imports cleanly. Commit.

### Task 15: Server rebrand
- [ ] `server/main.py`:
  - Title `Вход — FitStars`; h1 `🏋️ FitStars`; cookie `fitstars_token`; update the docstring.
- [ ] Verify with TestClient:
  - `/` without a cookie → login page.
  - Login with the env user → cookie set → `/` returns 200.
- [ ] Commit.

### Task 16: Docs
- [ ] `README.md`: rewrite (purpose, setup, run, config constants, S3, output).
- [ ] `DEPLOY.md`: cooking-course → fitstars-course, `COOKING_` → `FITSTARS_`, rsync only the HTML.
- [ ] `CLAUDE.md`: rewrite for fitstars. Glossary: Section, Post, Recipe, Pack, Training, Locked, Asset, Manifest. Keep the hard rules.
- [ ] Commit.

### Task 17: Staged live verification
- [ ] `SLUG_FILTER` = the bruschetta recipe → full run. Check that S3 has the image and video, the page renders and plays.
- [ ] Re-run → 0 new media and 0 fetches (skipped).
- [ ] Program `full-body-weight` with `LIMIT_ITEMS=2`.
- [ ] Blog and courses with `LIMIT_ITEMS=1`.
- [ ] Restore the defaults and commit. The user starts the full run: `.venv/bin/python download.py | tee run.log`.

### Task 18: Deploy (user-driven, per DEPLOY.md)

## Notes / risks
- yt-dlp `--referer` for kinescope is unverified; Task 10 checks it.
- `LIST_SORT` bodies are unverified live; Task 9 checks them.
- DRM streams are never bypassed: they are marked `drm`.
- Volume is large (multi-day run). Incremental runs and S3 HEAD skips make it resumable.
