"""NFL Streak Finder read API: board, pick card, 30-day record.

The NBA read API (``nba_streaks.py``) keyed by (season, week) instead of a game date. Everything
is built from stored ``pred_nfl_streak_picks`` rows; filters are never re-scored on read (only
the ladder is, with the same scoring functions). Rules-based filters, not a proven edge.
"""

from __future__ import annotations

import threading
from datetime import date as date_type
from datetime import datetime, timedelta
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, load_only

from app.api.v1.predictions import require_paid_tier
from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.predictions_models import NFLPlayerGame, NFLStreakPick, OddsLineSnapshot
from app.services import odds_snapshots
from app.services.etl.grading_window import eastern_today
from app.services.etl.nfl import streak_scoring as scoring
from app.services.etl.nfl.nfl_common import get_current_nfl_week, get_nfl_season
from app.services.etl.nfl import slate_store, streak_finder
from app.services.etl.nfl.streak_config import load_config, streak_flag
from app.services.etl.nfl.streak_markets import (
    STREAK_MARKETS,
    market_label,
    odds_market,
)
from app.services.streaks import api_common as ac

router = APIRouter(prefix="/api/v1/nfl/streaks", tags=["predictions"])

CACHE_TTL_SECONDS = 300  # backstop; a new run_at changes the board key
MAX_WEEKS = 25
TIERS = ("qualified", "near_miss")
FILTER_KEYS = ("l10", "position", "season", "venue", "rest")


# ---------- access ----------


def streak_access(current_user: dict = Depends(get_current_user)) -> dict:
    """Flag + tier gate. 401 comes from get_current_user; admins bypass the tier gate."""
    flag = streak_flag()
    is_admin = bool(current_user.get("is_admin"))
    if flag == "off" or (flag == "admin" and not is_admin):
        raise HTTPException(status_code=404, detail="streak_finder_disabled")
    if is_admin:
        return current_user
    return require_paid_tier(current_user)


# ---------- small helpers ----------

_utc, _iso, _naive_utc, _r3, _num = ac.utc, ac.iso, ac.naive_utc, ac.r3, ac.num
_filter_out = ac.filter_out
_sort_key = ac.sort_key
_none_key = ac.none_sort_key
_tally = ac.tally

_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 256


def _cached(key: str, build) -> dict:
    """Process-level TTL read-through (routes are sync; each worker keeps its own copy)."""
    return ac.cached(_CACHE, _CACHE_LOCK, key, build, CACHE_TTL_SECONDS, _CACHE_MAX)


def _tip(row: NFLStreakPick) -> Optional[str]:
    return _iso(row.commence_time)


def _matchup(row: NFLStreakPick) -> Optional[str]:
    if not row.team or not row.opponent:
        return None
    if (
        row.is_home is None
    ):  # neutral site: no home/away; same text from either team's pick
        return " vs ".join(sorted((row.team, row.opponent)))
    return (
        f"{row.opponent} @ {row.team}"
        if row.is_home
        else f"{row.team} @ {row.opponent}"
    )


def _week_label(week: int) -> str:
    return f"Week {week}"


def _week_ref(season: int, week: int) -> dict:
    return {"season": season, "week": week, "label": _week_label(week)}


def _order_and_rank(
    rows: list[NFLStreakPick],
) -> list[tuple[NFLStreakPick, Optional[int]]]:
    return ac.order_and_rank(rows, TIERS)


# ---------- the default week ----------


def _newest_run_week(
    db: Session, season: Optional[int] = None
) -> Optional[tuple[int, int]]:
    """(season, week) of the newest week that has a run (within ``season`` when given)."""
    q = db.query(NFLStreakPick.season, NFLStreakPick.week)
    if season is not None:
        q = q.filter(NFLStreakPick.season == season)
    row = q.order_by(NFLStreakPick.season.desc(), NFLStreakPick.week.desc()).first()
    return None if row is None else (row[0], row[1])


def _default_week(db: Session) -> Optional[tuple[int, int]]:
    """The newer of the newest week with a run and the newest saved slate (the "new week, no
    lines yet" case). Database reads only: a request never touches the schedule source. None when
    there is neither (empty board)."""
    slate = slate_store.load_slate(db)
    cands = [
        w
        for w in (_newest_run_week(db), slate and (slate["season"], slate["week"]))
        if w
    ]
    return max(cands) if cands else None


def _resolve_week(
    db: Session, season: Optional[int], week: Optional[int]
) -> tuple[int, int]:
    """Season/week for a board request. A missing week is the newest week of that season with a
    run (else its newest saved slate week, else week 1: an empty board)."""
    if season is not None and week is not None:
        return season, week
    if season is None:
        d = _default_week(db)
        if d is None:
            s0 = get_nfl_season()
            d = (
                s0,
                get_current_nfl_week(s0),
            )  # calendar only, no network; nothing stored anyway
        return d[0], d[1] if week is None else week
    run = _newest_run_week(db, season)
    slate = slate_store.load_slate(db, season=season)
    cands = [w for w in (run, slate and (slate["season"], slate["week"])) if w]
    return season, max(cands)[1] if cands else 1


def _weeks(db: Session) -> list[tuple[int, int]]:
    """Weeks that have a run, newest first."""
    return [
        (s, w)
        for s, w in db.query(NFLStreakPick.season, NFLStreakPick.week)
        .distinct()
        .order_by(NFLStreakPick.season.desc(), NFLStreakPick.week.desc())
        .limit(MAX_WEEKS)
        .all()
    ]


def _previous_week(db: Session, season: int, week: int) -> Optional[dict]:
    """Newest earlier week with published picks, else None."""
    row = (
        db.query(NFLStreakPick.season, NFLStreakPick.week)
        .filter(
            NFLStreakPick.tier.in_(TIERS),
            or_(
                NFLStreakPick.season < season,
                (NFLStreakPick.season == season) & (NFLStreakPick.week < week),
            ),
        )
        .order_by(NFLStreakPick.season.desc(), NFLStreakPick.week.desc())
        .first()
    )
    return None if row is None else {"season": row[0], "week": row[1]}


# ---------- pick object ----------


def _pick_out(row: NFLStreakPick, rank: Optional[int]) -> dict:
    stored = row.filters or []
    detail = None
    if row.tier == "near_miss" and row.near_miss_reason:
        detail = scoring.near_miss_detail(stored, row.near_miss_reason, load_config())
    return {
        "id": row.id,
        "player_id": row.player_id,
        "player_name": row.player_name,
        "position": row.position,
        "team_abbr": row.team,
        "opponent_abbr": row.opponent,
        "is_home": row.is_home,
        "event_id": row.event_id,
        "matchup": _matchup(row),
        "tip_time": _tip(row),
        "week": row.week,
        "game_date": row.game_date.isoformat() if row.game_date else None,
        "headshot_url": row.headshot_url,
        "market": row.market,
        "market_label": (
            market_label(row.market) if row.market in STREAK_MARKETS else row.market
        ),
        "side": row.side,
        "line": row.line,
        "price": row.price,
        "book": row.book,
        "best_price": row.best_price,
        "best_book": row.best_book,
        "current_line": row.current_line,
        "current_price": row.current_price,
        "tier": row.tier,
        "near_miss_reason": row.near_miss_reason,
        "near_miss_detail": detail,
        "filters": [_filter_out(f) for f in stored],
        "info_filters": [],  # shape kept for the shared UI
        "min_rate": _r3(row.min_rate),
        "implied_prob": _r3(row.implied_prob),
        "edge": _r3(row.edge),
        "total_games": row.total_games,
        "rank": rank,
        "matchup_player": None,  # NFL has no opposing-player matchup
        "defense": row.defense,
        "warnings": list(row.warnings or []),
        "withdrawn_reason": row.withdrawn_reason,
        "result": row.result,
        "actual_value": _num(row.actual_value),
    }


# ---------- record ----------


def _record_entries(
    db: Session, start: date_type, end: date_type
) -> list[NFLStreakPick]:
    """First published row per (season, week, player, market), graded hit/miss/push only."""
    rows = (
        db.query(NFLStreakPick)
        .options(
            load_only(
                NFLStreakPick.id,
                NFLStreakPick.season,
                NFLStreakPick.week,
                NFLStreakPick.game_date,
                NFLStreakPick.player_id,
                NFLStreakPick.market,
                NFLStreakPick.tier,
                NFLStreakPick.run_at,
                NFLStreakPick.result,
                NFLStreakPick.price,
                NFLStreakPick.line_clv,
            )
        )
        .filter(
            NFLStreakPick.game_date >= start,
            NFLStreakPick.game_date <= end,
            NFLStreakPick.tier.in_(TIERS),
            NFLStreakPick.withdrawn_reason.is_(None),
        )
        .order_by(NFLStreakPick.run_at, NFLStreakPick.id)
        .all()
    )
    first = ac.first_published(
        rows, lambda r: (r.season, r.week, r.player_id, r.market)
    )
    return [r for r in first if r.result in ("hit", "miss", "push")]


def _record_window(days: int) -> tuple[date_type, date_type]:
    today = eastern_today()
    return today - timedelta(days=days), today - timedelta(days=1)


def _record(db: Session, days: int) -> dict:
    """Cached on (days, end date): the board header reuses the days=30 entry."""
    start, end = _record_window(days)
    return _cached(
        f"nfl_streaks:record:{days}:{end}", lambda: _build_record(db, days, start, end)
    )


def _build_record(db: Session, days: int, start: date_type, end: date_type) -> dict:
    entries = _record_entries(db, start, end)
    order = {m: i for i, m in enumerate(load_config().markets)}
    by_market = []
    for t in TIERS:
        markets = sorted(
            {r.market for r in entries if r.tier == t},
            key=lambda m: (order.get(m, len(order)), m),
        )
        for m in markets:
            row = _tally([r for r in entries if r.tier == t and r.market == m], False)
            by_market.append(
                {
                    "tier": t,
                    "market": m,
                    "market_label": market_label(m) if m in STREAK_MARKETS else m,
                    **row,
                }
            )
    return {
        "days": days,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "tiers": {t: _tally([r for r in entries if r.tier == t], True) for t in TIERS},
        "by_market": by_market,
    }


# ---------- board ----------


def _latest_run(db: Session, season: int, week: int):
    return (
        db.query(func.max(NFLStreakPick.run_at))
        .filter(NFLStreakPick.season == season, NFLStreakPick.week == week)
        .scalar()
    )


def _newest(q, season: int, week: int, run_at: datetime) -> list:
    """Newest published row per (player, market) across the week's runs up to ``run_at``: the
    board's row set. ``q`` selects NFLStreakPick or just the columns the ordering reads.
    """
    newest: dict[tuple, Any] = {}
    for r in (
        q.filter(
            NFLStreakPick.season == season,
            NFLStreakPick.week == week,
            NFLStreakPick.tier.in_(TIERS),
            NFLStreakPick.run_at <= run_at,
        )
        .order_by(NFLStreakPick.run_at, NFLStreakPick.id)
        .all()
    ):
        newest[(r.player_id, r.market)] = r
    return list(newest.values())


def _lines_as_of(
    db: Session, dates: list[date_type], run_at: datetime, markets
) -> Optional[str]:
    if not dates:
        return None
    ts = (
        db.query(func.max(OddsLineSnapshot.last_seen_at))
        .filter(
            OddsLineSnapshot.game_date >= min(dates),
            OddsLineSnapshot.game_date <= max(dates),
            OddsLineSnapshot.market.in_([odds_market(m) for m in markets]),
            OddsLineSnapshot.last_seen_at <= _naive_utc(run_at),
        )
        .scalar()
    )
    return _iso(ts)


def _games(rows: list[NFLStreakPick]) -> list[dict]:
    seen: dict[str, NFLStreakPick] = {}
    for r in rows:
        if r.event_id and r.event_id not in seen:
            seen[r.event_id] = r
    out = []
    for eid, r in seen.items():
        home, away = (r.team, r.opponent) if r.is_home else (r.opponent, r.team)
        if (
            r.is_home is None
        ):  # neutral: a stable alphabetical order for both teams' picks
            away, home = sorted((r.team, r.opponent))
        out.append(
            {
                "event_id": eid,
                "matchup": _matchup(r),
                "away_abbr": away,
                "home_abbr": home,
                "tip_time": _tip(r),
            }
        )
    return sorted(out, key=lambda g: (g["tip_time"] or "", g["event_id"]))


def _week_date(db: Session, season: int, week: int) -> Optional[str]:
    d = (
        db.query(func.min(NFLStreakPick.game_date))
        .filter(NFLStreakPick.season == season, NFLStreakPick.week == week)
        .scalar()
    )
    return d.isoformat() if d else None


def _build_board(
    db: Session,
    season: int,
    week: int,
    run_at: Optional[datetime],
    tier: Optional[str],
    market: Optional[str],
    side: Optional[str],
    min_price: Optional[int],
) -> dict:
    cfg = load_config()
    rec = _record(db, 30)
    base = {
        "season": season,
        "week": week,
        "week_label": _week_label(week),
        "previous_week": _previous_week(db, season, week),
        "weeks": [_week_ref(s, w) for s, w in _weeks(db)],
        "date": _week_date(db, season, week),
        "run_at": None,
        "availability": (
            slate_store.load_slate(db, season=season, week=week) or {}
        ).get("availability"),
        "lines_as_of": None,
        "starters": None,
        "position_filter_enabled": cfg.position_filter_enabled,
        "counts": {t: 0 for t in TIERS},
        "markets": list(cfg.markets),
        "games": [],
        "record": {"days": 30, **{t: rec["tiers"][t] for t in TIERS}},
        "picks": [],
    }
    if run_at is None:
        return base

    def keep(r) -> bool:
        return (
            (market is None or r.market == market)
            and (side is None or r.side == side)
            and (min_price is None or (r.price is not None and r.price >= min_price))
        )

    # The run stops re-scoring a prop once its game kicks off (and carries props that drop off
    # as withdrawn rows), so show each published prop at its newest row across the week's runs.
    run_rows = _newest(db.query(NFLStreakPick), season, week, run_at)
    # Tab badges: counts honour every filter except `tier`.
    untiered = [r for r in run_rows if keep(r)]
    rows = [r for r in untiered if tier in (None, "all") or r.tier == tier]
    ordered = _order_and_rank(rows)
    # Freshness and the game filter describe the week's whole slate on every tab: with no
    # published pick the Qualified tab must still say when lines were read and that the week
    # exists (a few columns of every scored row, one row kept per game).
    game_rows = (
        db.query(
            NFLStreakPick.event_id,
            NFLStreakPick.team,
            NFLStreakPick.opponent,
            NFLStreakPick.is_home,
            NFLStreakPick.commence_time,
            NFLStreakPick.game_date,
        )
        .filter(
            NFLStreakPick.season == season,
            NFLStreakPick.week == week,
            NFLStreakPick.run_at <= run_at,
        )
        .distinct()
        .all()
    )
    if tier == "all":
        # Player search: every prop the latest run scored, below the published ones.
        have = {(r.player_id, r.market) for r in run_rows}
        below = (
            db.query(NFLStreakPick)
            .filter(
                NFLStreakPick.season == season,
                NFLStreakPick.week == week,
                NFLStreakPick.run_at <= run_at,
                NFLStreakPick.tier == "none",
            )
            .order_by(NFLStreakPick.run_at, NFLStreakPick.id)
            .all()
        )
        below = ac.newest_unshown(below, have)
        below = [r for r in below if keep(r)]
        rows += below
        ordered += [(r, None) for r in sorted(below, key=_none_key)]
    base.update(
        run_at=_iso(run_at),
        lines_as_of=_lines_as_of(
            db, [r.game_date for r in game_rows], run_at, cfg.markets
        ),
        counts={
            t: sum(1 for r in untiered if r.tier == t and r.withdrawn_reason is None)
            for t in TIERS
        },
        games=_games(game_rows),
        picks=[_pick_out(r, rank) for r, rank in ordered],
    )
    return base


# ---------- card ----------


def _result(g: scoring.Game, pick: NFLStreakPick) -> Optional[str]:
    v = scoring.stat_value(g, pick.market)
    return None if v is None else scoring.outcome(v, pick.line, pick.side)


def _ladder_prices(db: Session, pick: NFLStreakPick) -> dict[float, tuple[int, str]]:
    """{line: (price, book)} for the pick's side from the quotes in effect at run_at. A
    fixed-line market (anytime TD) has no per-line quotes: its only price is the published one.
    """
    if not pick.player_name or STREAK_MARKETS[pick.market]["fixed_line"] is not None:
        return {}
    rows = odds_snapshots.quotes_at(
        db,
        pick.game_date,
        odds_market(pick.market),
        pick.player_name,
        _naive_utc(pick.run_at),
    )
    return ac.ladder_prices(rows, pick.book, pick.side)


def _build_card(db: Session, pick: NFLStreakPick) -> dict:
    cfg = load_config()
    # Same row set and ordering as the board (its latest run for the week).
    same = _newest(
        db.query(
            NFLStreakPick.id,
            NFLStreakPick.player_id,
            NFLStreakPick.market,
            NFLStreakPick.tier,
            NFLStreakPick.rank_score,
            NFLStreakPick.withdrawn_reason,
        ),
        pick.season,
        pick.week,
        _latest_run(db, pick.season, pick.week) or pick.run_at,
    )
    rank = dict(((r.player_id, r.market), k) for r, k in _order_and_rank(same)).get(
        (pick.player_id, pick.market)
    )

    stored = {f.get("key"): set(f.get("game_ids") or []) for f in pick.filters or []}
    used = set().union(*stored.values()) if stored else set()
    # This season's games, plus earlier-season games any filter used.
    in_scope = NFLPlayerGame.season == pick.season
    if used:
        in_scope = or_(in_scope, NFLPlayerGame.id.in_(used))
    rows = (
        db.query(NFLPlayerGame)
        .filter(
            NFLPlayerGame.player_id == pick.player_id,
            NFLPlayerGame.game_date < pick.game_date,
            in_scope,
        )
        .order_by(NFLPlayerGame.game_date, NFLPlayerGame.id)
        .all()
    )
    games = [scoring.Game.from_row(r) for r in rows]

    log = []
    for g in games:
        counted = scoring.is_counted(g, cfg, pick.market)
        log.append(
            {
                "game_id": g.game_id,
                "date": g.game_date.isoformat(),
                "season": scoring.season_label(g.season),
                "week": g.week,
                "opponent_abbr": streak_finder._abbr(g.opponent),
                "is_home": g.is_home,
                "days_rest": g.days_rest,
                "minutes": None,
                "snap_pct": _r3(g.snap_pct),
                "value": _num(scoring.stat_value(g, pick.market)),
                "counted": counted,
                "excluded_reason": None if counted else "under_snaps",
                "result": _result(g, pick),
                "in": {k: g.game_id in stored.get(k, set()) for k in FILTER_KEYS},
            }
        )

    prices = _ladder_prices(db, pick)
    ladder = []
    for rung in scoring.ladder(
        games, pick.market, pick.side, pick.line, cfg, pick.season
    ):
        price, book = prices.get(float(rung["line"]), (None, None))
        if float(rung["line"]) == float(pick.line) and pick.price is not None:
            price, book = (
                pick.price,
                pick.book,
            )  # the published rung shows what was published
        if STREAK_MARKETS[pick.market]["fixed_line"] is not None:
            rung = {
                **rung,
                "offset": len(ladder),
            }  # TD rungs: 1+ TD, 2+ TD -> offset 0, 1
        ladder.append({**rung, "rate": _r3(rung["rate"]), "price": price, "book": book})

    # Context only (not a filter): the player's past games against this week's opponent.
    matchup_games = [
        {
            "date": g.game_date.isoformat(),
            "season": scoring.season_label(g.season),
            "week": g.week,
            "opponent_abbr": streak_finder._abbr(g.opponent),
            "value": _num(scoring.stat_value(g, pick.market)),
            "snap_pct": _r3(g.snap_pct),
            "result": _result(g, pick),
        }
        for g in _vs_opponent(db, pick)
    ]
    return {
        "pick": _pick_out(pick, rank),
        "game_log": log,
        "ladder": ladder,
        "matchup_games": matchup_games,
    }


def _vs_opponent(db: Session, pick: NFLStreakPick) -> list[scoring.Game]:
    if not pick.opponent:
        return []
    # the table keeps nflverse's "LA"; the pick stores the normalised "LAR"
    spellings = {pick.opponent, "LA" if pick.opponent == "LAR" else pick.opponent}
    return [
        scoring.Game.from_row(r)
        for r in db.query(NFLPlayerGame)
        .filter(
            NFLPlayerGame.player_id == pick.player_id,
            NFLPlayerGame.opponent.in_(spellings),
            NFLPlayerGame.game_date < pick.game_date,
        )
        .order_by(NFLPlayerGame.game_date, NFLPlayerGame.id)
        .all()
    ]


# ---------- routes ----------


@router.get("/record")
def get_record(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
    _user: dict = Depends(streak_access),
) -> dict:
    return _record(db, days)


@router.get("")
@router.get("/", include_in_schema=False)
def get_board(
    season: Optional[int] = Query(None, description="NFL season (default: open slate)"),
    week: Optional[int] = Query(
        None, ge=1, le=30, description="Week (default: open slate)"
    ),
    tier: Optional[Literal["qualified", "near_miss", "all"]] = None,
    market: Optional[str] = None,
    side: Optional[Literal["over", "under"]] = None,
    min_price: Optional[int] = Query(None, description="Keep price >= min_price"),
    db: Session = Depends(get_db),
    _user: dict = Depends(streak_access),
) -> dict:
    season, week = _resolve_week(db, season, week)
    run_at = _latest_run(db, season, week)
    key = (
        f"nfl_streaks:board:{season}:{week}:{_iso(run_at)}:{eastern_today()}"
        f":{tier}:{market}:{side}:{min_price}"
    )
    return _cached(
        key,
        lambda: _build_board(db, season, week, run_at, tier, market, side, min_price),
    )


@router.get("/{pick_id}")
def get_card(
    pick_id: int,
    db: Session = Depends(get_db),
    _user: dict = Depends(streak_access),
) -> dict:
    pick = db.get(NFLStreakPick, pick_id)
    if pick is None:
        raise HTTPException(status_code=404, detail="streak_pick_not_found")
    return _build_card(db, pick)
