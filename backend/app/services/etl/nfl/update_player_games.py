"""Fill ``pred_nfl_player_games`` from nflverse weekly stats + schedules + snap counts.

One row per offensive skill player (QB, RB, WR, TE, FB) per game he appears in the
nflverse weekly frame, REG and POST. The NFL Streak Finder reads nothing else for history.

Sources (existing loaders only): ``nflverse_weekly.load_weekly_frame``,
``recv_yds_usage.load_schedule_rows``, ``anytime_td_snaps.load_snap_records``.

Team abbreviations. Stored ``team`` / ``opponent`` use the nflverse schedule set
(2024-2026): ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LA LAC LV
MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS. The real 2024, 2025 and 2026 weekly,
schedule and snap files all already use exactly this set (checked 2026-12-01: no drift).
``TEAM_ALIASES`` folds the spellings other feeds and older nflverse seasons use
(LAR/STL -> LA, OAK -> LV, SD -> LAC, WSH -> WAS, JAC -> JAX, ARZ -> ARI, ...) so a
drifted file still joins.

Rules:
- date / kickoff / is_home / opponent / days_rest come from the schedule game of
  (season, week, team). ``kickoff`` is naive UTC (nflverse ``gametime`` is US Eastern).
  ``is_home`` is NULL for neutral-site games (schedule ``location`` "Neutral": Super
  Bowls, international games), so they count as neither home nor away.
- ``days_rest`` = schedule ``home_rest`` / ``away_rest``, else days since the team's
  previous game that season; NULL for the team's first game of the season.
- POST rows keep the schedule's own week numbers (19-22), so the unique key never collides.
- snaps by (GSIS id, season, week): ``offense_pct`` 0-1; NULL when absent, never 0.
- Stats are copied as the frame has them (nflverse zero-fills, so a QB's receiving
  columns are 0, not NULL); a value the frame lacks or holds as NaN is stored NULL.
- A player who did not play on offense has no row: rows come only from the weekly frame,
  and a row needs an attempt, carry or target, or (QB/RB/WR/TE/FB only) offensive snaps.
  Special-teams-only appearances are dropped. Other positions with offensive usage are
  kept (two-way players such as Travis Hunter are listed CB by nflverse; an OL on a
  tackle-eligible catch also lands). ``position`` is stored as nflverse lists it.
- A weekly row whose game is not in the schedule is skipped (counted), never guessed.
"""

from __future__ import annotations

import logging
import math
from datetime import date, datetime, timezone
from typing import Any, Iterable

from app.services.etl.nfl.nfl_common import EASTERN

logger = logging.getLogger(__name__)

SKILL_POSITIONS = frozenset({"QB", "RB", "WR", "TE", "FB"})

TEAM_ALIASES = {
    "LAR": "LA",
    "STL": "LA",
    "SL": "LA",
    "OAK": "LV",
    "LVR": "LV",
    "SD": "LAC",
    "SDG": "LAC",
    "WSH": "WAS",
    "JAC": "JAX",
    "ARZ": "ARI",
    "BLT": "BAL",
    "CLV": "CLE",
    "HST": "HOU",
    "GNB": "GB",
    "KAN": "KC",
    "NWE": "NE",
    "NOR": "NO",
    "SFO": "SF",
    "TAM": "TB",
}

INT_STATS = (
    "attempts",
    "completions",
    "passing_tds",
    "interceptions",
    "carries",
    "rushing_tds",
    "targets",
    "receptions",
    "receiving_tds",
)
FLOAT_STATS = ("passing_yards", "rushing_yards", "receiving_yards")

# Columns compared to decide updated vs skipped (everything but id / updated_at).
VALUE_COLUMNS = (
    "player_name",
    "position",
    "season_type",
    "game_date",
    "kickoff",
    "team",
    "opponent",
    "is_home",
    "days_rest",
    *INT_STATS,
    *FLOAT_STATS,
    "offense_snaps",
    "offense_pct",
    "headshot_url",
)
KEY = ("player_id", "season", "week")

BATCH_SIZE = 1000  # 28 columns x 1000 stays far under Postgres' 65,535 binds


def norm_team(abbr: Any) -> str | None:
    if abbr is None or (isinstance(abbr, float) and math.isnan(abbr)):
        return None
    text = str(abbr).strip().upper()
    if not text or text == "NAN":
        return None
    return TEAM_ALIASES.get(text, text)


def _clean(value: Any) -> Any:
    """NaN / NA / numpy scalars -> plain Python or None."""
    if value is None:
        return None
    try:
        if value != value:  # NaN, pd.NA raises TypeError
            return None
    except TypeError:
        return None
    if hasattr(value, "item"):
        value = value.item()
    return value


def _int(value: Any) -> int | None:
    value = _clean(value)
    if value is None:
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    value = _clean(value)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _str(value: Any, limit: int | None = None) -> str | None:
    value = _clean(value)
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:limit] if limit else text


def _kickoff_utc(gameday: date, gametime: Any) -> datetime | None:
    text = _str(gametime)
    if not text:
        return None
    try:
        local = datetime.strptime(f"{gameday.isoformat()} {text[:5]}", "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return local.replace(tzinfo=EASTERN).astimezone(timezone.utc).replace(tzinfo=None)


def schedule_index(
    schedule_rows: Iterable[dict[str, Any]],
) -> dict[tuple[int, int, str], dict[str, Any]]:
    """(season, week, team) -> that team's game context, for every scheduled game."""
    games: list[dict[str, Any]] = []
    for game in schedule_rows:
        season, week = _int(game.get("season")), _int(game.get("week"))
        home, away = norm_team(game.get("home_team")), norm_team(game.get("away_team"))
        gameday = _str(game.get("gameday"))
        if not (season and week and home and away and gameday):
            continue
        try:
            game_date = date.fromisoformat(gameday[:10])
        except ValueError:
            continue
        game_type = (_str(game.get("game_type")) or "REG").upper()
        games.append(
            {
                "season": season,
                "week": week,
                "home": home,
                "away": away,
                "game_date": game_date,
                "kickoff": _kickoff_utc(game_date, game.get("gametime")),
                "season_type": "REG" if game_type == "REG" else "POST",
                "neutral": (_str(game.get("location")) or "").lower() == "neutral",
                "home_rest": _int(game.get("home_rest")),
                "away_rest": _int(game.get("away_rest")),
            }
        )

    # Previous game date per (season, team), for rest when the schedule lacks it.
    by_team: dict[tuple[int, str], list[date]] = {}
    for g in games:
        for team in (g["home"], g["away"]):
            by_team.setdefault((g["season"], team), []).append(g["game_date"])
    for dates in by_team.values():
        dates.sort()

    out: dict[tuple[int, int, str], dict[str, Any]] = {}
    for g in games:
        for team, opp, is_home, rest in (
            (g["home"], g["away"], True, g["home_rest"]),
            (g["away"], g["home"], False, g["away_rest"]),
        ):
            dates = by_team[(g["season"], team)]
            idx = dates.index(g["game_date"])
            if idx == 0:
                days_rest = None  # first game of the season
            elif rest is not None:
                days_rest = rest
            else:
                days_rest = (g["game_date"] - dates[idx - 1]).days
            out[(g["season"], g["week"], team)] = {
                "game_date": g["game_date"],
                "kickoff": g["kickoff"],
                "opponent": opp,
                "is_home": None if g["neutral"] else is_home,
                "days_rest": days_rest,
                "season_type": g["season_type"],
            }
    return out


def snap_index(
    snap_records: Iterable[dict[str, Any]],
) -> dict[tuple[str, int, int], tuple[int | None, float | None]]:
    """(gsis, season, week) -> (offense_snaps, offense_pct 0-1)."""
    out: dict[tuple[str, int, int], tuple[int | None, float | None]] = {}
    for rec in snap_records:
        pid = _str(rec.get("player_id") or rec.get("gsis_id"))
        season, week = _int(rec.get("season")), _int(rec.get("week"))
        if not (pid and season and week):
            continue
        snaps = _int(rec.get("offense_snaps"))
        pct = _float(rec.get("offense_pct"))
        if pct is not None and pct > 1.0:  # some builds publish 0-100
            pct = pct / 100.0
        out[(pid, season, week)] = (snaps, pct)
    return out


def build_rows(
    weekly_records: Iterable[dict[str, Any]],
    schedule: dict[tuple[int, int, str], dict[str, Any]],
    snaps: dict[tuple[str, int, int], tuple[int | None, float | None]],
    *,
    weeks: set[int] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Weekly frame records -> table rows. Returns (rows, skipped_unscheduled)."""
    rows: dict[tuple[str, int, int], dict[str, Any]] = {}
    unscheduled = 0
    for rec in weekly_records:
        position = (_str(rec.get("position")) or "").upper()
        if not position:
            continue
        pid = _str(rec.get("player_id"))
        season, week = _int(rec.get("season")), _int(rec.get("week"))
        if not (pid and season and week):
            continue
        if weeks is not None and week not in weeks:
            continue
        team = norm_team(rec.get("recent_team") or rec.get("team"))
        game = schedule.get((season, week, team)) if team else None
        if game is None:
            unscheduled += 1
            logger.info(
                "nfl player game unscheduled: %s %s w%s %s", pid, season, week, team
            )
            continue
        offense_snaps, offense_pct = snaps.get((pid, season, week), (None, None))
        used = any(
            (_int(rec.get(c)) or 0) > 0 for c in ("attempts", "carries", "targets")
        )
        if not used and (position not in SKILL_POSITIONS or not offense_snaps):
            continue  # special teams only: did not play on offense
        row: dict[str, Any] = {
            "player_id": pid[:20],
            "season": season,
            "week": week,
            "player_name": _str(
                rec.get("player_display_name") or rec.get("player_name"), 120
            ),
            "position": position,
            "season_type": game["season_type"],
            "game_date": game["game_date"],
            "kickoff": game["kickoff"],
            "team": team,
            "opponent": game["opponent"],
            "is_home": game["is_home"],
            "days_rest": game["days_rest"],
            "offense_snaps": offense_snaps,
            "offense_pct": offense_pct,
            "headshot_url": _str(rec.get("headshot_url"), 255),
        }
        for col in INT_STATS:
            row[col] = _int(rec.get(col))
        for col in FLOAT_STATS:
            row[col] = _float(rec.get(col))
        rows[(pid[:20], season, week)] = row
    return list(rows.values()), unscheduled


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        if a is None or b is None:
            return a is b
        return abs(float(a) - float(b)) < 1e-6
    return a == b


def upsert_rows(db, rows: list[dict[str, Any]], *, dry_run: bool = False) -> dict:
    """Insert new keys, update changed ones, skip identical ones.

    One ``INSERT ... ON CONFLICT (player_id, season, week) DO UPDATE`` statement per
    batch of ``BATCH_SIZE`` rows, committed per batch.
    """
    from app.models.predictions_models import NFLPlayerGame

    counts = {"inserted": 0, "updated": 0, "skipped": 0}
    if not rows:
        return counts
    seasons = sorted({r["season"] for r in rows})
    cols = [getattr(NFLPlayerGame, c) for c in (*KEY, *VALUE_COLUMNS)]
    existing: dict[tuple, tuple] = {}
    for rec in db.query(*cols).filter(NFLPlayerGame.season.in_(seasons)).all():
        existing[tuple(rec[:3])] = tuple(rec[3:])

    pending: list[dict[str, Any]] = []
    for row in rows:
        key = tuple(row[k] for k in KEY)
        old = existing.get(key)
        if old is None:
            counts["inserted"] += 1
        elif all(_same(o, row[c]) for o, c in zip(old, VALUE_COLUMNS)):
            counts["skipped"] += 1
            continue
        else:
            counts["updated"] += 1
        pending.append(row)

    if dry_run or not pending:
        return counts

    insert = _dialect_insert(db)
    now = datetime.utcnow()
    for start in range(0, len(pending), BATCH_SIZE):
        batch = [dict(r, updated_at=now) for r in pending[start : start + BATCH_SIZE]]
        stmt = insert(NFLPlayerGame.__table__).values(batch)
        stmt = stmt.on_conflict_do_update(
            index_elements=list(KEY),
            set_={c: stmt.excluded[c] for c in (*VALUE_COLUMNS, "updated_at")},
        )
        db.execute(stmt)
        db.commit()
    return counts


def _dialect_insert(db):
    name = db.get_bind().dialect.name
    if name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:  # pragma: no cover - only Postgres (prod) and sqlite (tests) are used
        raise RuntimeError(f"unsupported dialect for NFL player games upsert: {name}")
    return insert


def load_season_inputs(season: int) -> tuple[list[dict], list[dict] | None, list[dict]]:
    """(weekly records, schedule rows or None, snap records) for one season."""
    from app.services.etl.nfl.anytime_td_snaps import load_snap_records
    from app.services.etl.nfl.nflverse_weekly import load_weekly_frame
    from app.services.etl.nfl.recv_yds_usage import load_schedule_rows

    frame = load_weekly_frame(season)
    weekly = [] if frame is None else frame.to_dict(orient="records")
    return weekly, load_schedule_rows(season), load_snap_records(season)


def update_season(
    db,
    season: int,
    *,
    weeks: set[int] | None = None,
    dry_run: bool = False,
    inputs=None,
) -> dict:
    weekly, schedule_rows, snap_records = inputs or load_season_inputs(season)
    if not weekly:
        return {"status": "no_data", "reason": "weekly stats unavailable"}
    if not schedule_rows:
        return {"status": "no_data", "reason": "schedule unavailable"}
    rows, unscheduled = build_rows(
        weekly, schedule_index(schedule_rows), snap_index(snap_records), weeks=weeks
    )
    counts = upsert_rows(db, rows, dry_run=dry_run)
    counts["skipped_unscheduled"] = unscheduled
    counts["rows"] = len(rows)
    counts["status"] = "ok"
    return counts


def run(seasons=None, *, weeks=None, db=None) -> dict:
    """Daily refresh: current season, last 3 weeks (by default). Never raises."""
    own_session = db is None
    try:
        from app.services.etl.nfl.nfl_common import get_current_nfl_week, get_nfl_season

        if seasons is None:
            from app.services.odds_api_service import sport_in_season

            if not sport_in_season("americanfootball_nfl"):
                return {"status": "skipped", "reason": "offseason"}
            seasons = [get_nfl_season()]
            if weeks is None:
                current = get_current_nfl_week()
                weeks = list(range(max(1, current - 2), current + 1))
                if current >= 18:
                    weeks += [19, 20, 21, 22]  # postseason rides on the last REG week
        week_set = set(int(w) for w in weeks) if weeks is not None else None
        if own_session:
            from app.core.database import SessionLocal

            db = SessionLocal()
        by_season = {}
        for season in seasons:
            try:
                by_season[int(season)] = update_season(db, int(season), weeks=week_set)
            except Exception as exc:
                db.rollback()
                logger.exception("nfl player games failed for %s", season)
                by_season[int(season)] = {"status": "error", "error": str(exc)}
        statuses = {v.get("status") for v in by_season.values()}
        status = next((s for s in ("error", "no_data") if s in statuses), "ok")
        if status == "no_data":
            logger.warning("nfl player games: no nflverse data for %s", by_season)
        return {"status": status, "seasons": by_season}
    except Exception as exc:
        logger.exception("nfl player games run failed")
        return {"status": "error", "error": str(exc)}
    finally:
        if own_session and db is not None:
            db.close()
