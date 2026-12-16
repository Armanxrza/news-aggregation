"""Dedicated process for scheduled RSS crawling."""

from __future__ import annotations

import logging
import os
import time

import config
import database
import jobs
from sqlalchemy import text

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("sajhanews.worker")


def main() -> None:
    if database.engine.dialect.name != "postgresql":
        raise RuntimeError("The crawler worker requires a shared PostgreSQL DATABASE_URL.")

    poll_seconds = max(5, int(os.getenv("WORKER_POLL_SECONDS", "30")))
    with database.engine.connect() as connection:
        connection.execute(text("SELECT 1"))

    logger.info("Crawler worker started; polling every %s seconds", poll_seconds)
    while True:
        try:
            if jobs.run_auto_crawl_if_due():
                logger.info("Scheduled crawl finished")
        except Exception:
            logger.exception("Crawler worker tick failed; will retry")
        time.sleep(poll_seconds)


if __name__ == "__main__":
    main()
