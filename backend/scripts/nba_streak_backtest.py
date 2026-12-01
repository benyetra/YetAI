#!/usr/bin/env python3
"""NBA Streak Finder backtest: replay the scorer day by day on point-in-time data and grade it.

Usage (from backend/):

    PYTHONPATH=. .venv/bin/python scripts/nba_streak_backtest.py \\
        --start 2025-11-15 --end 2026-04-12 [--markets rebounds,assists] [--four-filter] \\
        [--line-time 12:00 | --t-minus 360] [--holdout-days 30] [--config PATH] \\
        [--out-dir DIR] [--sensitivity 0.85,0.95] [--i-mean-production]

This is a rules-based filter, not a proven edge: the report shows prices, sample sizes and the
graded record plainly, and nothing in it is tuned. Point-in-time rule: every history read goes
through ``History.before`` (strictly game_date < D); box rows on or after D are used only to grade.
Reads DATABASE_URL (refuses non-local hosts unless --i-mean-production; exit code 2).
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import groupby
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts._bootstrap_env import bootstrap_env  # noqa: E402

logger = logging.getLogger("nba_streak_backtest")
EASTERN = ZoneInfo("America/New_York")
FILTER_KEYS = ("l10", "position", "season", "venue", "rest")


class Stop(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code, self.msg = code, msg


def check_db_host(url: str, allow_prod: bool) -> None:
    """Same semantics as odds_history_backfill.check_db_host (exit 2); a sqlite file has no host
    and is local by construction."""
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    if parsed.scheme.startswith("sqlite"):
        return
    if host not in ("localhost", "127.0.0.1") and not allow_prod:
        raise Stop(2, f"refusing to read host {host!r}; pass --i-mean-production")


# ---------- point-in-time history ----------


class History:
    """Box rows indexed by player / team. ``before`` is the ONLY door to history: strictly < D."""

    def __init__(self, rows, cfg):
        from app.services.etl.nba.streak_scoring import Game
        from app.services.etl.nba._season import season_start_year

        self._Game, self.cfg = Game, cfg
        rows = sorted(rows, key=lambda r: (r.game_date, r.id))
        self.by_player: dict[int, list] = defaultdict(list)
        self._team_games: dict[tuple, list] = defaultdict(list)
        for r in rows:
            self.by_player[r.player_id].append(r)
            if r.team_id is not None:
                self._team_games[(r.team_id, r.game_date)].append(r)
        self._dates = {p: [r.game_date for r in v] for p, v in self.by_player.items()}
        self._team_dates: dict[int, list] = defaultdict(list)
        for t, d in sorted(self._team_games):
            self._team_dates[t].append(d)
        # days_rest from the player's own earlier row only (never the stored column: it may be
        # unfilled, and this stays point-in-time by construction). NULL across an offseason.
        self._games: dict[int, object] = {}
        for v in self.by_player.values():
            prev = None
            for r in v:
                s = season_start_year(r.game_date)
                rest = (
                    (r.game_date - prev.game_date).days
                    if prev is not None
                    and season_start_year(prev.game_date) == s
                    and r.game_date > prev.game_date
                    else None
                )
                self._games[r.id] = Game(
                    r.id, r.api_game_id, r.game_date, s, r.opponent_team_id, r.team_id,
                    r.home_game, rest, r.minutes,
                    {k: getattr(r, k) for k in
                     ("points", "rebounds", "assists", "three_pt_made", "steals", "blocks")},
                    r.started, r.position,
                )  # fmt: skip
                prev = r
        self._team_pids: dict[int, set] = defaultdict(set)
        for r in rows:
            if r.team_id is not None:
                self._team_pids[r.team_id].add(r.player_id)
        self.dates_with_rows = {r.game_date for r in rows}
        self._on_date: dict[tuple, object] = {}
        for r in rows:
            self._on_date.setdefault((r.player_id, r.game_date), r)

    def game(self, row):
        return self._games[row.id]

    def before(self, pid: int, d: date) -> list:
        """Rows of ``pid`` strictly before ``d``, oldest first (the point-in-time gate)."""
        rows = self.by_player.get(pid, [])
        return rows[: bisect_left(self._dates.get(pid, []), d)]

    def team_dates(self, team_id: int) -> list:
        return self._team_dates.get(team_id, [])

    def projected_five(self, team_id: int, d: date, positions) -> list:
        """The team's projected five as of ``d`` (shared with the run; rows strictly < d)."""
        return projected_five_from_history(
            {
                p: [self.game(r) for r in self.before(p, d)]
                for p in self._team_pids[team_id]
            },
            team_id,
            d,
            positions,
        )

    def lineup_vs(self, row, d: date) -> list:
        """Starters facing ``row`` (the opposing five in that game), only for games before ``d``."""
        if row.game_date >= d:
            return []
        me = self.game(row)
        return [
            x
            for x in self._team_games.get((row.opponent_team_id, row.game_date), [])
            if x.started and same_game_other_side(me, self.game(x))
        ]

    def box_on(self, pid: int, d: date):
        """Grading only: the player's box row on ``d`` (never used for picks)."""
        return self._on_date.get((pid, d))


# ---------- data + day loop ----------


class Data:
    def __init__(self, db, start: date, end: date, markets, cfg):
        from app.models.predictions_models import RecentGames, TeamRoster
        from app.services import odds_snapshots as snaps
        from app.services.etl.nba.streak_config import internal_market, odds_market
        from app.services.fair_price.backtest import load_player_keys

        self.api_market = {m: odds_market(m) for m in markets}
        self.back = {v: internal_market(v) for v in self.api_market.values()}
        self.start, self.end = start, end
        first = date(start.year - cfg.history_seasons, 10, 1)
        self.history = History(
            db.query(RecentGames)
            .filter(RecentGames.game_date >= first, RecentGames.game_date <= end)
            .all(),
            cfg,
        )
        self.keys, _dropped = load_player_keys(db)
        self.snap = snaps.snapshot_index(db, start, end, self.api_market.values())
        pos, names = {}, {}
        for r in sorted(db.query(TeamRoster).all(), key=lambda r: r.last_updated):
            pos[r.player_id], names[r.player_id] = r.position, r.player_name
        self.roster_pos, self.names = pos, names


def _utc_naive(d: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    et = datetime.combine(d, time(h, m), tzinfo=EASTERN)
    return et.astimezone(timezone.utc).replace(tzinfo=None)


from app.services.etl.nba.streak_finder import (  # noqa: E402  one shared implementation
    line_of_record,
    matchup_game_ids,
    projected_five_from_history,
    stale_history,
    same_game_other_side,
)


def _slots_of(history, roster_pos, rows, cfg):
    """{player_id: slot} for one team's five starters, or None (lazy: streak-data module)."""
    from app.services.etl.nba._positions import assign_lineup_slots

    if len(rows) != 5:
        return None
    return assign_lineup_slots(
        [
            {
                "player_id": r.player_id,
                "position": r.position or roster_pos.get(r.player_id),
                "minutes": r.minutes,
                "assists": r.assists,
                "rebounds": r.rebounds,
            }
            for r in rows
        ]
    )


def _tonight(data, cfg, pid, rows, team_id, opp_id, is_home, d, slot_cache):
    """Tonight context from rows before d only. -> (Tonight, position_mode) ."""
    from app.services.etl.nba._season import season_start_year
    from app.services.etl.nba.streak_scoring import Tonight

    H = data.history
    s = season_start_year(d)
    last = rows[-1]
    rest = (d - last.game_date).days if season_start_year(last.game_date) == s else None
    base = dict(
        game_date=d, season=s, is_home=is_home, days_rest=rest, opponent_team_id=opp_id,
        matchup_game_ids=None, matchup_note=None, position_all_game_ids=None,
        position_all_slot=None,
    )  # fmt: skip
    try:
        from app.services.etl.nba._positions import (
            assign_lineup_slots,
            position_slots,
        )
    except ImportError:
        return Tonight(**base), "module_missing"

    def slots(key_team, game_rows):
        k = (key_team, tuple(sorted(r.id for r in game_rows)))
        if k not in slot_cache:
            slot_cache[k] = _slots_of(H, data.roster_pos, game_rows, cfg)
        return slot_cache[k]

    ov = cfg.position_overrides.get(str(pid)) if cfg.position_overrides else None

    def five_slots(team):  # projected five (as of d) -> (pids, {pid: slot})
        k = ("five", team, d)
        if k not in slot_cache:
            five = H.projected_five(team, d, data.roster_pos)
            slot_cache[k] = (
                [p["player_id"] for p in five],
                assign_lineup_slots(five) if len(five) == 5 else {},
            )
        return slot_cache[k]

    own_five, own_slots = five_slots(team_id)
    mine = position_slots(data.roster_pos.get(pid) or last.position)
    my_slot = (
        ov
        or (own_slots.get(pid) if pid in own_five else None)
        or (mine[0] if mine else None)
    )
    opp_slots = five_slots(opp_id)[1]
    starter = next((p for p, sl in opp_slots.items() if sl == my_slot), None)
    if my_slot is None or starter is None:
        return Tonight(**base), "direct"  # scorer falls back to vs-team
    ids = matchup_game_ids(
        [H.game(r) for r in rows],
        {
            dt: [H.game(sr) for sr in grp]
            for dt, grp in groupby(H.before(starter, d), key=lambda r: r.game_date)
        },
        season=s,
        history_seasons=cfg.history_seasons,
        own_slot=my_slot,
        position_slots=position_slots,
    )
    # position_all: this season's games whose opposing five had a starter at that slot
    all_ids = set()
    for r in rows:
        if season_start_year(r.game_date) != s:
            continue
        five = H.lineup_vs(r, d)
        if five and my_slot in (slots(r.opponent_team_id, five) or {}).values():
            all_ids.add(r.id)
    base.update(
        matchup_game_ids=ids,
        matchup_note=f"vs {data.names.get(starter, starter)}",
        position_all_game_ids=frozenset(all_ids),
        position_all_slot=my_slot,
    )
    return Tonight(**base), "direct"


def run_days(
    data: Data, cfg, *, position_enabled: bool, line_time="12:00", t_minus=None
):
    """-> (rows, coverage). One row per scored prop; graded against the box score of D."""
    from app.services import odds_snapshots as snaps
    from app.services.etl.nba import streak_scoring as ss
    from app.services.etl.nba._season import season_start_year
    from app.services.odds_math import american_to_prob, best_quote, units_for_result

    H, out, cov = data.history, [], Counter()
    run_cfg = replace(
        cfg, position_filter_enabled=position_enabled and cfg.position_filter_enabled
    )
    slot_cache: dict = {}
    days_with_lines: set[date] = set()
    seen_pm: set = set()
    for (d, mkt, pkey, event), obs in sorted(
        data.snap.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3])
    ):
        market = data.back[mkt]
        commence = next((r.commence_time for r in obs if r.commence_time), None)
        at = (
            commence - timedelta(minutes=t_minus)
            if t_minus is not None and commence
            else _utc_naive(d, line_time)
        )
        if commence is not None and at >= commence:
            cov["line_after_tip"] += 1
            continue
        rows_at = snaps.rows_at(obs, at)
        line, fd_row = (
            line_of_record(rows_at, cfg.default_book) if rows_at else (None, None)
        )
        if line is None:
            continue
        days_with_lines.add(d)
        book_of_record = fd_row.book if fd_row is not None else None
        line_rows = [r for r in rows_at if r.line == line]
        pid = data.keys.get(pkey)
        if pid is None:
            cov["unmatched_names"] += 1
            cov.setdefault("_unmatched", set()).add(pkey)
            continue
        if (d, pid, market) in seen_pm:
            continue
        seen_pm.add((d, pid, market))
        rows = H.before(pid, d)
        if not rows or rows[-1].team_id is None:
            cov["skipped_no_history_or_team"] += 1
            continue
        team_id = rows[-1].team_id
        if stale_history(
            [H.game(r) for r in rows],
            H.team_dates(team_id),
            d,
            cfg.max_missed_team_games,
        ):
            cov["stale_history"] += 1
            cov.setdefault("_stale", set()).add(pid)
            continue
        from app.services.etl.nba._espn import NBA_TEAM_NAMES

        home, away = obs[0].home_team, obs[0].away_team
        if NBA_TEAM_NAMES.get(team_id) not in (home, away):
            cov["skipped_team_mismatch"] += 1
            continue
        is_home = NBA_TEAM_NAMES.get(team_id) == home
        opp_name = away if is_home else home
        opp_id = next((t for t, n in NBA_TEAM_NAMES.items() if n == opp_name), None)
        if opp_id is None:
            cov["skipped_unknown_opponent"] += 1
            continue
        tonight, mode = _tonight(
            data, cfg, pid, rows, team_id, opp_id, is_home, d, slot_cache
        )
        pos_on = run_cfg.position_filter_enabled
        if mode == "module_missing" and pos_on:
            pos_on = False  # position filter off for the day; counted below
            cov["position_off_module_missing"] += 1
        day_cfg = replace(run_cfg, position_filter_enabled=pos_on)
        games = [H.game(r) for r in rows]
        res = ss.score_prop(games, market, line, None, tonight, day_cfg)
        side = res["side"]
        sl = "o" if side == "over" else "u"
        qs = snaps.to_quotes(line_rows)
        bq = best_quote(qs, sl)
        if book_of_record:
            r0 = next(
                (r for r in line_rows if r.book == book_of_record and r.line == line),
                None,
            )
            price = (r0.over_price if sl == "o" else r0.under_price) if r0 else None
            book = book_of_record
        else:
            price, book = (bq.price, bq.book) if bq else (None, None)
        imp = round(american_to_prob(price), 4) if price else None
        edge = None if imp is None else res["min_rate"] - imp
        fmap = {f["key"]: f for f in res["filters"]}
        actual_row = H.box_on(pid, d)
        if d not in H.dates_with_rows:
            result, actual = "ungraded", None  # no box data at all that day (ETL gap)
        elif actual_row is None or not actual_row.minutes:
            result, actual = "void", None  # did not play / postponed
        else:
            actual = ss.stat_value(H.game(actual_row), market)
            result = "void" if actual is None else ss.outcome(actual, line, side)
        units = (
            units_for_result(result, price)
            if price and result in ("hit", "miss", "push")
            else None
        )
        row = {
            "date": d.isoformat(), "event_id": event, "player_id": pid,
            "player_name": data.names.get(pid) or pkey, "team_id": team_id,
            "opponent_team_id": opp_id, "is_home": is_home, "market": market, "side": side,
            "line": line, "price": price, "book": book,
            "best_price": bq.price if bq else None, "best_book": bq.book if bq else None,
            "tier": res["tier"], "near_miss_reason": res["near_miss_reason"],
            "near_miss_detail": res["near_miss_detail"], "min_rate": round(res["min_rate"], 4),
            "implied_prob": imp, "edge": None if edge is None else round(edge, 4),
            "total_games": res["total_games"], "rank_score": res["rank_score"],
            "warnings": "|".join(res["warnings"]),
            "mode": "5-filter" if pos_on else "4-filter", "position_status": fmap["position"]["status"],
            "actual": actual, "result": result, "units": units,
        }  # fmt: skip
        for k in FILTER_KEYS:
            f = fmap[k]
            row[f"{k}_status"], row[f"{k}_hits"], row[f"{k}_games"] = (
                f["status"],
                f["hits"],
                f["games"],
            )
        out.append(row)
    cov["days_with_lines"] = len(days_with_lines)
    n_days = (data.end - data.start).days + 1
    cov["days_no_lines"] = n_days - len(days_with_lines)
    cov["unmatched_distinct"] = len(cov.pop("_unmatched", ()))
    cov["stale_distinct"] = len(cov.pop("_stale", ()))
    return out, cov


# ---------- statistics + report ----------


def summarize(rows: list[dict]) -> dict:
    from app.services.fair_price.backtest import wilson

    h = sum(r["result"] == "hit" for r in rows)
    m = sum(r["result"] == "miss" for r in rows)
    p = sum(r["result"] == "push" for r in rows)
    priced = [r for r in rows if r["units"] is not None]
    units = sum(r["units"] for r in priced)
    lo, hi = wilson(h, h + m)
    edges = [r["edge"] for r in rows if r["edge"] is not None]
    imps = [r["implied_prob"] for r in rows if r["implied_prob"] is not None]
    return {
        "props": len(rows),
        "days": len({r["date"] for r in rows}),
        "hits": h, "misses": m, "pushes": p,
        "void": sum(r["result"] == "void" for r in rows),
        "hit_rate": h / (h + m) if h + m else None, "lo": lo, "hi": hi,
        "units": units, "roi": units / len(priced) if priced else None,
        "avg_edge": sum(edges) / len(edges) if edges else None,
        "avg_implied": sum(imps) / len(imps) if imps else None,
    }  # fmt: skip


def split_holdout(rows: list[dict], end: date, holdout_days: int):
    if holdout_days <= 0:
        return rows, []
    cut = (end - timedelta(days=holdout_days - 1)).isoformat()
    return [r for r in rows if r["date"] < cut], [r for r in rows if r["date"] >= cut]


def _f(x, pct=False, nd=3):
    if x is None:
        return "-"
    return f"{x * 100:.1f}%" if pct else f"{x:.{nd}f}"


HEAD = (
    "| group | props | per day | hits | misses | pushes | void | hit rate (95% Wilson) | units | ROI | avg edge | avg implied |\n"
    "|---|---|---|---|---|---|---|---|---|---|---|---|\n"
)


def _line(label, rows):
    s = summarize(rows)
    ci = (
        "-"
        if s["lo"] is None
        else f"{_f(s['hit_rate'], True)} ({_f(s['lo'], True)}-{_f(s['hi'], True)})"
    )
    per = _f(s["props"] / s["days"], nd=1) if s["days"] else "-"
    return (
        f"| {label} | {s['props']} | {per} | {s['hits']} | {s['misses']} | {s['pushes']} | {s['void']} "
        f"| {ci} | {_f(s['units'], nd=2)} | {_f(s['roi'], True)} | {_f(s['avg_edge'], nd=3)} "
        f"| {_f(s['avg_implied'], nd=3)} |\n"
    )


def tables(rows: list[dict]) -> str:
    out = ""
    for title, keyf in (
        ("By tier", lambda r: (r["tier"],)),
        ("By tier and market", lambda r: (r["tier"], r["market"])),
        ("By tier and side", lambda r: (r["tier"], r["side"])),
    ):
        groups = defaultdict(list)
        for r in rows:
            groups[keyf(r)].append(r)
        order = {"qualified": 0, "near_miss": 1, "none": 2}
        out += f"\n#### {title}\n\n" + HEAD
        for k in sorted(groups, key=lambda k: (order[k[0]],) + k[1:]):
            out += _line(" / ".join(k), groups[k])
    return out


def build_report(args, cfg, cfg_path, rows, cov, markets, sens=None) -> str:
    train, hold = split_holdout(rows, args.end, args.holdout_days)
    rule = (
        f"T-{args.t_minus} min before tip"
        if args.t_minus is not None
        else f"latest snapshot at or before {args.line_time} ET on the game date"
    )
    mode = (
        "4 filters (position disabled)"
        if args.four_filter or not cfg.position_filter_enabled
        else "5 filters"
    )
    pos = Counter(r["position_status"] for r in rows)
    tot = sum(pos.values()) or 1
    direct = sum(
        v for k, v in pos.items() if k in ("pass", "near", "fail", "low_sample")
    )
    md = [
        f"# Streak Finder backtest {args.start} to {args.end}\n",
        "Rules-based filter, not a proven edge. Nothing here is tuned; prices are the posted prices.\n",
        f"- Config: `{cfg_path}`, config_version `{cfg.config_version}` "
        f"(pass bar {cfg.pass_bar}, near floor {cfg.near_floor})",
        f"- Mode: {mode}; markets: {', '.join(markets)}",
        f"- Line rule: {rule}; line of record = {cfg.default_book} line closest to even, else modal offerable line",
        f"- Held-out final {args.holdout_days} days: {(args.end - timedelta(days=args.holdout_days - 1)).isoformat() if args.holdout_days > 0 else 'none'} to {args.end}",
        "- Positions are current roster positions, not historical.\n",
        "## All days" + tables(rows),
        f"\n## Held-out final {args.holdout_days} days"
        + (tables(hold) if hold else "\n(none)\n"),
        f"\n## Before the held-out window"
        + (tables(train) if hold else "\n(same as all days)\n"),
        "\n## Coverage\n",
        f"- Props scored: {len(rows)}; days with lines {cov['days_with_lines']}, days with no lines {cov['days_no_lines']}",
        f"- Position filter on scored props: direct {direct} ({_f(direct / tot, True)}), "
        f"team fallback {pos['fallback']} ({_f(pos['fallback'] / tot, True)}), "
        f"off {pos['off']} ({_f(pos['off'] / tot, True)})",
        f"- Unmatched names (never guessed): {cov['unmatched_names']} prop-quotes, {cov['unmatched_distinct']} distinct",
        f"- Void (no box row on the day): {sum(r['result'] == 'void' for r in rows)}; ungraded (no box data that day): {sum(r['result'] == 'ungraded' for r in rows)}",
        f"- Skipped for stale box history (team played {cfg.max_missed_team_games}+ games after the player's newest row): "
        f"{cov['stale_history']} prop-quotes, {cov['stale_distinct']} distinct players",
        f"- Skipped: no history/team {cov['skipped_no_history_or_team']}, team not in game {cov['skipped_team_mismatch']}, "
        f"unknown opponent {cov['skipped_unknown_opponent']}, line at/after tip {cov['line_after_tip']}",
        f"- Position filter forced off because streak-data's position module is missing: {cov['position_off_module_missing']} props",
        f"- Props with no price on the kept side (excluded from units/ROI): {sum(r['price'] is None for r in rows)}",
    ]
    if sens:
        md.append("\n## Sensitivity (not tuned; held-out month shown)\n")
        md.append(
            "| pass_bar | qualified (all) | hit rate | ROI | qualified (held-out) | hit rate | ROI |\n|---|---|---|---|---|---|---|\n"
        )
        for bar, srows in sens:
            q = [r for r in srows if r["tier"] == "qualified"]
            _, qh = split_holdout(q, args.end, args.holdout_days)
            a, b = summarize(q), summarize(qh)
            md.append(
                f"| {bar} | {a['hits'] + a['misses']} | {_f(a['hit_rate'], True)} | {_f(a['roi'], True)} "
                f"| {b['hits'] + b['misses']} | {_f(b['hit_rate'], True)} | {_f(b['roi'], True)} |\n"
            )
    return "\n".join(md) + "\n"


# ---------- CLI ----------


def run_backtest(db, args, cfg, markets):
    data = Data(db, args.start, args.end, markets, cfg)
    pe = not args.four_filter
    kw = dict(line_time=args.line_time, t_minus=args.t_minus)
    rows, cov = run_days(data, cfg, position_enabled=pe, **kw)
    sens = []
    for bar in args.sensitivity or []:
        srows, _ = run_days(data, replace(cfg, pass_bar=bar), position_enabled=pe, **kw)
        sens.append((bar, srows))
    return rows, cov, sens


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--start", type=date.fromisoformat, required=True)
    ap.add_argument("--end", type=date.fromisoformat, required=True)
    ap.add_argument(
        "--markets", default=None, help="comma list; default = config markets"
    )
    ap.add_argument("--four-filter", action="store_true")
    ap.add_argument("--config", default=None)
    ap.add_argument("--line-time", default="12:00", help="HH:MM ET")
    ap.add_argument(
        "--t-minus", type=int, default=None, help="minutes before tip (e.g. 360)"
    )
    ap.add_argument("--holdout-days", type=int, default=30)
    ap.add_argument("--out-dir", default=".")
    ap.add_argument(
        "--sensitivity", type=lambda s: [float(x) for x in s.split(",")], default=None
    )
    ap.add_argument("--i-mean-production", action="store_true")
    args = ap.parse_args(argv)
    try:
        bootstrap_env()
        url = os.environ.get("DATABASE_URL", "")
        check_db_host(url, args.i_mean_production)
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from app.services.etl.nba.streak_config import DEFAULT_PATH, load_config

        cfg = load_config(args.config)
        markets = (
            [m.strip() for m in args.markets.split(",")]
            if args.markets
            else list(cfg.markets)
        )
        db = sessionmaker(bind=create_engine(url))()
        try:
            rows, cov, sens = run_backtest(db, args, cfg, markets)
        finally:
            db.close()
    except Stop as e:
        print(e.msg, file=sys.stderr)
        return e.code
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"streak_backtest_{args.start}_{args.end}"
    if rows:
        with open(f"{stem}.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    Path(f"{stem}.md").write_text(
        build_report(args, cfg, args.config or DEFAULT_PATH, rows, cov, markets, sens)
    )
    print(f"wrote {stem}.md ({len(rows)} props scored)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
