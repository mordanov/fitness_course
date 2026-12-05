# Deploy to VPS (web-folders)

Production origin: `https://fitness.miveralta.ru`. Follow `web-folders/documentation/onboarding.md`
for `sites.yaml`, the three nginx templates, Compose integration, CI placeholders, and TLS.
Use one FastAPI service without a separate frontend, PostgreSQL, or Redis. Preserve `/api/`
paths as-is.
`FitStars Web CI/CD` runs checks on pull requests targeting `main` and on pushes to
`main`. Pull requests do not deploy. When a pull request merges, the resulting push to
`main` automatically deploys the web service after checks pass. The workflow builds a
versioned local image via SSH, recreates only `fitstars-course`, checks HTTPS `/health`, and persists
`FITSTARS_IMAGE_TAG` after success. On failure it attempts to restore the previous image.
The host must already be provisioned and running a versioned local FitStars image, with
`FITSTARS_IMAGE_REPOSITORY=fitstars-course` and one `FITSTARS_IMAGE_TAG` entry in
`/home/deploy/web-folders/.env`. The deploy user needs Docker Compose access and write
access to that directory. Keep the previous local image available for rollback.

In GitHub **Settings → Rules → Rulesets**, activate a branch ruleset targeting `main`.
Enable **Require a pull request before merging**, require the `test` status check, block
force pushes and branch deletion, and leave the bypass list empty, including for admins.
Set the `production` environment to allow deployments only from `main`.

Before merging a pull request that will deploy, set these GitHub environment secrets in `production`:

| Secret | Value |
| --- | --- |
| `VPS_HOST` | SSH hostname or IP address |
| `VPS_USER` | SSH user with access to the Compose project |
| `VPS_SSH_KEY` | Dedicated private deploy key; authorize its public key for that user |
| `VPS_KNOWN_HOSTS` | Verified SSH host-key entry for `VPS_HOST` |

Runtime web credentials stay in the VPS `.env`. The web deployment job does not publish the
generated catalogue (including changes in `templates/`) or APKs and does not replace
the release, state, or updates volumes. Publish catalogue changes separately as below.

## 1. Build & push Docker image

```bash
# From the repo root
docker build -t ghcr.io/mordanov/fitstars-course:latest .
docker push ghcr.io/mordanov/fitstars-course:latest
```

For a direct deployment without GHCR, build from committed server files on the trusted VPS
and select the resulting versioned local image in `web-folders/.env`:

```bash
revision=$(git rev-parse --short HEAD)
git archive HEAD Dockerfile .dockerignore server |
  ssh -o StrictHostKeyChecking=yes user@vps "docker build -t fitstars-course:$revision -"
```

Set `FITSTARS_IMAGE_REPOSITORY=fitstars-course` and `FITSTARS_IMAGE_TAG` to that revision.
If the deploy user cannot write under `/srv`, set `FITSTARS_DATA_ROOT` to a private absolute
directory the user owns, then use that directory for all three mounts and the upload below.

## 2. Publish and upload one release

Generate the release from the existing manifest, without contacting FitStars or Hetzner.
Upload the resolved release contents into a new directory on the VPS. Do not copy the raw
manifest, failures, credentials, or the running SQLite database. Point the service at the
new release and recreate it; keep the prior authenticated release for rollback.
Keep the state volume across deployments: `tv.sqlite3` retains device pairings and
`profiles.sqlite3` retains favorites and watch history. Older TV sessions keep
catalogue access and can re-pair when they first open a personal list.

```bash
.venv/bin/python -m fitstars.publish
rsync -avz offline/release/ user@vps:/srv/fitstars-course/releases/<release-id>/
```

## 3. Add to web-folders/docker-compose.yaml

```yaml
  fitstars-course:
    image: ${FITSTARS_IMAGE_REPOSITORY:-ghcr.io/mordanov/fitstars-course}:${FITSTARS_IMAGE_TAG:-latest}
    restart: unless-stopped
    environment:
      GC_EMAIL: ${FITSTARS_GC_EMAIL:?FITSTARS_GC_EMAIL is required}
      GC_PASSWORD: ${FITSTARS_GC_PASSWORD:?FITSTARS_GC_PASSWORD is required}
      FITSTARS_WEB_USERS_JSON: ${FITSTARS_WEB_USERS_JSON:-}
      JWT_SECRET: ${FITSTARS_JWT_SECRET:?FITSTARS_JWT_SECRET is required}
      FITSTARS_RELEASE_DIR: /app/release
      FITSTARS_STATE_DIR: /app/state
      FITSTARS_UPDATES_DIR: /app/updates
      S3_MEDIA_BASE_URL: ${FITSTARS_S3_MEDIA_BASE_URL:?FITSTARS_S3_MEDIA_BASE_URL is required}
      S3_ACCESS_KEY: ${FITSTARS_S3_READ_ACCESS_KEY:?FITSTARS_S3_READ_ACCESS_KEY is required}
      S3_SECRET_KEY: ${FITSTARS_S3_READ_SECRET_KEY:?FITSTARS_S3_READ_SECRET_KEY is required}
    volumes:
      - ${FITSTARS_DATA_ROOT:-/srv/fitstars-course}/releases/${FITSTARS_RELEASE_ID:?FITSTARS_RELEASE_ID is required}:/app/release:ro
      - ${FITSTARS_DATA_ROOT:-/srv/fitstars-course}/state:/app/state
      - ${FITSTARS_DATA_ROOT:-/srv/fitstars-course}/updates:/app/updates:ro
    expose:
      - "8000"
```

## 4. Add to web-folders/sites.yaml

```yaml
  - id: fitstars-course
    priority: 220
    cert_label: fitstars-course
    domain:
      primary_var: FITSTARS_PRIMARY_DOMAIN
      server_names_var: FITSTARS_SERVER_NAMES
    health_path: /health
    compose_services: [fitstars-course]
```

## 5. Create nginx templates in web-folders/nginx/templates/

**fitstars-course-http.conf.template:**
```nginx
server {
    listen 80;
    server_name ${FITSTARS_SERVER_NAMES};

    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }
    location / {
        return 301 https://$host$request_uri;
    }
}
```

**fitstars-course-http-redirect.conf.template** — same as http above.

**fitstars-course-https.conf.template:**
```nginx
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name ${FITSTARS_SERVER_NAMES};

    ssl_certificate /etc/letsencrypt/live/${FITSTARS_PRIMARY_DOMAIN}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/${FITSTARS_PRIMARY_DOMAIN}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;
    ssl_session_cache shared:SSL:10m;
    ssl_session_timeout 1d;

    client_max_body_size 0;

    location / {
        set $backend http://fitstars-course:8000;
        proxy_pass $backend;
        include /etc/nginx/snippets/proxy-common.conf;
        proxy_read_timeout 60s;
    }
}
```

## 6. Add env vars to web-folders/.env

```env
FITSTARS_PRIMARY_DOMAIN=fitness.miveralta.ru
FITSTARS_SERVER_NAMES=fitness.miveralta.ru
FITSTARS_GC_EMAIL=your@email.com
FITSTARS_GC_PASSWORD=your_password
FITSTARS_JWT_SECRET=$(openssl rand -hex 32)
```

For additional logins, set `FITSTARS_WEB_USERS_JSON` to a JSON object mapping usernames to
distinct passwords, for example `'{"reader":"example-only-password"}'`. Keep it in the ignored
`.env` and recreate only `fitstars-course` after changing it. The original account remains the
only one allowed to list and disconnect paired TVs; all accounts can read the catalogue and
approve a new pairing.

Also add to .env.example (without values).

## 7. Issue certificate & start

```bash
# In web-folders/ on VPS, after provisioning the hostname certificate:
docker compose up -d fitstars-course
```

For a single-site rollout, issue the hostname certificate with Certbot's existing HTTP-01
webroot. `web-folders/issue-certificates.sh` iterates all configured sites, not just FitStars.

Verify the HTTPS health endpoint, authenticated web catalogue, TV pairing, signed playback and a
Range request (`206`) against a private test MP4. Do not switch the production bucket's permissions
until the authenticated path works and the agreed Android TV acceptance gate is satisfied. Validate
that unsigned requests are denied after cutover, and do not republish media to roll back the app.

On Hetzner, prefer the bucket-level public access block when it is supported. First confirm
that the only bucket policy grant is `s3:GetObject` to the dedicated signer for `img/*` and
`video/*`, and that a private test asset is inaccessible unsigned but playable with a signature.
Set `IgnorePublicAcls` to `true` to suppress public ACL grants without rewriting any stored objects.
On the current Hetzner bucket, `BlockPublicAcls` also rejects ordinary private uploads, so leave
it disabled and verify the downloader's default-private upload path. Public ACL entries are
ineffective even if present on an object. Do not enable `RestrictPublicBuckets` or
`BlockPublicPolicy` without checking the provider's classification of the explicit
cross-project signer grant. Read back the controls and test previously public
and newly private images and videos: unsigned requests must yield `403`, signed range requests
must yield `206` with `Cache-Control: private, no-store`.

The legacy ACL metadata can remain on individual objects while the bucket block is active.
Do not remove the block during application rollback. For an explicit ACL rewrite, pause the
downloader and run `.venv/bin/python -m fitstars.privacy_migration --bucket <bucket-name>` first.
The command stops on a public bucket policy status, an unsupported policy status, or object
versioning; do not bypass that guard. Hetzner can label even the exact cross-project signer
policy public, so the legacy rewrite is not part of this bucket-block procedure.

## 8. Publish Android TV updates

Pushes to `main` run the TV release job after web deployment and Android unit tests.
The job compares Android release inputs (main/release sources and Gradle build files)
with the last published build. Web, debug, and test-only edits do not change the version.
The first automated run publishes the current Android build because existing manual
releases do not have a source fingerprint. If the job fails, rerun it or push again:
it compares against the published APK, not against the previous commit.

Before merging the automation, configure these GitHub Actions secrets in the
`production` environment: `FITSTARS_TV_KEYSTORE_BASE64` (base64 of the
production signing keystore), `FITSTARS_TV_STORE_PASSWORD`, `FITSTARS_TV_KEY_ALIAS`,
and `FITSTARS_TV_KEY_PASSWORD`. Do not print or commit these values. The job uses the
existing verified SSH connection and discovers the updates directory from the running
FitStars container. The deploy user needs Python 3.11+ and write access to that directory,
which must already contain the current `latest.json` and its APK.

To upload the keystore from a trusted workstation without printing it, run
`base64 < "$FITSTARS_TV_KEYSTORE" | gh secret set FITSTARS_TV_KEYSTORE_BASE64 --env production`.
Use GitHub's environment settings or `gh secret set NAME --env production` with
interactive input for the other three secrets.

The publisher chooses the next unused version code, verifies the APK's package,
version and signing certificate against the currently published app, then uploads
the APK before atomically replacing `latest.json`. A TV checks the feed and offers
the update for manual confirmation. The job does not republish the web catalogue.

Version 3 is the one exception: its original key was lost, so the first automated
release must match the replacement certificate pinned in `.github/scripts/release-tv.sh`.
Users on version 3 must uninstall it, install the new APK from `/updates/tv/download`,
and pair the TV again. Favorites and watch history remain in the web account.
Subsequent releases must match the already-published certificate.

### Manual publication

The production APK package is `ru.miveralta.fitnesstv`. Keep the signing key backed up outside Git
and reuse it on every release. Inject `FITSTARS_TV_KEYSTORE` (absolute path),
`FITSTARS_TV_STORE_PASSWORD`, `FITSTARS_TV_KEY_ALIAS`, and `FITSTARS_TV_KEY_PASSWORD` into the
build environment without printing them. Set `FITSTARS_TV_VERSION_CODE` to a strictly increasing
integer. From `android-tv/` run `./gradlew :app:assembleRelease`, and verify the resulting APK with
the SDK's `apksigner verify --print-certs`.

Publish the verified APK as `fitstars-tv-<version_code>.apk` in the mounted updates directory,
without overwriting an existing version. Atomically replace `latest.json` in that directory only
after the APK has been uploaded. The feed contains `version_code`, `apk_path` (for example
`/updates/tv/fitstars-tv-2.apk`), and the lowercase SHA-256 digest in `sha256`. The feed and
APKs are public over HTTPS, but do not expose catalogue or media. The login page points to
`/updates/tv/download`, which redirects to the current APK without requiring an account.
Its QR code uses the production HTTPS origin. Test install and update on the supported TV
runtimes before making the feed live.

## 9. Repeat the local TV smoke test

Start a TV emulator or connect a test TV with ADB enabled. Select the serial from `adb devices`.
The debug APK and temporary loopback pairing fixture do not touch the production APK, VPS,
or Hetzner. Run with `--api 28` for Android TV 9 or `--api 31` for Android TV 12.

```bash
(cd android-tv && ./gradlew -PfitstarsDebugOrigin=http://127.0.0.1:8765 :app:assembleDebug)
.venv/bin/python -m scripts.smoke_tv \
  --serial <tv-serial> --api 28 \
  --apk android-tv/app/build/outputs/apk/debug/app-debug.apk
```

The script checks phone-side approval, the authorized video request, and remote Back focus.
Append `--expire-media-links` to force the initial URL and its automatic replacement to
return 403. The fixture accepts the next URL only after pressing **Retry** on the TV.
To exercise the updater, save the base APK, build and save a second debug APK with
`FITSTARS_TV_VERSION_CODE=2` and the same debug origin and signing key, then append
`--update-apk /path/to/second.apk --update-version 2` to the command. The script ends at the
installer or the Android install-source settings. Add `--wait-for-update` to keep the fixture
running while you confirm the installation, close the result with **Done** or **Back**, and
verify that the updated app stays paired.
If prompted, allow installs for the debug app, return to it and choose **Install update** again.
Run this only on a test device; for a repeat after installation,
use a newer pair of versions or remove the debug app from the test device first.

On the TV itself, also confirm picture/audio, pause, seek, and the system installer update with
two builds signed with the same release key.
