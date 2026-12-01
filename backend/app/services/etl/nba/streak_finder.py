"""Streak Finder run: candidates -> history -> score -> save -> withdraw -> grade.

``run`` builds today's board (one StreakPick per scored prop, all tiers) and grades earlier days;
``grade`` grades alone. A rules-based filter, not a proven edge: nothing here tunes a threshold.
Never raises into the pipeline (``{"status": "error"}``); off unless NBA_STREAK_FINDER_ENABLED.
"""

from __future__ import annotations

import logging
import statistics
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import or_
from sqlalchemy.orm import load_only

from app.models.predictions_models import (
    OddsLineSnapshot as S,
    PlayerExpectedMinutes,
    PlayerInjuryStatus,
    RecentGames as R,
    StreakPick,
    TeamRoster,
    TodayActivePlayers,
)
from app.services import odds_math
from app.services import odds_snapshots as snaps
from app.services.etl.grading_window import grading_dates
from app.services.etl.nba import _game_context, _positions
from app.services.etl.nba import streak_scoring as sc
from app.services.etl.nba._fanduel_lines import NBA_SPORT
from app.services.etl.nba._season import regular_season_start, season_start_year
from app.services.etl.nba.streak_config import (
    load_config,
    odds_market,
    streak_flag,
)
from app.services.prop_clv import clv_vs_close

logger = logging.getLogger(__name__)

ET = ZoneInfo("America/New_York")
SHOWN = ("qualified", "near_miss")
OUT_STATUSES = ("out", "ir")
STAT_COLS = ("points", "rebounds", "assists", "three_pt_made", "steals", "blocks")
_GAME_COLS = (
    "id",
    "player_id",
    "game_date",
    "api_game_id",
    "opponent_team_id",
    "team_id",
    "home_game",
    "days_rest",
    "minutes",
    "started",
    "position",
) + STAT_COLS


# ----------------------------------------------------------------------------- small helpers


def _utc(dt: datetime) -> datetime:
    """Tz-aware UTC (naive input is taken as UTC)."""
    return (
        dt.replace(tzinfo=timezone.utc)
        if dt.tzinfo is None
        else dt.astimezone(timezone.utc)
    )


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return None if dt is None else dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_player_keys(db) -> dict[str, int]:
    from app.services.fair_price.backtest import load_player_keys

    return load_player_keys(db)[0]


def _game(row) -> sc.Game:
    d = dict(zip(_GAME_COLS, row))
    return sc.Game(
        game_id=d["id"],
        api_game_id=d["api_game_id"],
        game_date=d["game_date"],
        season=season_start_year(d["game_date"]),
        opponent_team_id=d["opponent_team_id"],
        team_id=d["team_id"],
        is_home=d["home_game"],
        days_rest=d["days_rest"],
        minutes=d["minutes"],
        stats={c: d[c] for c in STAT_COLS},
        started=d["started"],
        position=d["position"],
    )


def _columns():
    return [getattr(R, c) for c in _GAME_COLS]


def same_game_other_side(p: sc.Game, m: sc.Game) -> bool:
    """True when ``m`` (another player's row) is the same game as ``p`` with ``m`` on the other
    team. Shared by the run and the backtest. Rows with an api_game_id on both sides match on
    it; real history leaves api_game_id NULL on many rows, so those fall back to the same date
    with the matchup row's opponent being the player's team."""
    if p.api_game_id is not None and m.api_game_id is not None:
        return (
            p.api_game_id == m.api_game_id and m.opponent_team_id != p.opponent_team_id
        )
    return (
        p.game_date == m.game_date
        and p.team_id is not None
        and m.opponent_team_id == p.team_id
    )


def _short_name(name: Optional[str]) -> str:
    parts = (name or "").split()
    return f"{parts[0][0]}. {' '.join(parts[1:])}" if len(parts) > 1 else name or "?"


def _slots(game: sc.Game, position_slots) -> frozenset:
    """Slots the game's (coarse or exact) position text is compatible with; empty = unknown."""
    if not game.position or position_slots is None:
        return frozenset()
    return frozenset(position_slots(game.position))


def _modal(sets: list[frozenset]) -> Optional[frozenset]:
    """The most common compatible-slot set (ties: the alphabetically first)."""
    if not sets:
        return None
    return sorted(Counter(sets).items(), key=lambda kv: (-kv[1], sorted(kv[0])))[0][0]


def matchup_game_ids(
    games,
    opp_by_date,
    *,
    season: int,
    history_seasons: int,
    own_slot: Optional[str],
    position_slots,
) -> frozenset:
    """Ids of ``games`` (the player's rows before tonight) played against the matchup player
    (``opp_by_date``: his rows by date), this season + the last ``history_seasons - 1``.
    Shared by the run and the backtest. The changed-position restriction applies only on
    positive evidence: slot data in this season AND an earlier season whose modal compatible-slot
    sets share no slot (G vs F; G vs SG is the same role) -> keep only games whose position is
    compatible with ``own_slot`` (earlier games with unknown slot drop; this season's unknown
    stay). No slot data, or data in one season only: assume unchanged, keep everything.
    """
    window = [g for g in games if g.season > season - history_seasons]
    theirs = [
        g
        for g in window
        if any(same_game_other_side(g, m) for m in opp_by_date.get(g.game_date, []))
    ]
    this_sets = [
        s for g in window if g.season == season if (s := _slots(g, position_slots))
    ]
    early_sets = [
        s for g in window if g.season < season if (s := _slots(g, position_slots))
    ]
    if this_sets and early_sets and not _modal(this_sets) & _modal(early_sets):
        theirs = [
            g
            for g in theirs
            if own_slot in _slots(g, position_slots)
            or (g.season == season and not _slots(g, position_slots))
        ]
    return frozenset(g.game_id for g in theirs)


# ponytail: fixed recency window; make it config if starters look stale in review.
RECENT_GAMES = 3


def trailing_stats(games, before: date, window: int = 5):
    """(avg minutes, started rate, last ``window`` rows) from rows strictly before ``before``."""
    rows = sorted(
        (g for g in games if g.game_date < before),
        key=lambda g: (g.game_date, g.game_id),
    )[-window:]
    if not rows:
        return 0.0, 0.0, rows
    return (
        sum(g.minutes or 0 for g in rows) / len(rows),
        sum(1 for g in rows if g.started) / len(rows),
        rows,
    )


def stale_history(player_games, team_game_dates, before: date, max_missed: int) -> bool:
    """True when the player's team played ``max_missed`` or more games after his newest row.
    ``player_games``: his ``sc.Game``s; ``team_game_dates``: dates his team played (from other
    players' box rows with his team_id). Only dates strictly before ``before`` count, and only
    rows strictly before it. No rows at all is not 'stale' (callers handle that separately).
    """
    seen = [g.game_date for g in player_games if g.game_date < before]
    if not seen:
        return False
    last = max(seen)
    return sum(1 for d in set(team_game_dates) if last < d < before) >= max_missed


def projected_five_from_history(
    games_by_player, team_id: int, before: date, positions, *, window: int = 5
) -> list[dict]:
    """A team's projected five as of ``before``, from box rows strictly before it. Candidates:
    players whose newest row before ``before`` is for ``team_id``; ranked by trailing-``window``
    average minutes, then started rate, then player_id. ``positions`` is {player_id: roster
    position text} (current, not historical: a known caveat); falls back to the newest row's
    position. Returns the dicts ``_positions.assign_lineup_slots`` takes (minutes / assists /
    rebounds are window totals)."""
    stats = {}
    team_dates = set()
    for pid, games in games_by_player.items():
        avg, rate, rows = trailing_stats(games, before, window)
        if rows and rows[-1].team_id == team_id:
            stats[pid] = (avg, rate, rows)
            team_dates.update(g.game_date for g in rows if g.team_id == team_id)
    # Point-in-time injury proxy: a player who missed the team's last RECENT_GAMES games (hurt,
    # traded, out of the rotation) is not projected to start.
    recent = sorted(team_dates)[-RECENT_GAMES:]
    ranked = [
        (-avg, -rate, pid, rows)
        for pid, (avg, rate, rows) in stats.items()
        if recent and rows[-1].game_date >= recent[0]
    ]
    ranked.sort(key=lambda t: t[:3])
    return [
        {
            "player_id": pid,
            "position": positions.get(pid) or rows[-1].position,
            "minutes": sum(g.minutes or 0 for g in rows),
            "assists": sum(g.stats.get("assists") or 0 for g in rows),
            "rebounds": sum(g.stats.get("rebounds") or 0 for g in rows),
        }
        for _, _, pid, rows in ranked[:5]
    ]


# ----------------------------------------------------------------------------- candidates


class _Cand:
    """One (player, market) with a line today."""

    def __init__(self, key, market, obs, line, fd_row):
        self.key, self.market, self.obs = key, market, obs
        self.line, self.fd_row = line, fd_row
        self.first = obs[0]


def _gap(r) -> float:
    if r.over_price and r.under_price:
        return abs(
            odds_math.american_to_prob(r.over_price)
            - odds_math.american_to_prob(r.under_price)
        )
    return float("inf")


def _offerable(obs):
    skip = odds_math.REFERENCE_ONLY_BOOKS | odds_math.consensus_only_books()
    return [r for r in obs if r.book not in skip and r.line is not None]


def line_of_record(obs, default_book: str):
    """-> (line, the default book's row or None); None line when nothing is offerable."""
    fd = [r for r in obs if r.book == default_book and r.line is not None]
    if fd:
        row = min(fd, key=lambda r: (_gap(r), r.line))
        return row.line, row
    off = _offerable(obs)
    if not off:
        return None, None
    counts = Counter(r.line for r in off)
    top = max(counts.values())
    med = statistics.median(r.line for r in off)
    line = min(
        (ln for ln, n in counts.items() if n == top), key=lambda ln: (abs(ln - med), ln)
    )
    return line, None


def _price_for(row, side: str) -> Optional[int]:
    return row.over_price if side == "over" else row.under_price


def _current_price(c: _Cand, book: Optional[str], side: str) -> Optional[int]:
    """Newest price on the published side at the published book (its current line)."""
    rows = [r for r in c.obs if r.book == book and r.line is not None]
    if not rows:
        return None
    r = min(rows, key=lambda r: (r.line != c.line, _gap(r), r.line))
    return _price_for(r, side) or None


def _book_of_record(c: _Cand, side: str):
    """-> (book, price) of record for the kept side."""
    if c.fd_row is not None:
        return c.fd_row.book, _price_for(c.fd_row, side) or None
    priced = [r for r in _offerable(c.obs) if r.line == c.line and _price_for(r, side)]
    if not priced:
        return None, None
    best = max(
        priced,
        key=lambda r: (
            odds_math.american_to_decimal(_price_for(r, side)),
            tuple(-ord(ch) for ch in r.book),
        ),
    )
    return best.book, _price_for(best, side)


def _candidates(db, today: date, now_naive: datetime, cfg) -> list[_Cand]:
    omarkets = {odds_market(m): m for m in cfg.markets}
    groups = defaultdict(list)
    latest_capture: dict[tuple, datetime] = {}
    for r in db.query(S).filter(
        S.sport == NBA_SPORT,
        S.game_date == today,
        S.market.in_(list(omarkets)),
        S.commence_time > now_naive,
    ):
        groups[(r.player_key, omarkets[r.market])].append(r)
        if r.first_seen_at <= now_naive:
            k = (r.event_id, r.market)
            latest_capture[k] = max(
                latest_capture.get(k, r.last_seen_at), r.last_seen_at
            )
    out = []
    for (key, market), rows in groups.items():
        # record_rows touches last_seen_at on every quote a capture still shows. A prop none of
        # whose quotes was in the newest capture of its event+market is gone (no_line).
        # ponytail: a partial-book capture (one book only) hides props only other books offer.
        k = (rows[0].event_id, rows[0].market)
        if (
            k in latest_capture
            and max(r.last_seen_at for r in rows) < latest_capture[k]
        ):
            continue
        obs = snaps.rows_at(rows, now_naive)
        line, fd_row = line_of_record(obs, cfg.default_book) if obs else (None, None)
        if line is not None:
            out.append(_Cand(key, market, obs, line, fd_row))
    return out


# ----------------------------------------------------------------------------- run


BEAT_KEY = "nba-streak-finder"


def _admin_disabled(db) -> bool:
    """True when the admin 'disable' override row for the beat entry exists and is off. The task
    also runs inside NBA_PHASES / NBA_PREGAME_PHASES, so the switch is checked here, not in beat.
    """
    from app.models.database_models import PipelineSchedule

    try:
        row = db.query(PipelineSchedule).filter_by(beat_key=BEAT_KEY).one_or_none()
    except Exception:  # no table (fresh/test db): no override
        db.rollback()
        return False
    return row is not None and not row.enabled


def run(now: Optional[datetime] = None, *, grade: bool = True, db=None) -> dict:
    """Build today's board. ``now`` defaults to the current time; ``db`` injects a session.

    Disabled by NBA_STREAK_FINDER_ENABLED=off (does nothing) or by the admin schedule override
    (builds no board but still grades published picks). A second run in the same minute is
    ``{"status": "skipped"}`` and writes nothing."""
    if streak_flag() == "off":
        return {"status": "disabled"}
    t0 = time.monotonic()
    own = db is None
    try:
        if own:
            from app.core.database import SessionLocal

            db = SessionLocal()
        now_utc = _utc(now or datetime.now(timezone.utc))
        today = now_utc.astimezone(ET).date()
        out = {
            "status": "ok",
            "game_date": today.isoformat(),
            "candidates": 0,
            "unmatched_names": 0,
            "dropped_inactive": 0,
            "stale_history": 0,
            "scored": 0,
            "qualified": 0,
            "near_miss": 0,
            "withdrawn": 0,
            "graded": 0,
            "lines_as_of": None,
        }
        run_at = now_utc.replace(second=0, microsecond=0)
        disabled = _admin_disabled(db)
        if not disabled and (
            db.query(StreakPick.id)
            .filter(StreakPick.game_date == today, StreakPick.run_at == run_at)
            .first()
        ):
            return {"status": "skipped"}
        if grade:
            try:
                out["graded"] = _grade(db, today)["graded"]
            except Exception as e:  # grading must not stop the board
                db.rollback()
                logger.exception("streak grading failed")
                out["grade_error"] = f"{type(e).__name__}: {e}"
        if disabled:
            return {"status": "disabled", "graded": out["graded"], "reason": "admin"}
        _build(db, now_utc, today, load_config(), out)
        out["runtime_s"] = round(time.monotonic() - t0, 2)
        return out
    except Exception as e:
        logger.exception("streak finder failed")
        try:
            db.rollback()
        except Exception:  # pragma: no cover
            pass
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}
    finally:
        if own and db is not None:
            db.close()


def _build(db, now_utc: datetime, today: date, cfg, out: dict) -> None:
    run_at = now_utc.replace(second=0, microsecond=0)
    now_naive = now_utc.replace(tzinfo=None)
    season = season_start_year(today)
    hist_start = regular_season_start(season - (cfg.history_seasons - 1))
    positions = _positions
    try:
        _game_context.fill_game_context(db, since=hist_start)
    except Exception:
        db.rollback()
        logger.exception("streak finder: fill_game_context failed; continuing")

    cands = _candidates(db, today, now_naive, cfg)
    out["candidates"] = len(cands)
    out["lines_as_of"] = _iso(
        max((r.last_seen_at for c in cands for r in c.obs), default=None)
    )

    keys = _load_player_keys(db)
    unmatched = sorted({c.key for c in cands if c.key not in keys})
    out["unmatched_names"] = len(unmatched)
    if unmatched:
        logger.info("streak finder: unmatched player names: %s", unmatched)
    cands = [c for c in cands if c.key in keys]

    actives = {
        a.player_id: a
        for a in db.query(TodayActivePlayers).filter(
            TodayActivePlayers.game_date == today
        )
    }
    if not actives:
        logger.warning(
            "streak finder: no active players for %s; board not built", today
        )
        out["note"] = "no_active_players"
        return
    inj = {i.player_id: i for i in db.query(PlayerInjuryStatus)}

    def inactive(pid: int) -> bool:
        i = inj.get(pid)
        return pid not in actives or (i is not None and i.status in OUT_STATUSES)

    pid_of = {c.key: keys[c.key] for c in cands}
    lines_now = {(pid_of[c.key], c.market): c.line for c in cands}
    live = []
    dropped = set()
    for c in cands:
        if inactive(pid_of[c.key]):
            dropped.add(pid_of[c.key])
        else:
            live.append(c)
    out["dropped_inactive"] = len(dropped)

    # ---- history: one query for the candidates, one for this season's starters, then memory
    ids = sorted({pid_of[c.key] for c in live} | set(actives))
    hist: dict[int, list[sc.Game]] = defaultdict(list)
    team_dates: dict[int, set] = defaultdict(set)  # current season only (stale guard)
    season_start = regular_season_start(season)
    for row in (
        db.query(*_columns())
        .filter(R.player_id.in_(ids), R.game_date >= hist_start, R.game_date < today)
        .order_by(R.game_date, R.id)
    ):
        g = _game(row)
        hist[row[1]].append(g)
        if g.team_id is not None and g.game_date >= season_start:
            team_dates[g.team_id].add(g.game_date)
    # Opposing fives come from every starter row of the season, not only today's players, so
    # position_all counts every past opponent whose five is known.
    starters_idx: dict[tuple, list] = defaultdict(list)
    for pid, d, tid, pos, mins, ast, reb in db.query(
        R.player_id,
        R.game_date,
        R.team_id,
        R.position,
        R.minutes,
        R.assists,
        R.rebounds,
    ).filter(
        R.started.is_(True),
        R.team_id.isnot(None),
        R.game_date >= season_start,
        R.game_date < today,
    ):
        starters_idx[(d, tid)].append((pid, pos, mins, ast, reb))

    pos_text = {pid: a.position for pid, a in actives.items()}
    roster_ids = set(ids) | {x[0] for st in starters_idx.values() for x in st}
    for r in db.query(TeamRoster).filter(TeamRoster.player_id.in_(roster_ids)):
        if not pos_text.get(r.player_id) and r.position:
            pos_text[r.player_id] = r.position
    expected = {e.player_id: e for e in db.query(PlayerExpectedMinutes)}
    by_team = defaultdict(list)
    for a in actives.values():
        by_team[a.team_id].append(a)

    overrides = {int(k): v for k, v in cfg.position_overrides.items()}

    def totals(pid: int) -> dict:
        gs = [g for g in hist.get(pid, []) if sc.is_counted(g, cfg)]
        this = [g for g in gs if g.season == season] or gs
        return {
            "minutes": sum(g.minutes for g in this),
            "assists": sum(g.stats.get("assists") or 0 for g in this),
            "rebounds": sum(g.stats.get("rebounds") or 0 for g in this),
        }

    team_cache: dict[int, tuple[list[int], dict[int, str]]] = {}

    def team_five(team_id: int):
        if team_id not in team_cache:
            avail = [a for a in by_team[team_id] if not _out(inj, a.player_id)]

            def rank(a):
                e = expected.get(a.player_id)
                em = e.expected_minutes_today if e else None
                avg, rate, _ = trailing_stats(hist.get(a.player_id, []), today)
                if (
                    em is None
                ):  # fallback: trailing average, same scale as expected minutes
                    em = avg if hist.get(a.player_id) else -1
                return (
                    -em,
                    0 if (e and e.is_starter) else 1,
                    -((e.avg_minutes_5 if e else None) or 0),
                    -rate,
                    a.player_id,
                )

            five = [a.player_id for a in sorted(avail, key=rank)[:5]]
            slots = {}
            if five:
                slots = positions.assign_lineup_slots(
                    [
                        {"player_id": p, "position": pos_text.get(p), **totals(p)}
                        for p in five
                    ],
                    overrides,
                )
            team_cache[team_id] = (five, slots)
        return team_cache[team_id]

    opp_cache: dict[tuple, dict[int, str]] = {}

    def opposing_slots(game_date: date, team_id: int) -> Optional[dict[int, str]]:
        key = (game_date, team_id)
        if key not in opp_cache:
            st = starters_idx.get(key, [])
            opp_cache[key] = (
                positions.assign_lineup_slots(
                    [
                        {
                            "player_id": pid,
                            "position": pos or pos_text.get(pid),
                            "minutes": mins,
                            "assists": ast,
                            "rebounds": reb,
                        }
                        for pid, pos, mins, ast, reb in st
                    ],
                    overrides,
                )
                if len(st) == 5
                else None
            )
        return opp_cache[key]

    date_idx: dict[int, dict[date, list[sc.Game]]] = {}

    def games_by_date(pid: int):
        if pid not in date_idx:
            d = defaultdict(list)
            for g in hist.get(pid, []):
                d[g.game_date].append(g)
            date_idx[pid] = d
        return date_idx[pid]

    tonight_cache: dict[int, Optional[tuple]] = {}

    def tonight_for(pid: int, home_team: Optional[str]):
        if pid in tonight_cache:
            return tonight_cache[pid]
        a = actives[pid]
        games = hist.get(pid, [])
        is_home = a.is_home_game
        if is_home is None and home_team and a.team_name:
            is_home = home_team.strip().lower() == a.team_name.strip().lower()
        if is_home is None:
            tonight_cache[pid] = None
            return None
        this = [g for g in games if g.season == season]
        days_rest = (today - max(g.game_date for g in this)).days if this else None

        own_five, own_slots = team_five(a.team_id)
        pos = pos_text.get(pid)
        own_slot = own_slots.get(pid) if pid in own_five else None
        if own_slot is None:
            ps = positions.position_slots(pos)
            own_slot = ps[0] if ps else None

        matchup_pid = matchup_ids = note = None
        if own_slot is not None:
            opp_five, opp_slots = team_five(a.opponent_team_id)
            matchup_pid = next((p for p, s in opp_slots.items() if s == own_slot), None)
        if matchup_pid is not None:
            matchup_ids = matchup_game_ids(
                games,
                games_by_date(matchup_pid),
                season=season,
                history_seasons=cfg.history_seasons,
                own_slot=own_slot,
                position_slots=positions.position_slots,
            )
            note = f"vs {_short_name(actives[matchup_pid].player_name)}"

        all_ids = None
        if own_slot is not None:
            all_ids = frozenset(
                g.game_id
                for g in this
                if own_slot
                in (opposing_slots(g.game_date, g.opponent_team_id) or {}).values()
            )
        t = sc.Tonight(
            game_date=today,
            season=season,
            is_home=bool(is_home),
            days_rest=days_rest,
            opponent_team_id=a.opponent_team_id,
            matchup_game_ids=matchup_ids,
            matchup_note=note,
            position_all_game_ids=all_ids,
            position_all_slot=own_slot or "?",
        )
        tonight_cache[pid] = (t, matchup_pid)
        return tonight_cache[pid]

    # ---- score
    rows: list[dict] = []
    stale: dict[int, str] = {}
    for c in live:
        pid = pid_of[c.key]
        if pid in stale:
            continue
        games = hist.get(pid, [])
        if games and stale_history(
            games,
            team_dates.get(
                max(games, key=lambda g: (g.game_date, g.game_id)).team_id, ()
            ),
            today,
            cfg.max_missed_team_games,
        ):
            stale[pid] = c.first.player_name or actives[pid].player_name
            continue
        tn = tonight_for(pid, c.first.home_team)
        if tn is None:
            logger.info("streak finder: venue unknown for player %s; skipped", pid)
            continue
        tonight, matchup_pid = tn
        res = sc.score_prop(hist.get(pid, []), c.market, c.line, None, tonight, cfg)
        side = res["side"]
        book, price = _book_of_record(c, side)
        if price:
            imp = round(odds_math.american_to_prob(price), 4)
            edge = res["min_rate"] - imp
            res.update(
                implied_prob=imp,
                edge=edge,
                rank_score=sc.rank_score(res["min_rate"], edge, res["total_games"]),
            )
        best = odds_math.best_quote(
            [
                odds_math.Quote(r.book, r.line, r.over_price, r.under_price)
                for r in c.obs
                if r.line == c.line
            ],
            "o" if side == "over" else "u",
        )
        tier, reason, flt = res["tier"], res["near_miss_reason"], res["filters"]
        if not price and tier in SHOWN:
            # A5: nothing to bet or rank on edge at the book of record -> scored, never published
            tier, reason = "none", None
        if tier == "none":
            flt = _slim(flt)
        i = inj.get(pid)
        extra = []
        if i is not None and i.status in ("questionable", "doubtful"):
            extra.append(i.status)
        if i is not None and "restriction" in (i.injury_type or "").lower():
            extra.append("minutes_restriction")
        a = actives[pid]
        rows.append(
            dict(
                game_date=today,
                run_at=run_at,
                player_id=pid,
                player_name=c.first.player_name or a.player_name,
                team_id=a.team_id,
                opponent_team_id=a.opponent_team_id,
                is_home=tonight.is_home,
                event_id=c.first.event_id,
                commence_time=c.first.commence_time,
                market=c.market,
                side=side,
                line=c.line,
                price=price,
                book=book,
                best_price=best.price if best else None,
                best_book=best.book if best else None,
                current_line=c.line,
                current_price=price,
                tier=tier,
                near_miss_reason=reason,
                filters=flt,
                warnings=extra + res["warnings"],
                matchup_player_id=matchup_pid,
                matchup_source="projected" if matchup_pid is not None else None,
                min_rate=res["min_rate"],
                implied_prob=res["implied_prob"],
                edge=res["edge"],
                rank_score=res["rank_score"],
                total_games=res["total_games"],
                withdrawn_reason=None,
                config_version=cfg.config_version,
            )
        )
    out["stale_history"] = len(stale)
    if stale:
        logger.warning(
            "streak finder: %d players skipped, box history stale (ETL gap?): %s",
            len(stale),
            sorted(stale.values()),
        )
    out["scored"] = len(rows)

    # ---- published line is sticky: a prop first shown today keeps its side/line/price/tier all day.
    # Each run re-scores at the current line; it stays live (a copy of the published row) while
    # that still shows on the same side, else a withdrawn copy is carried with the reason.
    now_rows = {(r["player_id"], r["market"]): r for r in rows}
    cand_by = {(pid_of[c.key], c.market): c for c in cands}
    earlier = {}
    for p in (
        db.query(StreakPick)
        .filter(
            StreakPick.game_date == today,
            StreakPick.run_at < run_at,
            StreakPick.tier.in_(SHOWN),
        )
        .order_by(StreakPick.run_at, StreakPick.id)
    ):
        if p.withdrawn_reason is None:
            earlier.setdefault(
                (p.player_id, p.market), p
            )  # the first live row = as published
    cols = [c.name for c in StreakPick.__table__.columns if c.name != "id"]
    reset = (
        "closing_line",
        "closing_price",
        "line_clv",
        "prob_clv",
        "actual_value",
        "result",
        "graded_at",
    )
    carried, sticky, replaced = [], [], set()
    for key, p in earlier.items():
        if p.commence_time is not None and p.commence_time <= now_naive:
            continue  # game started
        cur = now_rows.get(key)
        c = cand_by.get(key)
        line_now = lines_now.get(key)
        gone = inactive(p.player_id)
        shown = cur is not None and cur["tier"] in SHOWN
        flipped = shown and cur["side"] != p.side
        row = {c_: getattr(p, c_) for c_ in cols}
        row.update({c_: None for c_ in reset})
        row.update(
            run_at=run_at,
            current_line=line_now,
            current_price=(
                None if c is None or gone else _current_price(c, p.book, p.side)
            ),
        )
        if cur is not None:
            row["warnings"] = cur[
                "warnings"
            ]  # warnings track today's injury report, nothing else
        if shown and not flipped:
            row["withdrawn_reason"] = None
            sticky.append(row)
            if cur["line"] == p.line:
                replaced.add(key)  # identical to the published row: no second copy
        else:
            if gone:
                reason = "ruled_out"
            elif line_now is None:
                reason = "no_line"
            elif p.player_id in stale:
                reason = "stale_history"
            elif flipped:
                reason = "no_longer_qualifies"  # the published side is gone
            elif p.line is None or abs(line_now - p.line) > 1e-9:
                reason = "line_moved"
            else:
                reason = "no_longer_qualifies"
            row["withdrawn_reason"] = reason
            carried.append(row)
        if cur is not None and key not in replaced and cur["tier"] in SHOWN:
            # the run's own re-score stays for backtesting, but only the published row is shown
            cur.update(
                tier="none", near_miss_reason=None, filters=_slim(cur["filters"])
            )
    out["withdrawn"] = len(carried)

    # Carried/sticky rows go in with this run's own scored rows (tier none when a published row
    # exists, so the API and record only ever see the published one); the key includes tier.
    final = carried + sticky + [r for k, r in now_rows.items() if k not in replaced]
    out["qualified"] = sum(
        r["tier"] == "qualified" and r["withdrawn_reason"] is None for r in final
    )
    out["near_miss"] = sum(
        r["tier"] == "near_miss" and r["withdrawn_reason"] is None for r in final
    )
    db.bulk_insert_mappings(StreakPick, final)
    # Only the newest run of a date keeps its unshown 'none' rows (earlier ones are dead weight).
    db.query(StreakPick).filter(
        StreakPick.game_date == today,
        StreakPick.run_at < run_at,
        StreakPick.tier == "none",
    ).delete(synchronize_session=False)
    db.commit()


def _slim(filters: list[dict]) -> list[dict]:
    """Filter summaries without the per-game ids (what an unshown ``none`` row stores)."""
    return [{k: v for k, v in f.items() if k != "game_ids"} for f in filters]


def _out(inj: dict, pid: int) -> bool:
    i = inj.get(pid)
    return i is not None and i.status in OUT_STATUSES


# ----------------------------------------------------------------------------- grading


_GRADE_COLS = (
    "id", "game_date", "player_id", "player_name", "team_id", "api_game_id", "opponent_team_id",
    "market",
    "side", "line", "price", "book", "result", "actual_value", "graded_at", "closing_line",
    "closing_price", "line_clv", "prob_clv",
)  # fmt: skip


def _pick_row(p, rows: list):
    """The player-date box row for the pick's game: api_game_id when both sides know it, else the
    row with the most minutes (a 0-minute stub beside the real row must not void the pick).
    """
    if p.api_game_id is not None:
        same = [r for r in rows if r[_GAME_COLS.index("api_game_id")] == p.api_game_id]
        rows = same or rows
    return max(rows, key=lambda r: r[_GAME_COLS.index("minutes")] or 0, default=None)


def _grade(db, today: date) -> dict:
    """Grade ungraded picks in the window, and re-check voids inside it (a late box row wins).

    A pick is void only when its own game has box rows (a row for either team) and the player has
    none, or he has a row with no minutes (the book voids a DNP). With no rows for the game yet it
    stays pending; on the last day of the window it is voided if the day has any box rows.
    """
    dates = grading_dates("nba", today=today)
    picks = (
        db.query(
            StreakPick
        )  # load_only: never the filters/warnings JSON of unshown rows
        .options(load_only(*(getattr(StreakPick, c) for c in _GRADE_COLS)))
        .filter(
            or_(StreakPick.result.is_(None), StreakPick.result == "void"),
            StreakPick.game_date.in_(dates),
        )
        .all()
    )
    res = {"graded": 0, "void": 0, "pending": 0}
    if not picks:
        return res
    box: dict[tuple, list] = defaultdict(list)
    teams_on: dict[date, set] = defaultdict(
        set
    )  # teams that appear in a day's box rows
    for row in db.query(*_columns()).filter(R.game_date.in_(dates)).order_by(R.id):
        box[(row[1], row[2])].append(row)
        teams_on[row[2]].update(t for t in (row[5], row[4]) if t is not None)
    closes: dict[tuple, dict] = {}
    now = datetime.now(timezone.utc)
    for p in picks:
        mine = box.get((p.player_id, p.game_date), [])
        row = _pick_row(p, mine)
        if row is not None and not row[_GAME_COLS.index("minutes")]:
            row = None  # a 0-minute row is a did-not-play: the book voids the prop
            dnp = True
        else:
            dnp = False
        if row is None:
            if p.result == "void":
                continue  # already void; nothing new arrived
            game_teams = {p.team_id, p.opponent_team_id} - {None}
            game_has_box = bool(game_teams & teams_on.get(p.game_date, set()))
            last_day = p.game_date == dates[0]
            if dnp or game_has_box or (last_day and p.game_date in teams_on):
                p.result, p.graded_at = "void", now
                res["void"] += 1
                res["graded"] += 1
            else:
                res[
                    "pending"
                ] += 1  # the box ETL may be late: wait for the window to close
            continue
        value = sc.stat_value(_game(row), p.market)
        if value is None or p.line is None:
            res["pending"] += 1
            continue
        p.actual_value = value
        p.result = sc.outcome(
            value, p.line, p.side
        )  # minutes under the cutoff still grade
        p.graded_at = now
        res["graded"] += 1
        _closing(db, p, closes)
    db.commit()
    return res


def _closing(db, p: StreakPick, closes: dict) -> None:
    if not p.player_name:
        return
    om = odds_market(p.market)
    if (p.game_date, om) not in closes:
        by_key = defaultdict(list)
        for (_d, _m, key, _e), rows in snaps.closing_index(
            db, p.game_date, p.game_date, [om]
        ).items():
            by_key[key].extend(rows)
        closes[(p.game_date, om)] = by_key
    rows = closes[(p.game_date, om)].get(snaps.player_key(p.player_name), [])
    c = clv_vs_close(
        "o" if p.side == "over" else "u", p.line, p.price, p.book, rows, om
    )
    if c is not None:
        p.closing_line, p.closing_price = c["line"], c["price"]
        p.line_clv, p.prob_clv = c["line_clv"], c["prob_clv"]


def grade(db=None, today: Optional[date] = None) -> dict:
    """Grade every ungraded StreakPick in the grading window (idempotent)."""
    own = db is None
    if own:
        from app.core.database import SessionLocal

        db = SessionLocal()
    try:
        return _grade(db, today or datetime.now(ET).date())
    except Exception:
        db.rollback()
        raise
    finally:
        if own:
            db.close()
