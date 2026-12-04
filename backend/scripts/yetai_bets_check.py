"""Read-only check of YetAI Bets settlement.

Lists every shown pick that is still unsettled (with its last settlement attempt:
attempts, last kind, last error) and every pick settled or voided in the last N days.
Run it when History shows ACTIVE picks for games that are over.

    PYTHONPATH=. python3 scripts/yetai_bets_check.py [--days 3]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta

from app.core.database import SessionLocal
from app.models.database_models import YetAIBet
from app.services.yetai_bets_service_db import YETAI_UNSETTLED_STATUSES


def _line(b: YetAIBet) -> str:
    factors = b.prediction_factors if isinstance(b.prediction_factors, dict) else {}
    s = factors.get("settlement") or {}
    when = b.commence_time.strftime("%Y-%m-%d %H:%MZ") if b.commence_time else "?"
    return (
        f"  [{b.status}] {b.selection!r} {b.sport} start={when} "
        f"result={(b.result or '')[:70]!r} attempts={s.get('attempts')} "
        f"last_kind={s.get('last_kind')} last_error={str(s.get('last_error'))[:120]!r} "
        f"last_attempt={s.get('last_attempt_at')}"
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=3)
    days = ap.parse_args().days
    now = datetime.utcnow()
    db = SessionLocal()
    try:
        open_rows = (
            db.query(YetAIBet)
            .filter(YetAIBet.status.in_(list(YETAI_UNSETTLED_STATUSES)))
            .order_by(YetAIBet.commence_time)
            .all()
        )
        print(f"== unsettled picks: {len(open_rows)}")
        for b in open_rows:
            overdue = b.commence_time and b.commence_time + timedelta(hours=6) < now
            print(_line(b) + ("  <-- game should be over" if overdue else ""))
        since = now - timedelta(days=days)
        done = (
            db.query(YetAIBet)
            .filter(
                YetAIBet.settled_at >= since,
                YetAIBet.status.in_(["won", "lost", "pushed", "void"]),
            )
            .order_by(YetAIBet.settled_at)
            .all()
        )
        print(f"\n== settled / void in the last {days} days: {len(done)}")
        for b in done:
            print(_line(b) + f" settled_at={b.settled_at:%Y-%m-%d %H:%M}Z")
    finally:
        db.close()


if __name__ == "__main__":
    main()
