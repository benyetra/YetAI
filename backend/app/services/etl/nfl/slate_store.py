"""The open NFL week's games, saved by the run and read by the API. Pure DB, no network.

A game is {home, away, gameday "YYYY-MM-DD", kickoff ISO UTC or null, home_rest, away_rest,
neutral}. The run saves the slate whenever the schedule loads; when it cannot, the run reuses the
last saved slate that still has a game to kick off, so a schedule outage never guesses a week.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from app.models.predictions_models import NFLSlate


def _utc(d: datetime) -> datetime:
    return (
        d.replace(tzinfo=timezone.utc)
        if d.tzinfo is None
        else d.astimezone(timezone.utc)
    )


def save_slate(db, season: int, week: int, games: list[dict]) -> None:
    """Upsert the (season, week) slate. Leaves availability / last_run_at alone."""
    row = db.query(NFLSlate).filter_by(season=season, week=week).one_or_none()
    if row is None:
        row = NFLSlate(season=season, week=week)
        db.add(row)
    row.games, row.loaded_at = list(games), datetime.now(timezone.utc)
    db.commit()


def record_run(
    db, season: int, week: int, availability: Optional[str], run_at: datetime
) -> None:
    """Stamp the slate row with this run's availability and time (no-op without a row)."""
    row = db.query(NFLSlate).filter_by(season=season, week=week).one_or_none()
    if row is not None:
        row.availability, row.last_run_at = availability, _utc(run_at)
        db.commit()


def _as_dict(r: NFLSlate) -> dict:
    return {
        "season": r.season, "week": r.week, "games": r.games, "loaded_at": r.loaded_at,
        "availability": r.availability, "last_run_at": r.last_run_at,
    }  # fmt: skip


def load_slate(
    db, season: Optional[int] = None, week: Optional[int] = None
) -> Optional[dict]:
    """One saved slate. No args = the newest by (season, week); season only = that season's newest."""
    q = db.query(NFLSlate)
    if season is not None:
        q = q.filter(NFLSlate.season == season)
    if week is not None:
        q = q.filter(NFLSlate.week == week)
    r = q.order_by(NFLSlate.season.desc(), NFLSlate.week.desc()).first()
    return _as_dict(r) if r else None


def kicked_off(game: dict, now: datetime) -> bool:
    """True once the game's kickoff has passed; with no kickoff time, once its gameday is over."""
    now = _utc(now)
    if game.get("kickoff"):
        return _utc(datetime.fromisoformat(game["kickoff"])) <= now
    return date.fromisoformat(game["gameday"]) + timedelta(days=1) <= now.date()


def open_week(slate: Optional[dict], now: datetime) -> bool:
    """True when the slate still has a game to kick off."""
    return bool(slate) and any(not kicked_off(g, now) for g in slate["games"])


def latest_open(db, now: datetime) -> Optional[dict]:
    """The newest saved slate that still has a game to kick off as of ``now``."""
    for r in db.query(NFLSlate).order_by(NFLSlate.season.desc(), NFLSlate.week.desc()):
        s = _as_dict(r)
        if open_week(s, now):
            return s
    return None
