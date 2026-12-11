"""Arbitrage opportunities read API (stored rows only; the poller writes them)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.v1.predictions import require_paid_tier
from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.predictions_models import ArbOpportunity
from app.services.arbitrage import store

router = APIRouter(prefix="/api/v1/arbitrage", tags=["predictions"])

RECENT_WINDOW = timedelta(hours=24)


def arbitrage_access(current_user: dict = Depends(get_current_user)) -> dict:
    """Flag + tier gate, same shape as streak_access."""
    flag = store.arbitrage_flag()
    is_admin = bool(current_user.get("is_admin"))
    if flag == "off" or (flag == "admin" and not is_admin):
        raise HTTPException(status_code=404, detail="arbitrage_disabled")
    if is_admin:
        return current_user
    return require_paid_tier(current_user)


@router.get("")
def list_arbitrage(
    sport: Optional[str] = None,
    min_edge: float = Query(0.0),
    books: Optional[str] = None,
    status: Literal["open", "recent"] = "open",
    _user: dict = Depends(arbitrage_access),
    db: Session = Depends(get_db),
) -> dict:
    now = datetime.now(timezone.utc)
    q = db.query(ArbOpportunity).filter(ArbOpportunity.edge_pct >= min_edge)
    if sport:
        q = q.filter(ArbOpportunity.sport_key == sport)
    open_ = (ArbOpportunity.closed_at.is_(None)) & (ArbOpportunity.commence_time > now)
    if status == "recent":
        open_ = or_(open_, ArbOpportunity.closed_at >= now - RECENT_WINDOW)
    rows = q.filter(open_).order_by(ArbOpportunity.edge_pct.desc()).all()
    if books:
        allowed = {b.strip().lower() for b in books.split(",") if b.strip()}
        rows = [
            r for r in rows if all(leg["book"].lower() in allowed for leg in r.legs)
        ]
    return {
        "scanned_at": store.get_scanned_at(),
        "opportunities": [store.to_api(r) for r in rows],
    }
