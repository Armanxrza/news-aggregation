"""Background jobs (crawl, re-cluster) and the Auto Crawl schedule.

Only one heavy job runs at a time. The Auto Crawl switch and interval live in
the database so an admin can change them from the UI, they survive restarts,
and an external pinger (see .github/workflows/auto-crawl.yml) honours them.
"""

from __future__ import annotations

import datetime
import logging
from threading import Lock
from typing import Any, Callable, Optional

import config
import crawler
import database
from database import CrawlRun, get_setting, set_setting
from services.clustering import recluster_all

logger = logging.getLogger("sajhanews.jobs")

KEY_ENABLED = "auto_crawl_enabled"
KEY_INTERVAL = "auto_crawl_interval_minutes"
KEY_LAST_RUN = "auto_crawl_last_run_at"
MIN_INTERVAL_MINUTES = 5
MAX_INTERVAL_MINUTES = 24 * 60

_job_lock = Lock()
_current: dict[str, Optional[str]] = {"name": None, "started_at": None}


def job_status() -> dict[str, Any]:
    return {
        "running": _job_lock.locked(),
        "job": _current["name"],
        "started_at": _current["started_at"],
    }


def _run_exclusive(name: str, fn: Callable[[], Any]) -> bool:
    """Run `fn` unless another job holds the lock. Returns whether it ran."""
    if not _job_lock.acquire(blocking=False):
        logger.info("%s skipped: %s is already running", name, _current["name"])
        return False
    _current["name"] = name
    _current["started_at"] = datetime.datetime.utcnow().isoformat()
    try:
        fn()
    except Exception:  # noqa: BLE001
        logger.exception("%s job failed", name)
        _mark_stale_crawl_runs()
    finally:
        _current["name"] = None
        _current["started_at"] = None
        _job_lock.release()
    return True


def _mark_stale_crawl_runs() -> None:
    db = database.SessionLocal()
    try:
        db.query(CrawlRun).filter(CrawlRun.status == "running").update(
            {CrawlRun.status: "failed", CrawlRun.finished_at: datetime.datetime.utcnow()}
        )
        db.commit()
    finally:
        db.close()


def is_busy() -> bool:
    return _job_lock.locked()


def run_crawl_job() -> bool:
    return _run_exclusive("crawl", crawler.crawl_rss)


def run_recluster_job() -> bool:
    def work() -> None:
        db = database.SessionLocal()
        try:
            recluster_all(db)
        finally:
            db.close()

    return _run_exclusive("recluster", work)


# ── Auto Crawl ───────────────────────────────────────────────────────────────

def _parse_time(value: Optional[str]) -> Optional[datetime.datetime]:
    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(value)
    except ValueError:
        return None


def clamp_interval(minutes: int) -> int:
    return max(MIN_INTERVAL_MINUTES, min(MAX_INTERVAL_MINUTES, int(minutes)))


def read_auto_crawl(db: Any) -> dict[str, Any]:
    raw_enabled = get_setting(db, KEY_ENABLED)
    enabled = config.ENABLE_CRAWL_SCHEDULER if raw_enabled is None else raw_enabled == "true"
    raw_interval = get_setting(db, KEY_INTERVAL)
    try:
        interval = clamp_interval(int(raw_interval)) if raw_interval else clamp_interval(config.CRAWL_INTERVAL_SECONDS // 60)
    except ValueError:
        interval = clamp_interval(config.CRAWL_INTERVAL_SECONDS // 60)
    last_run = _parse_time(get_setting(db, KEY_LAST_RUN))
    next_run = None
    if enabled:
        next_run = (last_run + datetime.timedelta(minutes=interval)) if last_run else datetime.datetime.utcnow()
    return {
        "enabled": enabled,
        "interval_minutes": interval,
        "last_run_at": last_run.isoformat() + "Z" if last_run else None,
        "next_run_at": next_run.isoformat() + "Z" if next_run else None,
    }


def write_auto_crawl(db: Any, *, enabled: Optional[bool], interval_minutes: Optional[int]) -> dict[str, Any]:
    if enabled is not None:
        set_setting(db, KEY_ENABLED, "true" if enabled else "false")
    if interval_minutes is not None:
        set_setting(db, KEY_INTERVAL, str(clamp_interval(interval_minutes)))
    return read_auto_crawl(db)


def check_auto_crawl_due(db: Any) -> tuple[bool, str, dict[str, Any]]:
    """Return (due, reason, state). With no previous run, the first crawl is due at once."""
    state = read_auto_crawl(db)
    if not state["enabled"]:
        return False, "auto_crawl_disabled", state
    next_run = _parse_time((state["next_run_at"] or "").rstrip("Z"))
    if next_run and next_run > datetime.datetime.utcnow():
        return False, "not_due", state
    if is_busy():
        return False, "job_running", state
    return True, "due", state


def run_auto_crawl_if_due() -> bool:
    """Crawl when Auto Crawl is on and the interval has elapsed. Returns whether it crawled."""
    db = database.SessionLocal()
    try:
        due, _reason, _state = check_auto_crawl_due(db)
        if not due:
            return False
        # Stamp before running so a second pinger does not start a duplicate.
        set_setting(db, KEY_LAST_RUN, datetime.datetime.utcnow().isoformat())
    finally:
        db.close()
    return run_crawl_job()
