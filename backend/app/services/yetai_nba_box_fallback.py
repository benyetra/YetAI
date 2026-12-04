"""Grade an NBA player prop from the box score the nightly ETL stored, when ESPN is down.

ESPN started answering the Railway worker with 403 Forbidden (2026-12-02; browser
headers did not lift it), which left every NBA prop pending until the 14-day backstop.
``pred_recent_games`` already holds each player's box line (API-Sports, filed under the
game's Eastern date by update_recent_games, which runs in the 03:30 ET pipeline), so
settlement can read the stat there instead.

It only ever answers when the evidence is unambiguous, and returns None otherwise so
the pick stays pending and ESPN is retried:

* the player resolves to one NBA.com id (roster names, exact match after suffix strip);
* exactly one box line exists for that id on the pick's game date;
* that line's opponent is one of the two teams in the pick (namesakes, wrong date);
* the player played (minutes > 0): a missing line or 0 minutes may be a DNP or a line
  not ingested yet, which a stored row cannot tell apart, so those wait for ESPN;
* the game has long been over (tip-off + 5h), so a line ingested mid-game is never read.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.services import espn_results

logger = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
GAME_OVER_AFTER = timedelta(hours=5)

# stat word (espn_results.PROP_STATS["NBA"]) -> pred_recent_games columns, summed
STAT_COLUMNS: dict[str, tuple[str, ...]] = {
    "points": ("points",),
    "rebounds": ("rebounds",),
    "assists": ("assists",),
    "steals": ("steals",),
    "blocks": ("blocks",),
    "threes": ("three_pt_made",),
    "turnovers": ("turnovers",),
    "pra": ("points", "rebounds", "assists"),
    "pr": ("points", "rebounds"),
    "pa": ("points", "assists"),
    "ra": ("rebounds", "assists"),
    "blocks_steals": ("blocks", "steals"),
}


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _game_over(commence_time, day: date, now: datetime) -> bool:
    start = _utc(commence_time)
    if start is not None:
        return now >= start + GAME_OVER_AFTER
    return now.astimezone(_ET).date() > day


def _player_id(db, player: str) -> int | None:
    from app.models.predictions_models import TeamRoster

    want = espn_results._person(player)
    if not want:
        return None
    ids = {
        pid
        for pid, name in db.query(TeamRoster.player_id, TeamRoster.player_name)
        if espn_results._person(name) == want
    }
    return ids.pop() if len(ids) == 1 else None


def _team_ids(spec: dict) -> set[int]:
    from app.services.etl.nba._slate_fallback import team_id_for

    ids = {team_id_for(spec.get("home_team")), team_id_for(spec.get("away_team"))}
    return ids if None not in ids else set()


def box_stat(
    db, spec: dict, commence_time=None, now: datetime | None = None
) -> float | None:
    """The stored value of ``spec["stat"]`` for ``spec["player"]``, or None (see module doc)."""
    if db is None or spec.get("league") != "NBA" or spec.get("market") != "player_prop":
        return None
    columns = STAT_COLUMNS.get(spec.get("stat") or "")
    day = spec.get("game_date")
    day = day if isinstance(day, date) else date.fromisoformat(str(day)[:10])
    now = now or datetime.now(timezone.utc)
    if not columns or not isinstance(spec.get("player"), str):
        return None
    if not _game_over(commence_time, day, now):
        return None
    teams = _team_ids(spec)
    pid = _player_id(db, spec["player"])
    if not teams or pid is None:
        return None

    from app.models.predictions_models import RecentGames

    rows = (
        db.query(RecentGames)
        .filter(RecentGames.player_id == pid, RecentGames.game_date == day)
        .all()
    )
    if len(rows) != 1 or rows[0].opponent_team_id not in teams:
        return None
    row = rows[0]
    if not row.minutes or row.minutes <= 0:
        return None
    values = [getattr(row, c) for c in columns]
    if any(v is None for v in values):
        return None
    logger.info(
        "YETAI_BOX_FALLBACK player=%s id=%s date=%s stat=%s value=%s",
        spec["player"],
        pid,
        day,
        spec["stat"],
        sum(values),
    )
    return float(sum(values))
