#!/usr/bin/env python3
"""Fill pred_recent_games.team_id / started / days_rest for existing rows (Streak Finder).

Database only, no API calls. Idempotent: fills NULL columns only, so a second run changes nothing and stored values never
move. --recompute rewrites values that differ (explicit; use after a rule change).

Dry run is the default (counts per column, coverage per season):
  cd backend
  PYTHONPATH=. python3 scripts/nba_streak_backfill.py [--since 2026-10-20]
Write the values:
  PYTHONPATH=. python3 scripts/nba_streak_backfill.py --apply [--recompute]
"""

from __future__ import annotations

import argparse
import sys
from datetime import date


def report(result: dict, applied: bool) -> None:
    verb = "filled" if applied else "would fill"
    print(f"rows loaded: {result['rows']}")
    for col in ("team_id", "started", "days_rest"):
        print(f"  {col}: {verb} {result[col]}")
    print(f"  team_id still NULL: {result['team_id_null']}")
    print("coverage after fill (share of rows with a value):")
    for season, c in result["by_season"].items():
        n = c["rows"] or 1
        print(
            f"  {season}-{str(season + 1)[-2:]}: rows {c['rows']}  "
            f"team_id {c['team_id'] / n:.1%}  started {c['started'] / n:.1%}  "
            f"days_rest {c['days_rest'] / n:.1%}"
        )
    if not applied:
        print("dry run: nothing written (use --apply)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="default")
    group.add_argument("--apply", action="store_true", help="write the values")
    parser.add_argument(
        "--recompute",
        action="store_true",
        help="rewrite existing values, not just NULLs",
    )
    parser.add_argument("--since", type=date.fromisoformat, help="YYYY-MM-DD")
    args = parser.parse_args(argv)

    from scripts._bootstrap_env import bootstrap_env, ensure_database_url

    bootstrap_env()
    ensure_database_url()
    from scripts._db_script_guard import assert_not_local_default_db

    assert_not_local_default_db()

    from app.core.database import SessionLocal
    from app.services.etl.nba._game_context import fill_game_context

    db = SessionLocal()
    try:
        result = fill_game_context(
            db, since=args.since, dry_run=not args.apply, recompute=args.recompute
        )
    finally:
        db.close()
    report(result, args.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
