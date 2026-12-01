#!/usr/bin/env python3
"""NFL Streak Finder backtest: replay the scorer week by week on point-in-time data and grade it.

Usage (from backend/):

    PYTHONPATH=. .venv/bin/python scripts/nfl_streak_backtest.py \\
        --start 2025-09-01 --end 2026-11-30 [--markets passing_yards,anytime_td] [--four-filter] \\
        [--t-minus 60] [--synthetic-lines] [--out docs/report.md] [--sensitivity 0.85,0.95] \\
        [--config PATH] [--i-mean-production]

Two modes. Default: real posted prices (odds_line_snapshots), line = each book's newest snapshot at
or before kickoff minus --t-minus minutes, graded at the posted price (units, ROI). With
--synthetic-lines (no prices exist): line = the player's trailing 5-game median of counted games
(anytime TD at 0.5) and the report is a COUNT OF OPPORTUNITIES, not a betting result.

Rules-based filter, not a proven edge; nothing here is tuned. Point-in-time rule: every history read
goes through ``History.before`` (strictly earlier week) and defense tiers come from ``build_tiers``
(as-of-week tables built only from earlier weeks); rows of the replayed week are used only for
context (team, venue, rest) and to grade. Reads DATABASE_URL (refuses non-local hosts unless
--i-mean-production; exit code 2).
"""

from __future__ import annotations

import argparse
import csv
import os
import statistics
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts._bootstrap_env import bootstrap_env  # noqa: E402
from scripts.nba_streak_backtest import (  # noqa: E402  one shared implementation
    FILTER_KEYS,
    Stop,
    _f,
    check_db_host,
    summarize,
    tables as _nba_tables,
)

# Per market: which player positions the book would ever post a prop for. (Synthetic mode only; real
# mode takes whoever has a posted line.)
ELIGIBLE = {
    "passing_yards": {"QB"},
    "receiving_yards": {"WR", "TE", "RB", "FB"},
    "anytime_td": {"QB", "WR", "TE", "RB", "FB"},
}
SYNTH_WINDOW = 5  # trailing counted games whose median is the synthetic line


# ---------- point-in-time history ----------


class History:
    """Player games indexed by player. ``before`` is the ONLY door to history: strictly earlier week."""

    def __init__(self, rows):
        from app.services.etl.nfl.streak_scoring import Game

        rows = sorted(rows, key=lambda r: (r.season, r.week, r.id))
        self.rows = rows
        self.by_player: dict[str, list] = defaultdict(list)
        self._keys: dict[str, list] = defaultdict(list)
        self.at: dict[tuple, object] = (
            {}
        )  # (player, season, week) -> row; context + grading only
        self.game: dict[int, object] = {}
        for r in rows:
            g = Game.from_row(r)
            self.game[r.id] = g
            self.by_player[r.player_id].append((r, g))
            self._keys[r.player_id].append((r.season, r.week))
            self.at[(r.player_id, r.season, r.week)] = r

    def before(self, pid: str, season: int, week: int) -> list:
        """(row, Game) pairs of ``pid`` strictly before (season, week), oldest first."""
        i = bisect_left(self._keys.get(pid, []), (season, week))
        return self.by_player.get(pid, [])[:i]


# ---------- scoring one player-week ----------


def score_player_week(hist, tiers, cfg, pid, row, market, line, price):
    """Score one prop for the week of ``row`` from games strictly before it. -> result dict or None."""
    from app.services.etl.nfl import defense_tiers as dt
    from app.services.etl.nfl import streak_scoring as ss
    from app.services.etl.nfl.streak_markets import STREAK_MARKETS, position_group
    from app.services.odds_math import units_for_result

    past = hist.before(pid, row.season, row.week)
    if not past:
        return None
    games = [g for _, g in past]
    group = (
        position_group(past[-1][0].position)
        if STREAK_MARKETS[market]["group_by_position"]
        else None
    )
    hit = dt.tier_for(tiers, row.season, row.week, market, group, row.opponent, cfg)
    wk = ss.Week(
        season=row.season, week=row.week, game_date=row.game_date, is_home=None if row.is_home is None else bool(row.is_home),
        days_rest=row.days_rest, opponent=row.opponent, position_group=group, defense=None,
        defense_tier=hit[2] if hit else None,
        defense_note=(
            dt.defense_note(market, group, row.opponent, hit[2], hit[0], hit[3] != f"{row.season} to date")
            if hit
            else None
        ),
    )  # fmt: skip

    def tier_of(g):  # the opponent's tier for that past game, as of that game
        h = dt.tier_for(
            tiers, g.season, g.week, market, position_group(g.position) if group else None, g.opponent, cfg
        )  # fmt: skip
        return h[2] if h else None

    res = ss.score_prop(games, market, line, price, wk, cfg, tier_of=tier_of)
    side, fmap = res["side"], {f["key"]: f for f in res["filters"]}
    line = 0.5 if STREAK_MARKETS[market]["fixed_line"] else line
    actual = ss.stat_value(hist.game[row.id], market)
    result = "void" if actual is None else ss.outcome(actual, line, side)
    out = {
        "date": f"{row.season}-W{row.week:02d}", "game_date": row.game_date.isoformat(),
        "season": row.season, "week": row.week, "player_id": pid, "player_name": row.player_name,
        "position": past[-1][0].position, "team": row.team, "opponent": row.opponent,
        "is_home": row.is_home, "market": market, "side": side, "line": line, "price": price,
        "tier": res["tier"], "near_miss_reason": res["near_miss_reason"],
        "near_miss_detail": res["near_miss_detail"], "min_rate": round(res["min_rate"], 4),
        "implied_prob": None if res["implied_prob"] is None else round(res["implied_prob"], 4),
        "edge": None if res["edge"] is None else round(res["edge"], 4),
        "total_games": res["total_games"], "rank_score": res["rank_score"],
        "warnings": "|".join(res["warnings"]),
        "mode": "5-filter" if cfg.position_filter_enabled else "4-filter",
        "position_status": fmap["position"]["status"],
        "actual": actual, "result": result,
        "units": units_for_result(result, price) if price and result in ("hit", "miss", "push") else None,
    }  # fmt: skip
    for k in FILTER_KEYS:
        f = fmap[k]
        out[f"{k}_status"], out[f"{k}_hits"], out[f"{k}_games"] = (
            f["status"],
            f["hits"],
            f["games"],
        )
    return out


# ---------- the two line sources ----------


def synthetic_rows(hist, tiers, cfg, start, end, markets):
    """One scored row per (player-week, market) at a median line. -> (rows, coverage)."""
    from app.services.etl.nfl.streak_scoring import is_counted, stat_value

    out, cov = [], Counter()
    for row in hist.rows:
        if not (start <= row.game_date <= end):
            continue
        past = hist.before(row.player_id, row.season, row.week)
        pos = (past[-1][0].position or "").upper() if past else ""
        for m in markets:
            if pos not in ELIGIBLE[m]:
                continue
            vals = [
                stat_value(g, m)
                for _, g in past
                if is_counted(g, cfg, m) and stat_value(g, m) is not None
            ][-SYNTH_WINDOW:]
            if len(vals) < SYNTH_WINDOW:
                cov["fewer_than_5_counted_games"] += 1
                continue
            from app.services.etl.nfl.streak_markets import STREAK_MARKETS

            line = STREAK_MARKETS[m]["fixed_line"] or statistics.median(vals)
            if line <= 0:
                cov["median_line_zero"] += 1
                continue
            res = score_player_week(hist, tiers, cfg, row.player_id, row, m, line, None)
            if res:
                out.append(res)
    return out, cov


def priced_rows(db, hist, tiers, cfg, start, end, markets, t_minus):
    """Rows at posted lines/prices: each book's newest snapshot at or before kickoff - t_minus."""
    from app.services import odds_snapshots as snaps
    from app.services.etl.nfl.streak_markets import STREAK_MARKETS, odds_market
    from app.services.odds_math import (
        REFERENCE_ONLY_BOOKS,
        american_to_decimal,
        consensus_only_books,
    )
    from app.services.streaks.lines import book_of_record, line_of_record

    odds = {odds_market(m): m for m in markets}
    by_day: dict[tuple, list] = defaultdict(
        list
    )  # (game_date, name key) -> rows that day
    for r in hist.rows:
        if start <= r.game_date <= end:
            by_day[(r.game_date, snaps.player_key(r.player_name))].append(r)
    out, cov, seen = [], Counter(), set()
    for (d, mkt, pkey, _event), obs in sorted(
        snaps.snapshot_index(db, start, end, odds).items()
    ):
        m = odds[mkt]
        commence = next((r.commence_time for r in obs if r.commence_time), None)
        if commence is None:
            cov["no_kickoff_time"] += 1
            continue
        at_rows = snaps.rows_at(obs, commence - timedelta(minutes=t_minus))
        if not at_rows:
            cov["no_snapshot_before_cutoff"] += 1
            continue
        cands = by_day.get((d, pkey), [])
        if len(cands) != 1:  # never guess a name
            cov["unmatched_or_ambiguous_names" if cands else "no_game_row"] += 1
            continue
        row = cands[0]
        if (row.id, m) in seen:
            continue
        seen.add((row.id, m))
        if STREAK_MARKETS[m]["fixed_line"]:  # anytime TD: the Yes price, no line
            fd = [r for r in at_rows if r.book == cfg.default_book and r.over_price]
            skip = (
                REFERENCE_ONLY_BOOKS | consensus_only_books()
            )  # anytime TD rows carry no line
            pool = fd or [r for r in at_rows if r.book not in skip and r.over_price]
            best = max(
                pool, key=lambda r: american_to_decimal(r.over_price), default=None
            )
            line, price, book = (
                None,
                (best.over_price if best else None),
                (best.book if best else None),
            )
        else:
            line, fd_row = line_of_record(at_rows, cfg.default_book)
            if line is None:
                continue
            price = book = None
        # the side is chosen by the scorer, so score once to learn it, then price that side
        res = score_player_week(
            hist,
            tiers,
            cfg,
            row.player_id,
            row,
            m,
            line if line is not None else 0.5,
            None,
        )
        if res is None:
            cov["no_history"] += 1
            continue
        if line is not None:
            book, price = book_of_record(at_rows, line, fd_row, res["side"])
            res = score_player_week(
                hist, tiers, cfg, row.player_id, row, m, line, price
            )
        else:
            res = score_player_week(hist, tiers, cfg, row.player_id, row, m, 0.5, price)
        res["book"] = book
        out.append(res)
    return out, cov


# ---------- report ----------


def tables(rows) -> str:
    return _nba_tables(rows).replace("per day", "per week")


def opportunity_table(rows, markets) -> str:
    """Synthetic mode: per season / week / market counts. No prices, no results."""
    c = defaultdict(Counter)
    for r in rows:
        k = (r["season"], r["week"], r["market"])
        c[k]["scored"] += 1
        c[k][r["tier"] + ("" if r["tier"] == "none" else f"_{r['side']}")] += 1
    md = (
        "| season | week | market | player-weeks scored | qualified over | qualified under | near miss |\n"
        "|---|---|---|---|---|---|---|\n"
    )
    for (s, w, m), n in sorted(c.items()):
        nm = n["near_miss_over"] + n["near_miss_under"]
        md += f"| {s} | {w} | {m} | {n['scored']} | {n['qualified_over']} | {n['qualified_under']} | {nm} |\n"
    return md


def build_report(args, cfg, cfg_path, rows, cov, markets, sens=None, command="") -> str:
    mode = (
        "4 filters (defense tier disabled)"
        if args.four_filter or not cfg.position_filter_enabled
        else "5 filters"
    )
    pos = Counter(r["position_status"] for r in rows)
    md = [
        f"# NFL Streak Finder backtest {args.start} to {args.end}\n",
        "Rules-based filter, not a proven edge. Nothing here is tuned.\n",
        f"- Command: `{command}`" if command else "",
        f"- Config: `{cfg_path}`, config_version `{cfg.config_version}` "
        f"(pass bar {cfg.pass_bar}, near floor {cfg.near_floor})",
        f"- Mode: {mode}; markets: {', '.join(markets)}",
    ]
    if args.synthetic_lines:
        md += [
            f"- Line rule: SYNTHETIC. Yardage line = the player's trailing {SYNTH_WINDOW}-game median of "
            "counted games before the week; anytime TD at 0.5; both sides scored for yardage.",
            "\n> **Count of opportunities, not a betting result; no prices.** No archived NFL prop "
            "odds exist, so nothing here is graded at a posted price: no units, no ROI. A player-week "
            "appears only if the player has a game row that week (a player who was inactive, or whose "
            "team was on bye, is not counted), and a real book would not post every one of these "
            "lines. Hit rates below are of the synthetic median line, for sample size only.\n",
            "## Opportunities by week\n",
            opportunity_table(rows, markets),
        ]
    else:
        md += [
            f"- Line rule: each book's newest snapshot at or before kickoff minus {args.t_minus} min; "
            f"line of record = {cfg.default_book} line closest to even, else modal offerable line "
            "(anytime TD: the Yes price, FanDuel else best)",
            "\n## All weeks" + tables(rows),
        ]
    md += [
        "\n## Tiers at the synthetic lines (all weeks)" if args.synthetic_lines else "",
        tables(rows) if args.synthetic_lines else "",
        "\n## Coverage\n",
        f"- Player-week props scored: {len(rows)}; weeks {len({r['date'] for r in rows})}",
        f"- Defense-tier filter on scored props: "
        + ", ".join(f"{k} {v}" for k, v in sorted(pos.items())),
        f"- Void (no stat): {sum(r['result'] == 'void' for r in rows)}",
        *[f"- {k.replace('_', ' ')}: {v}" for k, v in sorted(cov.items())],
        f"- Props with no price (excluded from units/ROI): {sum(r['price'] is None for r in rows)}",
        "- Positions are those on the player's previous game row; schedule context (team, venue, rest) "
        "is taken from the replayed week's own game row.",
    ]
    if sens:
        md.append("\n## Sensitivity (not tuned)\n")
        md.append("| pass_bar | qualified | hit rate | ROI |\n|---|---|---|---|")
        for bar, srows in sens:
            s = summarize([r for r in srows if r["tier"] == "qualified"])
            md.append(
                f"| {bar} | {s['hits'] + s['misses']} | {_f(s['hit_rate'], True)} | {_f(s['roi'], True)} |"
            )
    return "\n".join(x for x in md if x != "") + "\n"


# ---------- CLI ----------


def run_backtest(db, args, cfg, markets):
    from app.models.predictions_models import NFLPlayerGame
    from app.services.etl.nfl.defense_tiers import build_tiers
    from app.services.etl.nfl.streak_scoring import Game

    first = date(args.start.year - cfg.history_seasons, 1, 1)
    hist = History(
        db.query(NFLPlayerGame)
        .filter(NFLPlayerGame.game_date >= first, NFLPlayerGame.game_date <= args.end)
        .all()
    )
    tiers = build_tiers([Game.from_row(r) for r in hist.rows], cfg, markets)

    def one(c):
        c = replace(
            c,
            position_filter_enabled=c.position_filter_enabled and not args.four_filter,
        )
        if args.synthetic_lines:
            return synthetic_rows(hist, tiers, c, args.start, args.end, markets)
        return priced_rows(
            db, hist, tiers, c, args.start, args.end, markets, args.t_minus
        )

    rows, cov = one(cfg)
    sens = [(bar, one(replace(cfg, pass_bar=bar))[0]) for bar in args.sensitivity or []]
    return rows, cov, sens


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--start", type=date.fromisoformat, required=True)
    ap.add_argument("--end", type=date.fromisoformat, required=True)
    ap.add_argument(
        "--markets", default=None, help="comma list; default = config markets"
    )
    ap.add_argument("--four-filter", action="store_true")
    ap.add_argument("--synthetic-lines", action="store_true")
    ap.add_argument("--config", default=None)
    ap.add_argument("--t-minus", type=int, default=60, help="minutes before kickoff")
    ap.add_argument(
        "--out", default="nfl_streak_backtest.md", help="markdown path; CSV beside it"
    )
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

        from app.services.etl.nfl.streak_config import DEFAULT_PATH, load_config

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
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with open(out.with_suffix(".csv"), "w", newline="") as fh:
            w = csv.DictWriter(
                fh,
                fieldnames=list(rows[0]) + (["book"] if "book" not in rows[0] else []),
                restval="",
            )
            w.writeheader()
            w.writerows(rows)
    env = (
        f"DATABASE_URL={url} " if url.startswith("sqlite") else ""
    )  # never print a real DB url
    cmd = (
        env
        + "PYTHONPATH=. .venv/bin/python scripts/nfl_streak_backtest.py "
        + " ".join(argv or sys.argv[1:])
    )
    out.write_text(
        build_report(
            args, cfg, args.config or DEFAULT_PATH, rows, cov, markets, sens, cmd
        )
    )
    print(f"wrote {out} ({len(rows)} props scored)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
