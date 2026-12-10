"""Which NBA games are on a date, when ESPN's scoreboard refuses us.

ESPN started answering the worker with 403 Forbidden (2026-12-03). Without a slate,
today_active_players and yesterdays_players fail, every prop generator finds no
active players, and the prop boards and the Streak Finder go empty for the day.

The Odds API already knows the slate:
1. pred_nba_game_lines rows for the date (written by update_game_lines from the
   Odds API; they also cover yesterday, whose games the events list no longer has);
2. otherwise the Odds API events list for basketball_nba, which costs no credits;
3. otherwise API-Sports ``games`` (the box-score ETL's client), which also tells an
   off day (it answered, no NBA games) from an outage (it could not be asked).

Returns the same dicts as _espn.fetch_games_for_date, keyed on NBA.com team ids.
"""

from __future__ import annotations

import logging
from datetime import date, datetime

from app.services.etl.nba._espn import EASTERN, NBA_TEAM_NAMES

logger = logging.getLogger(__name__)

_ODDS_EVENTS_URL = "https://api.the-odds-api.com/v4/sports/basketball_nba/events"

# Odds API spellings that differ from NBA_TEAM_NAMES.
_NAME_FIX = {"LA Clippers": "Los Angeles Clippers", "LA Lakers": "Los Angeles Lakers"}
_ID_BY_NAME = {name.lower(): tid for tid, name in NBA_TEAM_NAMES.items()}


def team_id_for(name: str | None) -> int | None:
    raw = (name or "").strip()
    return _ID_BY_NAME.get(_NAME_FIX.get(raw, raw).lower())


def _game(home_id: int | None, away_id: int | None) -> dict | None:
    if not (home_id and away_id) or home_id == away_id:
        return None
    return {
        "home_team_id": home_id,
        "away_team_id": away_id,
        "home_team_name": NBA_TEAM_NAMES[home_id],
        "away_team_name": NBA_TEAM_NAMES[away_id],
    }


def _dedupe(games: list[dict | None]) -> list[dict]:
    seen: set[tuple[int, int]] = set()
    out: list[dict] = []
    for g in games:
        if g is None:
            continue
        key = (g["home_team_id"], g["away_team_id"])
        if key not in seen:
            seen.add(key)
            out.append(g)
    return out


def games_from_stored_lines(target_date: date) -> list[dict]:
    from app.core.database import SessionLocal
    from app.models.predictions_models import NBAGameLines

    db = SessionLocal()
    try:
        rows = (
            db.query(
                NBAGameLines.home_team_id,
                NBAGameLines.away_team_id,
                NBAGameLines.home_team_name,
                NBAGameLines.away_team_name,
            )
            .filter(NBAGameLines.game_date == target_date)
            .all()
        )
    finally:
        db.close()
    return _dedupe(
        [
            _game(
                hid if hid in NBA_TEAM_NAMES else team_id_for(hname),
                aid if aid in NBA_TEAM_NAMES else team_id_for(aname),
            )
            for hid, aid, hname, aname in rows
        ]
    )


def games_from_odds_events(
    target_date: date, events: list[dict] | None = None
) -> list[dict]:
    """Games whose Eastern commence date is target_date. ``events`` skips the fetch (tests)."""
    if events is None:
        events = _fetch_events()
    games: list[dict | None] = []
    for ev in events or []:
        try:
            start = datetime.fromisoformat(
                str(ev["commence_time"]).replace("Z", "+00:00")
            )
        except (KeyError, ValueError):
            continue
        if start.astimezone(EASTERN).date() != target_date:
            continue
        games.append(
            _game(team_id_for(ev.get("home_team")), team_id_for(ev.get("away_team")))
        )
    return _dedupe(games)


def _fetch_events() -> list[dict]:
    from app.core.config import settings
    from app.services.odds_api_sync import sync_odds_get

    api_key = getattr(settings, "ODDS_API_KEY", None)
    if not api_key:
        return []
    try:
        resp = sync_odds_get(
            _ODDS_EVENTS_URL,
            params={"apiKey": api_key},
            caller="etl.nba.slate_fallback.events.basketball_nba",
            timeout=30,
            raise_for_status=False,
        )
    except Exception as exc:  # noqa: BLE001 - a fallback must not raise its own error
        logger.warning("slate fallback: Odds API events failed: %s", exc)
        return []
    if resp is None or resp.status_code != 200:
        logger.warning(
            "slate fallback: Odds API events HTTP %s",
            resp.status_code if resp is not None else "blocked",
        )
        return []
    return resp.json() or []


NO_GAMES = "api_sports_no_games"


def games_from_api_sports(target_date: date) -> list[dict] | None:
    """Games API-Sports has for the date; None when it could not be asked."""
    from app.services.etl.nba._finals import api_sports_slate

    pairs = api_sports_slate(target_date)
    return None if pairs is None else _dedupe([_game(h, a) for h, a in pairs])


def fallback_games_for_date(target_date: date) -> tuple[list[dict], str]:
    """(games, source). An empty list with source ``NO_GAMES`` means API-Sports answered
    and there are no NBA games that day (an off day, not an outage); with source "none"
    no source knows the date."""
    try:
        games = games_from_stored_lines(target_date)
    except Exception as exc:  # noqa: BLE001
        logger.warning("slate fallback: stored game lines unreadable: %s", exc)
        games = []
    if games:
        return games, "pred_nba_game_lines"
    games = games_from_odds_events(target_date)
    if games:
        return games, "odds_api_events"
    try:
        known = games_from_api_sports(target_date)
    except Exception as exc:  # noqa: BLE001
        logger.warning("slate fallback: API-Sports slate failed: %s", exc)
        known = None
    if known:
        return known, "api_sports"
    return [], (NO_GAMES if known == [] else "none")
