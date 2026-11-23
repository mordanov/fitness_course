# Deploy to VPS (web-folders)

## 1. Build & push Docker image

```bash
# From the repo root
docker build -t ghcr.io/mordanov/fitstars-course:latest .
docker push ghcr.io/mordanov/fitstars-course:latest
```

## 2. Upload offline/ to VPS

Only HTML/CSS lives locally; all media is already on S3.

```bash
rsync -avz --delete offline/ user@vps:/srv/fitstars-course/offline/
```

## 3. Add to web-folders/docker-compose.yaml

```yaml
  fitstars-course:
    image: ghcr.io/mordanov/fitstars-course:latest
    restart: unless-stopped
    environment:
      GC_EMAIL: ${FITSTARS_GC_EMAIL:?FITSTARS_GC_EMAIL is required}
      GC_PASSWORD: ${FITSTARS_GC_PASSWORD:?FITSTARS_GC_PASSWORD is required}
      JWT_SECRET: ${FITSTARS_JWT_SECRET:?FITSTARS_JWT_SECRET is required}
    volumes:
      - /srv/fitstars-course/offline:/app/offline:ro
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
FITSTARS_PRIMARY_DOMAIN=fitstars.yourdomain.com
FITSTARS_SERVER_NAMES=fitstars.yourdomain.com
FITSTARS_GC_EMAIL=your@email.com
FITSTARS_GC_PASSWORD=your_password
FITSTARS_JWT_SECRET=$(openssl rand -hex 32)
```

Also add to .env.example (without values).

## 7. Issue certificate & start

```bash
# In web-folders/ on VPS:
./issue-certificates.sh fitstars-course   # if that script exists
# or via certbot manually for the domain

docker compose up -d fitstars-course
```
