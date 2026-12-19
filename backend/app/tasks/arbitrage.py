"""Poll The Odds API for pre-game h2h/spreads/totals and scan stored snapshots for arbitrage."""

import logging
import os
from datetime import datetime, timedelta, timezone

from app.celery_app import celery_app
from app.core.config import settings
from app.core.database import SessionLocal
from app.models.predictions_models import OddsLineSnapshot
from app.services import odds_api_budget
from app.services.arbitrage import notify, store
from app.services.arbitrage.detector import find_arbs, quotes_from_snapshots
from app.services.odds_api_service import sport_in_season
from app.services.odds_api_sync import ODDS_API_BASE, sync_odds_get

log = logging.getLogger(__name__)

CONTRACT_SPORTS = (
    "basketball_nba",
    "americanfootball_nfl",
    "icehockey_nhl",
    "baseball_mlb",
    "basketball_wnba",
    "americanfootball_ncaaf",
    "basketball_ncaab",
)
# Up to ten books bill as one region. Bettable books only: pinnacle (reference) would waste a slot.
# betrivers and novig are not polled and never form a leg (detector.ARB_EXCLUDED_BOOKS).
DEFAULT_ARB_BOOKS = (
    "fanduel,draftkings,betmgm,williamhill_us,espnbet,hardrockbet,kalshi,polymarket_us"
)
DEFAULT_POLL_SPORTS = "basketball_nba,americanfootball_nfl"
POLL_COST = 3  # h2h,spreads,totals x 1 region
_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _allowed(cap: int, now: datetime) -> float:
    """Credits the poller may have spent so far today: the cap, paced evenly over the UTC day.

    Without pacing a small cap is gone minutes after the budget day starts and nothing polls
    until tomorrow; with it, any cap turns into evenly spaced polls.
    """
    # ponytail: even pacing, dead hours included; weight by slate times if overnight polls matter
    elapsed = (
        now - now.replace(hour=0, minute=0, second=0, microsecond=0)
    ).total_seconds()
    return cap * elapsed / 86400


def _poll(now: datetime, result: dict) -> None:
    key = os.getenv("ODDS_API_KEY") or settings.ODDS_API_KEY
    window = {
        "commenceTimeFrom": now.strftime(_FMT),
        "commenceTimeTo": (now + timedelta(hours=48)).strftime(_FMT),
    }
    cap = int(os.getenv("ARB_DAILY_CREDIT_BUDGET", "150"))
    # ARB_SPORTS limits what is polled (each sport costs 3 credits a poll); the scan stays on all.
    polled = [
        x.strip() for x in os.getenv("ARB_SPORTS", DEFAULT_POLL_SPORTS).split(",")
    ]
    for sport in CONTRACT_SPORTS:
        if sport not in polled or not sport_in_season(sport):
            continue
        resp = sync_odds_get(
            f"{ODDS_API_BASE}/sports/{sport}/events",
            params={"apiKey": key, **window},
            caller="arbitrage.events",
            estimated_cost=0,
            snapshot=False,
            raise_for_status=False,
        )
        try:
            has_events = resp is not None and resp.status_code < 400 and resp.json()
        except ValueError:
            has_events = False
        if not has_events:
            result["skipped_no_events"] += 1
            continue
        # Fail closed: without Redis we cannot count credits, so never spend.
        if odds_api_budget._usage() is None:
            result["skipped_budget"] += 1
            continue
        used = odds_api_budget.get_usage_by_group_sync(now.date().isoformat())
        if used.get("arbitrage", 0) + POLL_COST > _allowed(cap, now):
            result["skipped_budget"] += 1
            continue
        sync_odds_get(
            f"{ODDS_API_BASE}/sports/{sport}/odds",
            params={
                "apiKey": key,
                "bookmakers": os.getenv("ARB_BOOKS", DEFAULT_ARB_BOOKS),
                "markets": "h2h,spreads,totals",
                "oddsFormat": "american",
                **window,
            },
            caller="arbitrage.poll",
            estimated_cost=POLL_COST,
            raise_for_status=False,
        )
        result["polled"] += 1


def _scan(db, now: datetime, result: dict) -> None:
    naive = now.replace(tzinfo=None)
    max_age = float(os.getenv("ARB_MAX_QUOTE_AGE_SECONDS", "600"))
    rows = (
        db.query(OddsLineSnapshot)
        .filter(
            OddsLineSnapshot.sport.in_(CONTRACT_SPORTS),
            OddsLineSnapshot.market.in_(("h2h", "spreads", "totals")),
            OddsLineSnapshot.player_key == "",
            OddsLineSnapshot.commence_time > naive,
            OddsLineSnapshot.commence_time <= naive + timedelta(hours=48),
            OddsLineSnapshot.last_seen_at >= naive - timedelta(seconds=max_age),
        )
        .all()
    )
    quotes = quotes_from_snapshots(rows)
    opps = find_arbs(quotes, now)
    new_rows = store.upsert_opportunities(db, opps, now)
    store.set_scanned_at(now)
    result.update(quotes=len(quotes), arbs=len(opps), new=len(new_rows))
    try:
        notify.notify_new(db, new_rows)
    except Exception:  # noqa: BLE001
        log.exception("arbitrage notify failed")


@celery_app.task(name="arbitrage.poll_and_scan")
def poll_and_scan() -> dict:
    if store.arbitrage_flag() == "off":
        return {"skipped": "flag off"}
    now = datetime.now(timezone.utc)
    result = {
        "polled": 0,
        "skipped_budget": 0,
        "skipped_no_events": 0,
        "quotes": 0,
        "arbs": 0,
        "new": 0,
    }
    try:
        _poll(now, result)
    except Exception:  # noqa: BLE001
        log.exception("arbitrage poll failed; scanning stored snapshots anyway")
    db = SessionLocal()
    try:
        _scan(db, now, result)
    finally:
        db.close()
    return result
