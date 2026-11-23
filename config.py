"""Tunables for the fitstars.ru grabber. No CLI options: edit constants here."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

SITE_URL = "https://fitstars.ru"
API_URL = "https://core.fitstars.ru/api/v4"
LOGIN_URL = f"{SITE_URL}/login"
AUTH_STATE = Path(".auth/fitstars.json")
OUTPUT_DIR = Path("offline")
TMP_DIR = Path(".tmp")

GC_EMAIL = os.getenv("GC_EMAIL", "")
GC_PASSWORD = os.getenv("GC_PASSWORD", "")
S3_MEDIA_BASE_URL = os.getenv("S3_MEDIA_BASE_URL", "").rstrip("/")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY", "")
S3_SECRET_KEY = os.getenv("S3_SECRET_KEY", "")

SECTIONS = ("recipes", "blog", "courses", "programs")
SECTION_FILTER: tuple[str, ...] = ()   # e.g. ("recipes",) to sync only some sections
LIMIT_ITEMS = 0                        # 0 = no limit; per section (and trainings per pack)
SLUG_FILTER = ""                       # sync only the item with this slug
REFETCH_EXISTING = False               # re-fetch items that are already ok/locked

LIST_SORT = {
    "blog": {"by": "created_at", "direction": "desc"},
    "recipes": {"by": "id", "direction": "desc"},
    "courses": {"by": "created_at", "direction": "desc"},
    "programs": {"by": "created_at", "direction": "desc"},
}

API_DELAY = (1.0, 3.0)        # random pause between API calls (seconds)
MAX_RETRIES = 4               # retries on 429/5xx/transport errors
MEDIA_CONCURRENCY = 2         # concurrent media transfers
MANIFEST_SAVE_INTERVAL = 60   # seconds between throttled manifest saves
YTDLP_FORMAT = "bestvideo[height<=720]+bestaudio/best[height<=720]/best"
