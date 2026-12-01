#!/usr/bin/env python3
"""Backfill pred_nfl_player_games from nflverse (weekly stats + schedules + snap counts).

Dry run is the default (what would be inserted / updated, coverage per season):
  cd backend
  PYTHONPATH=. python3 scripts/nfl_streak_backfill.py [--seasons 2024,2025,2026]
Write the rows (bulk upsert, one statement per batch of 2,000):
  PYTHONPATH=. python3 scripts/nfl_streak_backfill.py --apply
Default seasons: the current NFL season and the two before. Idempotent.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import defaultdict


def coverage(rows: list[dict]) -> dict:
    """Per-season coverage figures, plus team-games that look short."""
    out: dict[int, dict] = {}
    by_season: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        by_season[r["season"]].append(r)
    for season, srows in sorted(by_season.items()):
        team_games: dict[tuple, dict] = defaultdict(lambda: {"qb": 0, "recv": 0})
        for r in srows:
            tg = team_games[(r["week"], r["team"])]
            if r["position"] == "QB":
                tg["qb"] += 1
            else:
                tg["recv"] += 1
        n = len(srows) or 1
        out[season] = {
            "rows": len(srows),
            "players": len({r["player_id"] for r in srows}),
            "team_games": len(team_games),
            "snaps": sum(r["offense_pct"] is not None for r in srows) / n,
            "rest": sum(r["days_rest"] is not None for r in srows) / n,
            "headshot": sum(r["headshot_url"] is not None for r in srows) / n,
            "suspicious": sorted(
                f"w{wk} {team} (QB {c['qb']}, others {c['recv']})"
                for (wk, team), c in team_games.items()
                if c["qb"] < 1 or c["recv"] < 3
            ),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="default")
    group.add_argument("--apply", action="store_true", help="write the rows")
    parser.add_argument("--seasons", help="comma-separated, e.g. 2024,2025,2026")
    args = parser.parse_args(argv)

    from scripts._bootstrap_env import bootstrap_env, ensure_database_url

    bootstrap_env()
    ensure_database_url()
    from scripts._db_script_guard import assert_not_local_default_db

    assert_not_local_default_db()

    from app.core.database import SessionLocal
    from app.services.etl.nfl import update_player_games as upg
    from app.services.etl.nfl.nfl_common import get_nfl_season

    if args.seasons:
        seasons = [int(s) for s in args.seasons.split(",") if s.strip()]
    else:
        current = get_nfl_season()
        seasons = [current - 2, current - 1, current]

    db = SessionLocal()
    all_rows: list[dict] = []
    try:
        for season in seasons:
            t0 = time.monotonic()
            weekly, schedule_rows, snaps = upg.load_season_inputs(season)
            t1 = time.monotonic()
            if not weekly or not schedule_rows:
                print(
                    f"{season}: no data (weekly {len(weekly)}, schedule "
                    f"{len(schedule_rows or [])}) - skipped"
                )
                continue
            rows, unscheduled = upg.build_rows(
                weekly, upg.schedule_index(schedule_rows), upg.snap_index(snaps)
            )
            counts = upg.upsert_rows(db, rows, dry_run=not args.apply)
            t2 = time.monotonic()
            verb = "" if args.apply else "would be "
            print(
                f"{season}: {verb}inserted {counts['inserted']}, {verb}updated "
                f"{counts['updated']}, unchanged {counts['skipped']}, "
                f"unscheduled skipped {unscheduled}  "
                f"(download {t1 - t0:.1f}s, transform+upsert {t2 - t1:.1f}s)"
            )
            all_rows.extend(rows)
    finally:
        db.close()

    print("coverage (share of rows with a value):")
    for season, c in coverage(all_rows).items():
        print(
            f"  {season}: rows {c['rows']}  players {c['players']}  team-games "
            f"{c['team_games']}  snaps {c['snaps']:.1%}  rest {c['rest']:.1%}  "
            f"headshot {c['headshot']:.1%}  suspicious team-games "
            f"{len(c['suspicious'])}"
        )
        for line in c["suspicious"]:
            print(f"    suspicious: {line}")
    if not args.apply:
        print("dry run: nothing written (use --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
