#!/usr/bin/env python3
"""Prune old odds_line_snapshots: keep each book's opening and closing quote, drop the rest.

Only games older than --keep-days (default 45, never below 35) are touched; the daily model
review and fair-price grading read the last 30 days whole. Dry run unless --apply.

Examples (from backend/, DATABASE_URL pointing at the target database):

  PYTHONPATH=. .venv/bin/python scripts/prune_odds_snapshots.py
  PYTHONPATH=. .venv/bin/python scripts/prune_odds_snapshots.py --apply

Runbook: docs/runbooks/odds-snapshot-retention.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--keep-days", type=int, default=None, help="default 45, min 35")
    p.add_argument(
        "--oldest",
        type=date.fromisoformat,
        default=None,
        help="only game dates on or after this (YYYY-MM-DD); default every date",
    )
    p.add_argument("--apply", action="store_true", help="delete (default: dry run)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    from app.core.database import SessionLocal
    from app.services import odds_snapshots as snaps

    if SessionLocal is None:
        print("no database configured (DATABASE_URL)", file=sys.stderr)
        return 2
    keep = snaps.keep_days() if args.keep_days is None else args.keep_days
    if keep < snaps.MIN_KEEP_DAYS:
        print(
            f"--keep-days {keep} is below the {snaps.MIN_KEEP_DAYS}-day floor; using the floor",
            file=sys.stderr,
        )
    today = datetime.now(ZoneInfo("America/New_York")).date()
    db = SessionLocal()
    try:
        res = snaps.prune(db, today, keep, apply=args.apply, oldest=args.oldest)
    finally:
        db.close()
    print(json.dumps(res, indent=2))
    if not args.apply:
        print("dry run: nothing deleted; rerun with --apply", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
