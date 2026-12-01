"""NBA Streak Finder read API: board, pick card, 30-day record.

Everything is built from stored ``pred_nba_streak_picks`` rows; filters are never re-scored on
read (only the ladder is, with the same scoring functions). Rules-based filters, not a proven edge.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from datetime import date as date_type
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, load_only

from app.api.v1.predictions import require_paid_tier
from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.predictions_models import (
    OddsLineSnapshot,
    RecentGames,
    StreakPick,
    TeamRoster,
    TodayActivePlayers,
)
from app.services import odds_snapshots
from app.services.etl.grading_window import eastern_today
from app.services.etl.nba import streak_scoring as scoring
from app.services.etl.nba.streak_finder import same_game_other_side
from app.services.etl.nba._season import season_opener, season_start_year
from app.services.etl.nba.streak_config import load_config, odds_market, streak_flag
from app.services.odds_math import Quote, best_quote, units_for_result

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/nba/streaks", tags=["predictions"])

CACHE_TTL_SECONDS = 300  # backstop; a new run_at changes the board key
TIERS = ("qualified", "near_miss")
MARKET_LABELS = {
    "points": "PTS",
    "rebounds": "REB",
    "assists": "AST",
    "three_pt_made": "3PM",
    "pra": "PRA",
    "steals": "STL",
    "blocks": "BLK",
}
FILTER_KEYS = ("l10", "position", "season", "venue", "rest")
STAT_COLUMNS = ("points", "rebounds", "assists", "three_pt_made", "steals", "blocks")


# ---------- access ----------


def streak_access(current_user: dict = Depends(get_current_user)) -> dict:
    """Flag + tier gate. 401 comes from get_current_user; see STREAK-COMMON decision 8."""
    flag = streak_flag()
    is_admin = bool(current_user.get("is_admin"))
    if flag == "off" or (flag == "admin" and not is_admin):
        raise HTTPException(status_code=404, detail="streak_finder_disabled")
    if is_admin:
        return current_user
    return require_paid_tier(current_user)


# ---------- small helpers ----------


@lru_cache(maxsize=1)
def _team_abbrs() -> dict[int, str]:
    from nba_api.stats.static import teams

    return {t["id"]: t["abbreviation"] for t in teams.get_teams()}


def _abbr(team_id: Optional[int]) -> Optional[str]:
    return _team_abbrs().get(team_id) if team_id is not None else None


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return (
        dt.replace(tzinfo=timezone.utc)
        if dt.tzinfo is None
        else dt.astimezone(timezone.utc)
    )


def _iso(dt: Optional[datetime]) -> Optional[str]:
    dt = _utc(dt)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def _naive_utc(dt: datetime) -> datetime:
    return _utc(dt).replace(tzinfo=None)


def _r3(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(float(v), 3)


def _num(v: Optional[float]) -> Optional[float | int]:
    """Stat values: 31.0 -> 31, 31.5 stays."""
    if v is None:
        return None
    v = float(v)
    return int(v) if v.is_integer() else round(v, 1)


def _tip(row: StreakPick) -> Optional[str]:
    return _iso(row.commence_time)


def _matchup(row: StreakPick) -> Optional[str]:
    team, opp = _abbr(row.team_id), _abbr(row.opponent_team_id)
    if not team or not opp or row.is_home is None:
        return None
    return f"{opp} @ {team}" if row.is_home else f"{team} @ {opp}"


_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 256


def _cached(key: str, build) -> dict:
    """Process-level TTL read-through (routes are sync; each worker keeps its own copy)."""
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and hit[0] > now:
            return hit[1]
    data = build()
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            for k in [k for k, (exp, _) in _CACHE.items() if exp <= now] or [
                next(iter(_CACHE))
            ]:
                _CACHE.pop(k, None)
        _CACHE[key] = (now + CACHE_TTL_SECONDS, data)
    return data


# ---------- pick object ----------


def _filter_out(f: dict) -> dict:
    return {
        "key": f.get("key"),
        "label": f.get("label"),
        "hits": f.get("hits"),
        "games": f.get("games"),
        "rate": _r3(f.get("rate")),
        "min_games": f.get("min_games"),
        "status": f.get("status"),
        "note": f.get("note"),
    }


def _matchup_names(db: Session, rows: list[StreakPick]) -> dict[int, str]:
    ids = {r.matchup_player_id for r in rows if r.matchup_player_id is not None}
    if not ids:
        return {}
    names: dict[int, str] = {}
    sources = (
        (TeamRoster.player_id, TeamRoster.player_name),
        (TodayActivePlayers.player_id, TodayActivePlayers.player_name),
        (StreakPick.player_id, StreakPick.player_name),
    )
    for pid_col, name_col in sources:
        missing = ids - set(names)
        if not missing:
            break
        for pid, name in (
            db.query(pid_col, name_col)
            .filter(pid_col.in_(missing), name_col.isnot(None))
            .all()
        ):
            names.setdefault(pid, name)
    return names


def _pick_out(row: StreakPick, names: dict[int, str], rank: Optional[int]) -> dict:
    stored = row.filters or []
    # Old rows may still carry the retired informational "position_all" result: ignore it.
    shown = [f for f in stored if f.get("key") != "position_all"]
    detail = None
    if row.tier == "near_miss" and row.near_miss_reason:
        detail = scoring.near_miss_detail(stored, row.near_miss_reason, load_config())
    mp = None
    if row.matchup_player_id is not None:
        mp = {
            "id": row.matchup_player_id,
            "name": names.get(row.matchup_player_id),
            "source": row.matchup_source,
        }
    return {
        "id": row.id,
        "player_id": row.player_id,
        "player_name": row.player_name,
        "team_abbr": _abbr(row.team_id),
        "opponent_abbr": _abbr(row.opponent_team_id),
        "is_home": row.is_home,
        "event_id": row.event_id,
        "matchup": _matchup(row),
        "tip_time": _tip(row),
        "market": row.market,
        "market_label": MARKET_LABELS.get(row.market, row.market),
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
        "filters": [_filter_out(f) for f in shown],
        "info_filters": [],  # shape kept; the informational result was retired
        "min_rate": _r3(row.min_rate),
        "implied_prob": _r3(row.implied_prob),
        "edge": _r3(row.edge),
        "total_games": row.total_games,
        "rank": rank,
        "matchup_player": mp,
        "warnings": list(row.warnings or []),
        "withdrawn_reason": row.withdrawn_reason,
        "result": row.result,
        "actual_value": _num(row.actual_value),
    }


def _sort_key(r: StreakPick):
    return (-(r.rank_score or 0), r.player_id, r.market)


def _order_and_rank(rows: list[StreakPick]) -> list[tuple[StreakPick, Optional[int]]]:
    """Live rows (qualified first, rank 1..n per tier), then withdrawn (rank None)."""
    out: list[tuple[StreakPick, Optional[int]]] = []
    for tier in TIERS:
        live = sorted(
            (r for r in rows if r.tier == tier and r.withdrawn_reason is None),
            key=_sort_key,
        )
        out += [(r, i) for i, r in enumerate(live, 1)]
    for tier in TIERS:
        gone = sorted(
            (r for r in rows if r.tier == tier and r.withdrawn_reason is not None),
            key=_sort_key,
        )
        out += [(r, None) for r in gone]
    return out


# ---------- record ----------


def _tally(entries: list[StreakPick], with_clv: bool) -> dict:
    hits = sum(r.result == "hit" for r in entries)
    misses = sum(r.result == "miss" for r in entries)
    pushes = sum(r.result == "push" for r in entries)
    decided = hits + misses
    # Units/ROI only over picks with a posted price: units_for_result would book a missing
    # price at an assumed -110, which is not the record of a posted price.
    priced = [r for r in entries if r.price]
    raw_units = sum(units_for_result(r.result, r.price) for r in priced)
    out = {
        "picks": len(entries),
        "hits": hits,
        "misses": misses,
        "pushes": pushes,
        "hit_rate": round(hits / decided, 3) if decided else None,
        "units": round(raw_units, 2),
        "roi": round(raw_units / len(priced), 3) if priced else None,
    }
    if with_clv:
        clv = [float(r.line_clv) for r in entries if r.line_clv is not None]
        out["avg_line_clv"] = round(sum(clv) / len(clv), 3) if clv else None
    return out


def _record_entries(db: Session, start: date_type, end: date_type) -> list[StreakPick]:
    """First published row per (game_date, player, market), graded hit/miss/push only."""
    rows = (
        db.query(StreakPick)
        .options(
            load_only(
                StreakPick.id,
                StreakPick.game_date,
                StreakPick.player_id,
                StreakPick.market,
                StreakPick.tier,
                StreakPick.run_at,
                StreakPick.result,
                StreakPick.price,
                StreakPick.line_clv,
            )
        )
        .filter(
            StreakPick.game_date >= start,
            StreakPick.game_date <= end,
            StreakPick.tier.in_(TIERS),
            StreakPick.withdrawn_reason.is_(None),
        )
        .order_by(StreakPick.run_at, StreakPick.id)
        .all()
    )
    first: dict[tuple, StreakPick] = {}
    for r in rows:
        first.setdefault((r.game_date, r.player_id, r.market), r)
    return [r for r in first.values() if r.result in ("hit", "miss", "push")]


def _record_tiers(entries: list[StreakPick], with_clv: bool) -> dict:
    return {t: _tally([r for r in entries if r.tier == t], with_clv) for t in TIERS}


def _record_window(days: int) -> tuple[date_type, date_type]:
    today = eastern_today()
    return today - timedelta(days=days), today - timedelta(days=1)


def _record(db: Session, days: int) -> dict:
    """Cached on (days, end date): the board header reuses the days=30 entry."""
    start, end = _record_window(days)
    return _cached(
        f"nba_streaks:record:{days}:{end}", lambda: _build_record(db, days, start, end)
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
                {"tier": t, "market": m, "market_label": MARKET_LABELS.get(m, m), **row}
            )
    return {
        "days": days,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "tiers": _record_tiers(entries, True),
        "by_market": by_market,
    }


# ---------- board ----------


def _latest_run(db: Session, game_date: Optional[date_type] = None):
    q = db.query(func.max(StreakPick.run_at))
    if game_date is not None:
        q = q.filter(StreakPick.game_date == game_date)
    return q.scalar()


def _lines_as_of(
    db: Session, game_date: date_type, run_at: datetime, markets
) -> Optional[str]:
    ts = (
        db.query(func.max(OddsLineSnapshot.last_seen_at))
        .filter(
            OddsLineSnapshot.game_date == game_date,
            OddsLineSnapshot.market.in_([odds_market(m) for m in markets]),
            OddsLineSnapshot.last_seen_at <= _naive_utc(run_at),
        )
        .scalar()
    )
    return _iso(ts)


def _newest(q, game_date: date_type, run_at: datetime) -> list:
    """Newest published row per (player, market) up to ``run_at``: the board's row set.
    ``q`` selects StreakPick or just the columns _order_and_rank/_sort_key read."""
    newest: dict[tuple, Any] = {}
    for r in (
        q.filter(
            StreakPick.game_date == game_date,
            StreakPick.tier.in_(TIERS),
            StreakPick.run_at <= run_at,
        )
        .order_by(StreakPick.run_at, StreakPick.id)
        .all()
    ):
        newest[(r.player_id, r.market)] = r
    return list(newest.values())


def _games(rows: list[StreakPick]) -> list[dict]:
    seen: dict[str, StreakPick] = {}
    for r in rows:
        if r.event_id and r.event_id not in seen:
            seen[r.event_id] = r
    out = []
    for eid, r in seen.items():
        team, opp = _abbr(r.team_id), _abbr(r.opponent_team_id)
        home, away = (team, opp) if r.is_home else (opp, team)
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


def _build_board(
    db: Session,
    game_date: date_type,
    run_at: Optional[datetime],
    tier: Optional[str],
    market: Optional[str],
    side: Optional[str],
    min_price: Optional[int],
) -> dict:
    cfg = load_config()
    rec = _record(db, 30)
    record = {
        "days": 30,
        **{t: rec["tiers"][t] for t in TIERS},
    }
    base = {
        "date": game_date.isoformat(),
        "run_at": None,
        "lines_as_of": None,
        "starters": "projected",
        "position_filter_enabled": cfg.position_filter_enabled,
        "counts": {t: 0 for t in TIERS},
        "markets": list(cfg.markets),
        "games": [],
        "record": record,
        "picks": [],
    }
    if run_at is None:
        return base
    # The run stops re-scoring a prop once its game tips (and carries props that drop off as
    # withdrawn rows), so show each published prop at its newest row across the day's runs:
    # games that started before the latest run keep their picks, today and on past dates.
    run_rows = _newest(db.query(StreakPick), game_date, run_at)
    # Tab badges: counts honour every filter except `tier`, so one tab's response still
    # carries the other tab's count.
    untiered = [
        r
        for r in run_rows
        if (market is None or r.market == market)
        and (side is None or r.side == side)
        and (min_price is None or (r.price is not None and r.price >= min_price))
    ]
    rows = [r for r in untiered if tier in (None, "all") or r.tier == tier]
    ordered = _order_and_rank(rows)
    game_rows = run_rows
    if tier == "all":
        # Player search: every prop the latest run scored, below the published ones. A prop
        # with a published row shows that row, not the run's own unshown re-score.
        have = {(r.player_id, r.market) for r in run_rows}
        below = (
            db.query(StreakPick)
            .filter(
                StreakPick.game_date == game_date,
                StreakPick.run_at == run_at,
                StreakPick.tier == "none",
            )
            .all()
        )
        game_rows = run_rows + below  # the game filter lists the whole slate here
        below = [
            r
            for r in below
            if (r.player_id, r.market) not in have
            and (market is None or r.market == market)
            and (side is None or r.side == side)
            and (min_price is None or (r.price is not None and r.price >= min_price))
        ]
        rows = rows + below
        ordered += [(r, None) for r in sorted(below, key=_sort_key)]
    names = _matchup_names(db, rows)
    base.update(
        run_at=_iso(run_at),
        lines_as_of=_lines_as_of(db, game_date, run_at, cfg.markets),
        counts={
            t: sum(1 for r in untiered if r.tier == t and r.withdrawn_reason is None)
            for t in TIERS
        },
        games=_games(game_rows),
        picks=[_pick_out(r, names, rank) for r, rank in ordered],
    )
    return base


# ---------- card ----------


def _to_game(r: RecentGames) -> scoring.Game:
    return scoring.Game(
        game_id=r.id,
        api_game_id=r.api_game_id,
        game_date=r.game_date,
        season=season_start_year(r.game_date),
        opponent_team_id=r.opponent_team_id,
        team_id=r.team_id,
        is_home=r.home_game,
        days_rest=r.days_rest,
        minutes=r.minutes,
        stats={c: getattr(r, c) for c in STAT_COLUMNS},
        started=r.started,
        position=r.position,
    )


def _result(g: scoring.Game, pick: StreakPick) -> Optional[str]:
    v = scoring.stat_value(g, pick.market)
    return None if v is None else scoring.outcome(v, pick.line, pick.side)


def _ladder_prices(db: Session, pick: StreakPick) -> dict[float, tuple[int, str]]:
    """{line: (price, book)} for the pick's side from the quotes in effect at run_at."""
    if not pick.player_name:
        return {}
    rows = odds_snapshots.quotes_at(
        db,
        pick.game_date,
        odds_market(pick.market),
        pick.player_name,
        _naive_utc(pick.run_at),
    )
    sd = "o" if pick.side == "over" else "u"
    by_line: dict[float, list] = defaultdict(list)
    for r in rows:
        if r.line is not None:
            by_line[float(r.line)].append(r)
    out = {}
    for line, rs in by_line.items():
        own = next(
            (
                r
                for r in rs
                if r.book == pick.book
                and Quote(r.book, r.line, r.over_price, r.under_price).price(sd)
            ),
            None,
        )
        if own:
            out[line] = (
                Quote(own.book, own.line, own.over_price, own.under_price).price(sd),
                own.book,
            )
            continue
        best = best_quote(odds_snapshots.to_quotes(rs), sd)
        if best:
            out[line] = (best.price, best.book)
    return out


def _build_card(db: Session, pick: StreakPick) -> dict:
    cfg = load_config()
    names = _matchup_names(db, [pick])
    # Same row set and ordering as the board (its latest run for the date), from a few columns only.
    same = _newest(
        db.query(
            StreakPick.id,
            StreakPick.player_id,
            StreakPick.market,
            StreakPick.tier,
            StreakPick.rank_score,
            StreakPick.withdrawn_reason,
        ),
        pick.game_date,
        _latest_run(db, pick.game_date) or pick.run_at,
    )
    rank = dict(((r.player_id, r.market), k) for r, k in _order_and_rank(same)).get(
        (pick.player_id, pick.market)
    )

    stored = {f.get("key"): set(f.get("game_ids") or []) for f in pick.filters or []}
    used = set().union(*stored.values()) if stored else set()
    season = season_start_year(pick.game_date)
    q = db.query(RecentGames).filter(
        RecentGames.player_id == pick.player_id,
        RecentGames.game_date < pick.game_date,
    )
    q = q.filter(
        or_(
            RecentGames.game_date >= season_opener(pick.game_date),
            RecentGames.id.in_(used),
        )
        if used
        else RecentGames.game_date >= season_opener(pick.game_date)
    )
    rows = q.order_by(RecentGames.game_date, RecentGames.id).all()
    games = [_to_game(r) for r in rows]

    log = []
    for g in games:
        counted = scoring.is_counted(g, cfg)
        log.append(
            {
                "game_id": g.game_id,
                "date": g.game_date.isoformat(),
                "season": scoring.season_label(g.season),
                "opponent_abbr": _abbr(g.opponent_team_id),
                "is_home": g.is_home,
                "days_rest": g.days_rest,
                "minutes": None if g.minutes is None else round(float(g.minutes), 1),
                "value": _num(scoring.stat_value(g, pick.market)),
                "counted": counted,
                "excluded_reason": None if counted else "under_minutes",
                "result": _result(g, pick),
                "in": {k: g.game_id in stored.get(k, set()) for k in FILTER_KEYS},
            }
        )

    prices = _ladder_prices(db, pick)
    ladder = []
    for rung in scoring.ladder(
        [g for g in games if g.season == season],
        pick.market,
        pick.side,
        pick.line,
        cfg,
        season,
    ):
        price, book = prices.get(float(rung["line"]), (None, None))
        if float(rung["line"]) == float(pick.line) and pick.price is not None:
            price, book = (
                pick.price,
                pick.book,
            )  # the published rung shows what was published
        ladder.append({**rung, "rate": _r3(rung["rate"]), "price": price, "book": book})

    matchup_games = []
    pos = next((f for f in pick.filters or [] if f.get("key") == "position"), None)
    if pos and pos.get("status") not in ("fallback", "off"):
        ids = set(pos.get("game_ids") or [])
        mp = pick.matchup_player_id
        dates = {g.game_date for g in games if g.game_id in ids}
        theirs = (
            [
                _to_game(m)
                for m in db.query(RecentGames).filter(
                    RecentGames.player_id == mp, RecentGames.game_date.in_(dates)
                )
            ]
            if mp is not None and dates
            else []
        )
        for g in games:
            if g.game_id in ids:
                om = next(
                    (m.minutes for m in theirs if same_game_other_side(g, m)), None
                )
                matchup_games.append(
                    {
                        "date": g.game_date.isoformat(),
                        "opponent_abbr": _abbr(g.opponent_team_id),
                        "value": _num(scoring.stat_value(g, pick.market)),
                        "minutes": (
                            None if g.minutes is None else round(float(g.minutes), 1)
                        ),
                        "opponent_player_minutes": (
                            None if om is None else round(float(om), 1)
                        ),
                        "result": _result(g, pick),
                    }
                )
    return {
        "pick": _pick_out(pick, names, rank),
        "game_log": log,
        "ladder": ladder,
        "matchup_games": matchup_games,
    }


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
    date: Optional[date_type] = Query(
        None, description="Game date (default: today, ET)"
    ),
    tier: Optional[Literal["qualified", "near_miss", "all"]] = None,
    market: Optional[str] = None,
    side: Optional[Literal["over", "under"]] = None,
    min_price: Optional[int] = Query(None, description="Keep price >= min_price"),
    db: Session = Depends(get_db),
    _user: dict = Depends(streak_access),
) -> dict:
    game_date = date or eastern_today()
    run_at = _latest_run(db, game_date)
    key = (
        f"nba_streaks:board:{game_date}:{_iso(run_at)}:{eastern_today()}"
        f":{tier}:{market}:{side}:{min_price}"
    )
    return _cached(
        key, lambda: _build_board(db, game_date, run_at, tier, market, side, min_price)
    )


@router.get("/{pick_id}")
def get_card(
    pick_id: int,
    db: Session = Depends(get_db),
    _user: dict = Depends(streak_access),
) -> dict:
    pick = db.get(StreakPick, pick_id)
    if pick is None:
        raise HTTPException(status_code=404, detail="streak_pick_not_found")
    return _build_card(db, pick)
