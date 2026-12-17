"""Daily retention for odds_line_snapshots (services/odds_snapshots.prune)."""

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.celery_app import celery_app

log = logging.getLogger(__name__)


@celery_app.task(name="odds_snapshots.prune")
def prune_snapshots() -> dict:
    """No-op unless ODDS_SNAPSHOT_PRUNE_ENABLED is set; never raises."""
    from app.services import odds_snapshots as snaps

    if not snaps.retention_enabled():
        return {"status": "disabled"}
    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        today = datetime.now(ZoneInfo("America/New_York")).date()
        keep = snaps.keep_days()
        res = snaps.prune(
            db,
            today,
            keep,
            apply=True,
            oldest=today - timedelta(days=keep + snaps.CATCH_UP_DAYS),
        )
        log.info("odds_snapshots prune: %s", res)
        return {"status": "ok", **res}
    except Exception as e:  # noqa: BLE001 - retention never breaks the worker
        db.rollback()
        log.exception("odds_snapshots prune failed")
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}
    finally:
        db.close()
