"""NBA final scores that do not depend on ESPN.

ESPN answered the Railway worker with 403 Forbidden from 2026-12-02 (a few days),
which stopped game-market settlement and the daily finals store. Two sources, same
dict shape as ``_espn.parse_final_scores`` (team names in the Odds API spelling):

1. ``pred_nba_spread_actuals``: finals the 03:30 ET pipeline already stored (free);
2. API-Sports ``games`` (the NBA v2 client the box-score ETL uses). ``games?date=``
   filters by UTC date, so an evening game comes back under the next day: both days
   are read and each game is filed under its Eastern tip-off date.

Only finished games are returned; anything unmapped, non-NBA or without both scores is
dropped, so a caller gets "nothing" and keeps waiting rather than a wrong score.
"""

from __future__ import annotations

import logging
import time
from datetime import date, timedelta

from app.services.etl.nba._api_sports import API_SPORTS_TO_NBA, api_request
from app.services.etl.nba._espn import NBA_TEAM_NAMES
from app.services.etl.nba._season import is_offseason_date
from app.services.etl.nba.update_recent_games import (
    game_eastern_date,
    is_nba_league_game,
)

logger = logging.getLogger(__name__)

CACHE_SECONDS = 15 * 60
_cache: dict[date, tuple[float, list[dict]]] = {}


def clear_cache() -> None:
    _cache.clear()


def _finished(game: dict) -> bool:
    """``long`` ("Finished") is authoritative; ``short`` (3 / "FT") only when it is absent."""
    status = game.get("status") or {}
    if status.get("long"):
        return str(status["long"]).lower() == "finished"
    return status.get("short") in (3, "3", "FT")


def _points(game: dict, side: str) -> int | None:
    scores = (game.get("scores") or {}).get(side) or {}
    for key in ("points", "total"):  # v2 says points; v1 said total
        value = scores.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return int(value)
    return None


def parse_api_sports_finals(games: list[dict], day: date) -> list[dict]:
    """Finished NBA games whose Eastern tip-off date is ``day``."""
    finals: dict[int, dict] = {}
    for game in games or []:
        if not (is_nba_league_game(game) and _finished(game)):
            continue
        if game_eastern_date(game, date.min) != day:
            continue
        teams = game.get("teams") or {}
        home = API_SPORTS_TO_NBA.get((teams.get("home") or {}).get("id"))
        away = API_SPORTS_TO_NBA.get((teams.get("visitors") or {}).get("id"))
        hs, aws = _points(game, "home"), _points(game, "visitors")
        if not (home in NBA_TEAM_NAMES and away in NBA_TEAM_NAMES and home != away):
            continue
        if hs is None or aws is None:
            continue
        finals[game.get("id") or len(finals)] = {
            "home_team_name": NBA_TEAM_NAMES[home],
            "away_team_name": NBA_TEAM_NAMES[away],
            "home_score": hs,
            "away_score": aws,
        }
    return list(finals.values())


def api_sports_finals(day: date) -> list[dict]:
    """Finals for one Eastern date from API-Sports; [] on any failure (never raises)."""
    hit = _cache.get(day)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    if is_offseason_date(day):  # Summer League / preseason: not games we grade
        return []
    games: list[dict] = []
    try:
        for query_day in (day, day + timedelta(days=1)):
            data = api_request("games", params={"date": query_day.isoformat()})
            games += (data or {}).get("response") or []
    except Exception as exc:  # noqa: BLE001 - a fallback must not raise its own error
        logger.warning("API-Sports finals for %s failed: %s", day, exc)
        return []
    finals = parse_api_sports_finals(games, day)
    _cache[day] = (time.monotonic(), finals)
    return finals


def stored_finals(db, day: date) -> list[dict]:
    from app.models.predictions_models import NBASpreadActuals

    if db is None:
        return []
    try:
        rows = db.query(NBASpreadActuals).filter_by(game_date=day).all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("stored finals for %s unreadable: %s", day, exc)
        return []
    return [
        {
            "home_team_name": r.home_team_name,
            "away_team_name": r.away_team_name,
            "home_score": r.home_score,
            "away_score": r.away_score,
        }
        for r in rows
    ]


def fallback_finals(day: date, db=None) -> tuple[list[dict], str]:
    """(finals, source): stored finals first, then API-Sports. ([], "none") if neither."""
    finals = stored_finals(db, day)
    if finals:
        return finals, "pred_nba_spread_actuals"
    finals = api_sports_finals(day)
    return finals, ("api_sports" if finals else "none")
