"""Arbitrage opportunity store: upsert/close by dedupe_key, API shape, scan-time marker, feature flag."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from sqlalchemy.orm import Session

from app.models.predictions_models import ArbOpportunity

logger = logging.getLogger(__name__)

SCANNED_AT_KEY = "arbitrage:scanned_at"
_OFF = {"", "0", "false", "no", "off"}
_ALL = {"1", "true", "yes", "all"}


def arbitrage_flag() -> str:
    """'off' | 'admin' | 'all' from ARBITRAGE_ENABLED."""
    v = os.environ.get("ARBITRAGE_ENABLED", "").strip().lower()
    if v in _OFF:
        return "off"
    if v == "admin":
        return "admin"
    if v in _ALL:
        return "all"
    logger.warning("ARBITRAGE_ENABLED=%r not recognised; treating as off", v)
    return "off"


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Naive datetimes (sqlite) are UTC."""
    if dt is None:
        return None
    return (
        dt.replace(tzinfo=timezone.utc)
        if dt.tzinfo is None
        else dt.astimezone(timezone.utc)
    )


def _iso(dt: Optional[datetime]) -> Optional[str]:
    d = _utc(dt)
    return d.isoformat().replace("+00:00", "Z") if d else None


def upsert_opportunities(
    db: Session, opps: Iterable[dict], now: datetime
) -> list[ArbOpportunity]:
    """Insert/refresh `opps` by dedupe_key, close open rows no longer found; return NEW rows only."""
    opps = list(opps)
    keys = {o["dedupe_key"] for o in opps}
    existing = {
        r.dedupe_key: r
        for r in db.query(ArbOpportunity)
        .filter(ArbOpportunity.dedupe_key.in_(keys))
        .all()
    }
    new_rows: list[ArbOpportunity] = []
    for o in opps:
        row = existing.get(o["dedupe_key"])
        if row is not None:
            row.last_seen_at = now
            row.edge_pct = o["edge_pct"]
            row.legs = o["legs"]
            row.commence_time = o["commence_time"]
            row.closed_at = None
            continue
        row = ArbOpportunity(
            dedupe_key=o["dedupe_key"],
            sport_key=o["sport_key"],
            event_id=o["event_id"],
            home_team=o.get("home_team"),
            away_team=o.get("away_team"),
            commence_time=o["commence_time"],
            market=o["market"],
            line=o.get("line"),
            edge_pct=o["edge_pct"],
            legs=o["legs"],
            first_seen_at=now,
            last_seen_at=now,
        )
        db.add(row)
        new_rows.append(row)
    stale = db.query(ArbOpportunity).filter(ArbOpportunity.closed_at.is_(None))
    if keys:
        stale = stale.filter(ArbOpportunity.dedupe_key.notin_(keys))
    for r in stale.all():
        r.closed_at = now
    db.commit()
    return new_rows


def to_api(row: ArbOpportunity) -> dict[str, Any]:
    return {
        "id": row.id,
        "sport_key": row.sport_key,
        "event_id": row.event_id,
        "home_team": row.home_team,
        "away_team": row.away_team,
        "commence_time": _iso(row.commence_time),
        "market": row.market,
        "line": None if row.line is None else float(row.line),
        "edge_pct": float(row.edge_pct),
        "legs": row.legs,
        "first_seen_at": _iso(row.first_seen_at),
        "last_seen_at": _iso(row.last_seen_at),
        "closed_at": _iso(row.closed_at),
    }


def set_scanned_at(now: datetime) -> None:
    try:
        from app.services.odds_api_budget import _sync_redis

        client = _sync_redis()
        if client:
            client.set(SCANNED_AT_KEY, _iso(now))
    except Exception as exc:  # best effort
        logger.debug("arbitrage scanned_at write failed: %s", exc)


def get_scanned_at() -> Optional[str]:
    try:
        from app.services.odds_api_budget import _sync_redis

        client = _sync_redis()
        return (client.get(SCANNED_AT_KEY) or None) if client else None
    except Exception as exc:
        logger.debug("arbitrage scanned_at read failed: %s", exc)
        return None
