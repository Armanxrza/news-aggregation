"""Central configuration for SajhaNews (local-first)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

APP_NAME = "SajhaNews"
APP_VERSION = "3.0.0"

# Database
_raw_db = os.getenv("DATABASE_URL", "").strip()
if _raw_db.startswith("postgres://"):
    _raw_db = _raw_db.replace("postgres://", "postgresql://", 1)

if not _raw_db or _raw_db == "sqlite:///news_aggregator.db":
    DATABASE_URL = f"sqlite:///{(BASE_DIR / 'news_aggregator.db').as_posix()}"
elif _raw_db.startswith("sqlite:///") and not Path(_raw_db[10:]).is_absolute():
    DATABASE_URL = f"sqlite:///{(BASE_DIR / _raw_db[10:]).as_posix()}"
else:
    DATABASE_URL = _raw_db

# Security
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "dev-admin-key-change-me")
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if o.strip()
]

# Sign-in. AUTH_SECRET signs session tokens; without it a key derived from the
# admin key is used so sessions still cannot be forged without a server secret.
AUTH_SECRET = os.getenv("AUTH_SECRET", "").strip() or hashlib.sha256(
    f"sajhanews-auth:{ADMIN_API_KEY}".encode("utf-8")
).hexdigest()
AUTH_TOKEN_TTL_HOURS = int(os.getenv("AUTH_TOKEN_TTL_HOURS", "168"))
ADMIN_EMAILS = {
    e.strip().casefold() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()
}
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
ALLOW_REGISTRATION = os.getenv("ALLOW_REGISTRATION", "true").lower() == "true"

# The home feed only scans articles from this many recent days.
FEED_MAX_AGE_DAYS = max(1, int(os.getenv("FEED_MAX_AGE_DAYS", "14")))

# Ingestion
ENABLE_CRAWL_SCHEDULER = os.getenv("ENABLE_CRAWL_SCHEDULER", "false").lower() == "true"
CRAWL_INTERVAL_SECONDS = int(os.getenv("CRAWL_INTERVAL_SECONDS", "900"))
CRAWL_ENTRIES_PER_FEED = int(os.getenv("CRAWL_ENTRIES_PER_FEED", "30"))
CRAWL_FETCH_WORKERS = max(1, int(os.getenv("CRAWL_FETCH_WORKERS", "6")))
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "12"))
USER_AGENT = os.getenv(
    "USER_AGENT",
    "Mozilla/5.0 (compatible; SajhaNewsBot/3.0; Nepal news aggregation; +https://sajhanews-frontend.onrender.com)",
)
# Several Nepali outlets answer unknown bots with 403; the crawler retries once with this.
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# AI / models — never claim Nepal fine-tuning unless FINETUNED_MODEL_PATH is set
FRAMING_ENABLED = os.getenv("FRAMING_ENABLED", "true").lower() == "true"
EMBEDDING_ENABLED = os.getenv("EMBEDDING_ENABLED", "true").lower() == "true"
EVENT_RERANKER_ENABLED = os.getenv("EVENT_RERANKER_ENABLED", "true").lower() == "true"
NEPALI_NER_ENABLED = os.getenv("NEPALI_NER_ENABLED", "true").lower() == "true"
HF_NEPALI_NER_MODEL = os.getenv("HF_NEPALI_NER_MODEL", "SynapseHQ/Finetuned-NER-NepBertA")
HF_FRAMING_MODEL = os.getenv("HF_FRAMING_MODEL", "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli")
HF_EMBEDDING_MODEL = os.getenv(
    "HF_EMBEDDING_MODEL",
    "intfloat/multilingual-e5-small",
)
FINETUNED_MODEL_PATH = os.getenv("FINETUNED_MODEL_PATH", "").strip()
FRAMING_MIN_CHARS = int(os.getenv("FRAMING_MIN_CHARS", "40"))
# Embedding similarity retrieves and ranks candidates; event evidence makes the
# final merge decision. These values are deliberately conservative.
CLUSTER_SIMILARITY_THRESHOLD = float(os.getenv("CLUSTER_SIMILARITY_THRESHOLD", "0.78"))
CLUSTER_TIME_WINDOW_HOURS = int(os.getenv("CLUSTER_TIME_WINDOW_HOURS", "96"))
CLUSTER_UPDATE_WINDOW_HOURS = int(os.getenv("CLUSTER_UPDATE_WINDOW_HOURS", "168"))
CLUSTER_CANDIDATE_LIMIT = int(os.getenv("CLUSTER_CANDIDATE_LIMIT", "300"))

DATA_DIR = BASE_DIR / "data"
ML_DIR = BASE_DIR / "ml"
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
