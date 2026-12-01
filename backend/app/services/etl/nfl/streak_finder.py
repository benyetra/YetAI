"""NFL Streak Finder run: candidates -> history -> score -> save -> withdraw -> grade.

``run`` builds the open slate week's board (one NFLStreakPick per scored prop, all tiers) and
grades earlier weeks; ``grade`` grades alone. A rules-based filter, not a proven edge: nothing
here tunes a threshold. Never raises into the pipeline (``{"status": "error"}``); off unless
NFL_STREAK_FINDER_ENABLED. Mirrors etl/nba/streak_finder.py on the shared ``streaks`` core;
the in-season gate belongs to the wiring task, not here.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import or_
from sqlalchemy.orm import load_only

from app.models.predictions_models import (
    NFLPlayerGame as P,
    NFLStreakPick,
    OddsLineSnapshot as S,
)
from app.services import odds_math, odds_snapshots as snaps
from app.services.etl.grading_window import grading_dates
from app.services.etl.nfl import defense_tiers as dt, streak_scoring as sc
from app.services.etl.nfl.nfl_common import get_current_nfl_week, get_nfl_season
from app.services.etl.nfl.player_names import player_name_key
from app.services.etl.nfl.streak_config import load_config, streak_flag
from app.services.etl.nfl.streak_markets import (
    NFL_SPORT,
    STREAK_MARKETS,
    odds_market,
    position_group,
)
from app.services.etl.nfl.team_names import team_name_to_abbr
from app.services.prop_clv import clv_vs_close
from app.services.streaks import core, lines as ln, publish as pub
from app.services.streaks.api_common import iso as _iso, utc as _utc

logger = logging.getLogger(__name__)

ET = ZoneInfo("America/New_York")
SHOWN = pub.SHOWN
BEAT_KEY = "nfl-streak-finder"
GRADING_DAYS = 21  # decision 8: games are weekly, so the window is 21 days, not NBA's 3
INJURY_TIMEOUT_S = (
    15  # nflverse injuries must not stall the run; past this we fall back
)
NO_SCHEDULE_HORIZON_DAYS = 8  # schedule down: events kicking off within this many days
_HIST_COLS = (
    "id", "player_id", "player_name", "position", "season", "week", "season_type", "game_date",
    "team", "opponent", "is_home", "days_rest", "attempts", "completions", "passing_yards",
    "passing_tds", "interceptions", "carries", "rushing_yards", "rushing_tds", "targets",
    "receptions", "receiving_yards", "receiving_tds", "offense_pct", "headshot_url",
)  # fmt: skip


def _abbr(team: Optional[str]) -> Optional[str]:
    """nflverse and the Odds API disagree on a few abbreviations (LA/LAR, WSH/WAS): one spelling."""
    return team_name_to_abbr(team) or team if team else team


def _game(row) -> sc.Game:
    g = sc.Game.from_row(row)
    return replace(g, team=_abbr(g.team), opponent=_abbr(g.opponent))


# ----------------------------------------------------------------------------- slate


def _load_schedule(season: int):
    """nflverse schedule rows, or None when down (the module attribute so tests can patch it)."""
    from app.services.etl.nfl import recv_yds_usage

    try:
        return recv_yds_usage.load_schedule_rows(season)
    except Exception:
        logger.exception("streak finder: schedule load failed")
        return None


def _slate(season: int, now_utc: datetime):
    """-> (week, {frozenset({home, away}): {home: rest, away: rest}} | None).
    The week is the open slate week; None for the game map means the schedule is unavailable
    (the week then comes from the calendar)."""
    from app.services.etl.nfl import recv_yds_usage

    cur = get_current_nfl_week(season)
    rows = _load_schedule(season)
    if not rows:
        return cur, None
    try:
        week = recv_yds_usage.open_slate_week(rows, week=cur, now=now_utc)
    except Exception:
        logger.exception("streak finder: open_slate_week failed")
        return cur, None
    games = {}
    for g in rows:
        try:
            if int(g.get("week") or 0) != week:
                continue
        except (TypeError, ValueError):
            continue
        home, away = _abbr(g.get("home_team")), _abbr(g.get("away_team"))
        if home and away:
            games[frozenset((home, away))] = {
                home: g.get("home_rest"),
                away: g.get("away_rest"),
                "neutral": g.get("location")
                == "Neutral",  # lowercase key, never a team
            }
    return week, games


# ----------------------------------------------------------------------------- candidates


class _Cand:
    """One (event, player name, market) with a line (or a Yes price) now."""

    def __init__(self, key, market, obs, line, fd_row, teams):
        self.key, self.market, self.obs = key, market, obs
        self.line, self.fd_row, self.teams = line, fd_row, teams
        self.first = obs[0]


def _td_price(obs, default_book: str):
    """Anytime TD has no line: (book, Yes price) = the default book's Yes else the best offerable
    Yes; and the best offerable Yes (book, price) for the 'best price' column."""
    skip = odds_math.REFERENCE_ONLY_BOOKS | odds_math.consensus_only_books()
    yes = [r for r in obs if r.over_price and r.book not in skip]
    best = max(
        yes,
        key=lambda r: (
            odds_math.american_to_decimal(r.over_price),
            tuple(-ord(ch) for ch in r.book),
        ),
        default=None,
    )
    fd = next((r for r in obs if r.book == default_book and r.over_price), None)
    chosen = fd or best
    return (
        (chosen.book, chosen.over_price) if chosen else (None, None),
        (best.book, best.over_price) if best else (None, None),
    )


def _candidates(db, now_naive: datetime, cfg, week_games):
    """Newest observations per (event, player, market) for games still to kick off. With a
    schedule, only events of the open week; without, events within NO_SCHEDULE_HORIZON_DAYS.
    """
    omarkets = {odds_market(m): m for m in cfg.markets}
    q = db.query(S).filter(
        S.sport == NFL_SPORT,
        S.market.in_(list(omarkets)),
        S.commence_time > now_naive,
    )
    if week_games is None:
        q = q.filter(
            S.commence_time <= now_naive + timedelta(days=NO_SCHEDULE_HORIZON_DAYS)
        )
    groups = defaultdict(list)
    latest_capture: dict[tuple, datetime] = {}
    for r in q:
        teams = (_abbr(r.home_team), _abbr(r.away_team))
        if week_games is not None and frozenset(teams) not in week_games:
            continue
        groups[(r.event_id, r.player_key, omarkets[r.market])].append(r)
        if r.first_seen_at <= now_naive:
            k = (r.event_id, r.market)
            latest_capture[k] = max(
                latest_capture.get(k, r.last_seen_at), r.last_seen_at
            )
    out = []
    for (event_id, key, market), rows in groups.items():
        # A prop none of whose quotes was in the newest capture of its event+market is gone.
        # ponytail: a partial-book capture (one book only) hides props only other books offer.
        k = (event_id, rows[0].market)
        if (
            k in latest_capture
            and max(r.last_seen_at for r in rows) < latest_capture[k]
        ):
            continue
        obs = snaps.rows_at(rows, now_naive)
        if not obs:
            continue
        teams = (_abbr(obs[0].home_team), _abbr(obs[0].away_team))
        if STREAK_MARKETS[market]["fixed_line"] is not None:
            line, fd_row = STREAK_MARKETS[market]["fixed_line"], None
        else:
            line, fd_row = ln.line_of_record(obs, cfg.default_book)
            if line is None:
                continue
        out.append(_Cand((event_id, key), market, obs, line, fd_row, teams))
    return out


# ----------------------------------------------------------------------------- availability


def _load_injuries(season: int, week: int) -> dict[str, str]:
    """{gsis id: status} from nflverse. Empty = unavailable (an in-season empty report is not
    believable) -> the caller falls back. Runs in a worker thread (see _injuries)."""
    from app.services.etl.nfl import anytime_td_availability as av

    # Only the open week's report counts: nflverse lists a player just in the weeks he is on it,
    # so an older 'Out' with no later entry means he is healthy again.
    recs = [r for r in av.load_injury_records(season) or [] if _week_of(r) == week]
    return av.latest_injury_status_by_player(recs, week=week) if recs else {}


def _week_of(rec) -> Optional[int]:
    try:
        return int(float(rec.get("week")))
    except (TypeError, ValueError):
        return None


def _injuries(season: int, week: int):
    """-> (statuses | None, ok). One load per run, bounded by INJURY_TIMEOUT_S, never raises."""
    ex = ThreadPoolExecutor(max_workers=1)
    try:
        got = ex.submit(_load_injuries, season, week).result(timeout=INJURY_TIMEOUT_S)
        return got, bool(got)
    except FutureTimeout:
        logger.warning("streak finder: injuries load timed out")
    except Exception:
        logger.exception("streak finder: injuries load failed")
    finally:
        ex.shutdown(wait=False)  # never block the run on a hung download
    return {}, False


def _sleeper_injuries(db, by_name: dict) -> dict[str, str]:
    """Fallback: {gsis id: status} from sleeper_players.injury_status, matched by name key + team
    (only when exactly one table player has that key on that team)."""
    from app.models.database_models import SleeperPlayer as SP

    out = {}
    try:
        for r in db.query(SP.full_name, SP.team, SP.injury_status).filter(
            SP.injury_status.isnot(None)
        ):
            ids = by_name.get((_abbr(r.team), player_name_key(r.full_name)), ())
            if len(ids) == 1:
                out[next(iter(ids))] = r.injury_status
    except Exception:
        db.rollback()
        logger.exception("streak finder: sleeper injury fallback failed")
    return out


def _unavailable(status: Optional[str]) -> bool:
    from app.services.etl.nfl import anytime_td_availability as av

    return av.is_unavailable_status(status)


def _questionable(status: Optional[str]) -> bool:
    from app.services.etl.nfl import anytime_td_availability as av

    return status is not None and av.normalize_injury_status(status) == "Questionable"


# ----------------------------------------------------------------------------- run


def _admin_disabled(db) -> bool:
    """True when the admin 'disable' override row for the beat entry exists and is off."""
    from app.models.database_models import PipelineSchedule

    try:
        row = db.query(PipelineSchedule).filter_by(beat_key=BEAT_KEY).one_or_none()
    except Exception:  # no table (fresh/test db): no override
        db.rollback()
        return False
    return row is not None and not row.enabled


def run(now: Optional[datetime] = None, *, grade: bool = True, db=None) -> dict:
    """Build the open week's board. ``now`` defaults to the current time; ``db`` injects a session.

    Disabled by NFL_STREAK_FINDER_ENABLED=off (does nothing) or by the admin schedule override
    (builds no board but still grades). A second run in the same minute is ``skipped``.
    """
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
        cfg = load_config()
        out = {
            "status": "ok", "season": None, "week": None, "candidates": 0, "unmatched_names": 0,
            "ambiguous_names": 0, "dropped_inactive": 0, "stale_history": 0, "scored": 0,
            "qualified": 0, "near_miss": 0, "withdrawn": 0, "graded": 0, "lines_as_of": None,
            "warnings": [],
        }  # fmt: skip
        run_at = now_utc.replace(second=0, microsecond=0)
        disabled = _admin_disabled(db)
        season = get_nfl_season()
        week = games = None
        if not disabled:
            week, games = _slate(season, now_utc)
            out.update(season=season, week=week)
            if (
                db.query(NFLStreakPick.id)
                .filter(
                    NFLStreakPick.season == season,
                    NFLStreakPick.week == week,
                    NFLStreakPick.run_at == run_at,
                )
                .first()
            ):
                return {"status": "skipped"}
        if grade:
            try:
                out["graded"] = _grade(db, today)["graded"]
            except Exception as e:  # grading must not stop the board
                db.rollback()
                logger.exception("nfl streak grading failed")
                out["grade_error"] = f"{type(e).__name__}: {e}"
        if disabled:
            return {"status": "disabled", "graded": out["graded"], "reason": "admin"}
        if games is None:
            out["warnings"].append("schedule_unavailable")
        _build(db, now_utc, season, week, games, cfg, out)
        out["runtime_s"] = round(time.monotonic() - t0, 2)
        return out
    except Exception as e:
        logger.exception("nfl streak finder failed")
        try:
            db.rollback()
        except Exception:  # pragma: no cover
            pass
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}
    finally:
        if own and db is not None:
            db.close()


def _build(db, now_utc, season, week, games, cfg, out: dict) -> None:
    run_at = now_utc.replace(second=0, microsecond=0)
    now_naive = now_utc.replace(tzinfo=None)

    cands = _candidates(db, now_naive, cfg, games)
    out["candidates"] = len(cands)
    out["lines_as_of"] = _iso(
        max((r.last_seen_at for c in cands for r in c.obs), default=None)
    )

    # ---- history: ONE query of the table (all teams) over this season + the previous two.
    # Players' own games, name matching, the stale guard and the defense tiers all come from it.
    first_season = season - (cfg.history_seasons - 1)
    hist: dict[str, list[sc.Game]] = defaultdict(list)
    allg: list[sc.Game] = []
    newest: dict[str, tuple] = {}  # pid -> (date, id, team, name, position)
    headshot: dict[str, str] = {}
    team_dates: dict[str, set] = defaultdict(set)
    q = (
        db.query(P)
        .options(load_only(*(getattr(P, c) for c in _HIST_COLS)))
        .filter(P.season >= first_season, P.season <= season)
        .order_by(P.game_date, P.id)
    )
    for row in q:
        g = _game(row)
        allg.append(g)
        hist[g.player_id].append(g)
        team_dates[g.team].add(g.game_date)
        newest[g.player_id] = (
            g.game_date,
            g.game_id,
            g.team,
            row.player_name,
            g.position,
        )
        if row.headshot_url:
            headshot[g.player_id] = row.headshot_url
    by_name: dict[tuple, set] = defaultdict(set)
    for pid, (_d, _i, team, name, _pos) in newest.items():
        by_name[(team, player_name_key(name))].add(pid)

    # ---- names -> GSIS, never guessed: exactly one player on the event's two teams
    pid_of: dict[tuple, str] = {}
    unmatched, ambiguous = set(), set()
    for c in cands:
        if None in c.teams:
            unmatched.add(c.key)
            continue
        nk = player_name_key(c.first.player_name)
        ids = {i for t in c.teams for i in by_name.get((t, nk), ())}
        if len(ids) == 1:
            pid_of[c.key] = next(iter(ids))
        elif ids:
            ambiguous.add(c.key)
        else:
            unmatched.add(c.key)
    out["unmatched_names"], out["ambiguous_names"] = len(unmatched), len(ambiguous)
    if unmatched:
        logger.info("nfl streak finder: unmatched names: %s", sorted(unmatched))
    if ambiguous:
        logger.warning("nfl streak finder: ambiguous names: %s", sorted(ambiguous))
    cands = [c for c in cands if c.key in pid_of]

    # ---- availability (decision 7): nflverse once per run, sleeper_players as the fallback
    inj, ok = _injuries(season, week)
    if not ok:
        out["warnings"].append("injuries_unavailable")
        inj = _sleeper_injuries(db, by_name)

    def inactive(pid: str) -> bool:
        return _unavailable(inj.get(pid))

    cand_by = {(pid_of[c.key], c.market): c for c in cands}
    lines_now = {k: c.line for k, c in cand_by.items()}
    live, dropped = [], set()
    for c in cands:
        if inactive(pid_of[c.key]):
            dropped.add(pid_of[c.key])
        else:
            live.append(c)
    out["dropped_inactive"] = len(dropped)

    tiers = dt.build_tiers(allg, cfg, cfg.markets)
    ctx = {"season": season, "week": week}

    def tier_info(market, group, team, wk, szn=season):
        """(rank, value, tier, basis, of) or None."""
        hit = dt.tier_for(tiers, szn, wk, market, group, team, cfg)
        if hit is None:
            return None
        g = group if STREAK_MARKETS[market]["group_by_position"] else None
        if wk < cfg.defense_tier_min_week:
            key = (szn - 1, None, market, g)
        else:  # the same cut tier_for used: newest <= wk (history may be a week behind)
            cut = max(
                k[1]
                for k in tiers
                if k[:1] + k[2:] == (szn, market, g) and k[1] is not None and k[1] <= wk
            )
            key = (szn, cut, market, g)
        return (*hit, len(tiers[key]))

    def rest_for(team: str, event_teams, game_date: date, sched) -> Optional[int]:
        r = (sched or {}).get(team)
        if r is not None:
            return int(r)
        prior = [d for d in team_dates.get(team, ()) if d < game_date]
        return (game_date - max(prior)).days if prior else None

    # ---- score
    rows, stale = [], {}
    for c in live:
        pid = pid_of[c.key]
        if pid in stale:
            continue
        mine = hist.get(pid, [])
        _d, _i, team, _name, pos = newest[pid]
        opp = c.teams[1] if team == c.teams[0] else c.teams[0]
        game_date = c.first.game_date or now_utc.astimezone(ET).date()
        last = max(g.game_date for g in mine)
        if (
            sum(1 for d in team_dates[team] if last < d < game_date)
            >= cfg.max_missed_team_games
        ):
            stale[pid] = c.first.player_name
            continue
        market = c.market
        grp = (
            position_group(pos) if STREAK_MARKETS[market]["group_by_position"] else None
        )
        info = (
            None
            if STREAK_MARKETS[market]["group_by_position"] and grp is None
            else tier_info(market, grp, opp, week)
        )
        defense = note = None
        if info is not None:
            rank, value, tier_name, basis, of = info
            note = dt.defense_note(
                market, grp, opp, tier_name, rank, basis == f"{season - 1} season"
            )
            defense = dt.defense_object(
                market, grp, opp, tier_name, rank, of, value, basis
            )
        sched = games.get(frozenset(c.teams)) if games else None
        wk = sc.Week(
            season=season, week=week, game_date=game_date, is_home=None if (sched or {}).get("neutral") else team == c.teams[0],
            days_rest=rest_for(team, c.teams, game_date, sched), opponent=opp,
            position_group=grp, defense=defense,
            defense_tier=info[2] if info else None, defense_note=note,
        )  # fmt: skip

        def tier_of(g, market=market):
            gg = (
                position_group(g.position)
                if STREAK_MARKETS[market]["group_by_position"]
                else None
            )
            if STREAK_MARKETS[market]["group_by_position"] and gg is None:
                return None
            i = tier_info(market, gg, g.opponent, g.week, g.season)
            return i[2] if i else None

        res = sc.score_prop(mine, market, c.line, None, wk, cfg, tier_of=tier_of)
        side = res["side"]
        if STREAK_MARKETS[market]["fixed_line"] is not None:
            (book, price), (best_book, best_price) = _td_price(c.obs, cfg.default_book)
        else:
            book, price = ln.book_of_record(c.obs, c.line, c.fd_row, side)
            best = ln.best_at_line(c.obs, c.line, side)
            best_book, best_price = (best.book, best.price) if best else (None, None)
        if price:
            imp, edge = core.price_edge(res["min_rate"], price)
            res.update(
                implied_prob=imp,
                edge=edge,
                rank_score=sc.rank_score(res["min_rate"], edge, res["total_games"]),
            )
        tier, reason = res["tier"], res["near_miss_reason"]
        if not price and tier in SHOWN:
            tier, reason = (
                "none",
                None,
            )  # nothing to bet at the book of record: never published
        extra = ["questionable"] if _questionable(inj.get(pid)) else []
        rows.append(
            dict(
                season=season, week=week, game_date=game_date, run_at=run_at, player_id=pid,
                player_name=c.first.player_name or newest[pid][3], position=pos,
                headshot_url=headshot.get(pid), team=team, opponent=opp, is_home=wk.is_home,
                event_id=c.first.event_id, commence_time=c.first.commence_time, market=market,
                side=side, line=c.line, price=price, book=book, best_price=best_price,
                best_book=best_book, current_line=c.line, current_price=price, tier=tier,
                near_miss_reason=reason, filters=res["filters"], warnings=extra + res["warnings"],
                defense=defense, matchup_note=note, matchup_source=None,
                min_rate=res["min_rate"], implied_prob=res["implied_prob"], edge=res["edge"],
                rank_score=res["rank_score"], total_games=res["total_games"],
                withdrawn_reason=None, config_version=cfg.config_version,
            )
        )  # fmt: skip
    out["stale_history"] = len(stale)
    if stale:
        logger.warning(
            "nfl streak finder: %d players skipped, stale history: %s",
            len(stale),
            sorted(stale.values()),
        )
    out["scored"] = len(rows)

    # ---- published line is sticky for the week: a prop first shown this week keeps its
    # side/line/price/tier until its game kicks off (shared logic in streaks.publish).
    now_rows = {(r["player_id"], r["market"]): r for r in rows}
    earlier = {}
    for p in (
        db.query(NFLStreakPick)
        .filter(
            NFLStreakPick.season == season,
            NFLStreakPick.week == week,
            NFLStreakPick.run_at < run_at,
            NFLStreakPick.tier.in_(SHOWN),
        )
        .order_by(NFLStreakPick.run_at, NFLStreakPick.id)
    ):
        if p.withdrawn_reason is None:
            earlier.setdefault(
                (p.player_id, p.market), p
            )  # first live row = as published
    cols = [c.name for c in NFLStreakPick.__table__.columns if c.name != "id"]
    carried, sticky, replaced = pub.carry_published(
        earlier,
        now_rows,
        cols=cols,
        now_naive=now_naive,
        run_at=run_at,
        lines_now=lines_now,
        current_price=lambda key, p: _current_price(cand_by.get(key), p, cfg),
        gone=lambda p: inactive(p.player_id),
        stale_ids=set(stale),
    )
    out["withdrawn"] = len(carried)
    final = pub.final_rows(carried, sticky, now_rows, replaced)
    out["qualified"] = sum(
        r["tier"] == "qualified" and r["withdrawn_reason"] is None for r in final
    )
    out["near_miss"] = sum(
        r["tier"] == "near_miss" and r["withdrawn_reason"] is None for r in final
    )
    db.bulk_insert_mappings(NFLStreakPick, final)
    # Only the newest run of a week keeps its unshown 'none' rows.
    db.query(NFLStreakPick).filter(
        NFLStreakPick.season == season,
        NFLStreakPick.week == week,
        NFLStreakPick.run_at < run_at,
        NFLStreakPick.tier == "none",
    ).delete(synchronize_session=False)
    db.commit()


def _current_price(cand, p, cfg) -> Optional[int]:
    """Newest price on the published side at the published book (None if not offered now)."""
    if cand is None:
        return None
    if (
        STREAK_MARKETS[cand.market]["fixed_line"] is not None
    ):  # anytime TD: Yes at that book
        r = next((r for r in cand.obs if r.book == p.book and r.over_price), None)
        return r.over_price if r else None
    return ln.current_price(cand.obs, cand.line, p.book, p.side)


# ----------------------------------------------------------------------------- grading

_GRADE_COLS = (
    "id", "season", "week", "game_date", "player_id", "player_name", "team", "opponent", "event_id",
    "market", "side", "line", "price", "book", "result", "actual_value", "graded_at",
    "closing_line", "closing_price", "line_clv", "prob_clv",
)  # fmt: skip


def _grade(db, today: date) -> dict:
    """Grade ungraded picks in the 21-day window and re-check voids inside it (a late row wins).

    hit/miss/push at the row's own line and side from pred_nfl_player_games (player + season +
    week). void = the pick's game has rows (any row with team in {team, opponent} that week) and
    the player has none. Otherwise pending (the stats ETL may be late)."""
    dates = grading_dates("nfl", today=today, default=GRADING_DAYS)
    picks = (
        db.query(NFLStreakPick)
        .options(load_only(*(getattr(NFLStreakPick, c) for c in _GRADE_COLS)))
        .filter(
            or_(NFLStreakPick.result.is_(None), NFLStreakPick.result == "void"),
            NFLStreakPick.game_date.in_(dates),
        )
        .all()
    )
    res = {"graded": 0, "void": 0, "pending": 0}
    if not picks:
        return res
    weeks = {(p.season, p.week) for p in picks}
    mine: dict[tuple, sc.Game] = {}
    teams_on: dict[tuple, set] = defaultdict(set)
    for r in db.query(P).filter(
        P.season.in_(sorted({s for s, _ in weeks})),
        P.week.in_(sorted({w for _, w in weeks})),
    ):
        if (r.season, r.week) not in weeks:
            continue
        g = _game(r)
        mine[(g.player_id, g.season, g.week)] = g
        teams_on[(g.season, g.week)].update((g.team, g.opponent))
    closes: dict[tuple, dict] = {}
    now = datetime.now(timezone.utc)
    for p in picks:
        g = mine.get((p.player_id, p.season, p.week))
        if g is None:
            if p.result == "void":
                continue
            if {_abbr(p.team), _abbr(p.opponent)} & teams_on.get(
                (p.season, p.week), set()
            ):
                p.result, p.graded_at = "void", now
                res["void"] += 1
                res["graded"] += 1
            else:
                res["pending"] += 1
            continue
        value = sc.stat_value(g, p.market)
        if value is None or p.line is None:
            res["pending"] += 1
            continue
        p.actual_value = value
        p.result = sc.outcome(value, p.line, p.side)
        p.graded_at = now
        res["graded"] += 1
        _closing(db, p, closes)
    db.commit()
    return res


def _closing(db, p: NFLStreakPick, closes: dict) -> None:
    """Best-effort closing line/price and CLV from the last snapshot seen before kickoff.
    There is no NFL close capture, so this is only as good as the pre-kickoff capture. Anytime
    TD is skipped: clv_vs_close needs a line (the TD market has none)."""
    if not p.player_name or STREAK_MARKETS[p.market]["fixed_line"] is not None:
        return
    om = odds_market(p.market)
    if (p.game_date, om) not in closes:
        by_key = defaultdict(list)
        for (_d, _m, key, ev), rows in snaps.closing_index(
            db, p.game_date, p.game_date, [om]
        ).items():
            by_key[(key, ev)].extend(rows)
        closes[(p.game_date, om)] = by_key
    rows = closes[(p.game_date, om)].get(
        (snaps.player_key(p.player_name), p.event_id), []
    )
    c = clv_vs_close(
        "o" if p.side == "over" else "u", p.line, p.price, p.book, rows, om
    )
    if c is not None:
        p.closing_line, p.closing_price = c["line"], c["price"]
        p.line_clv, p.prob_clv = c["line_clv"], c["prob_clv"]


def grade(db=None, today: Optional[date] = None) -> dict:
    """Grade every ungraded NFLStreakPick in the grading window (idempotent)."""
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
