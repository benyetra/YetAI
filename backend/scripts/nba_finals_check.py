"""Read-only: do API-Sports finals match the stored / ESPN finals for a date?

Run it (NBA Season Ops -> finals-check) to confirm the API-Sports fallback that
settlement and fetch_final_scores use when ESPN blocks the worker, against live data.

    DATABASE_URL=... NBA_API_KEY=... PYTHONPATH=. python3 scripts/nba_finals_check.py [--date YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

import requests

from app.core.database import SessionLocal
from app.services.etl.nba import _espn, _finals


def _key(g: dict) -> tuple:
    return (g["home_team_name"], g["away_team_name"])


def _show(label: str, finals: list[dict]) -> dict:
    print(f"\n== {label}: {len(finals)} games")
    for g in sorted(finals, key=_key):
        print(
            f"  {g['away_team_name']} {g['away_score']} @ "
            f"{g['home_team_name']} {g['home_score']}"
        )
    return {_key(g): (g["home_score"], g["away_score"]) for g in finals}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", type=date.fromisoformat)
    day = ap.parse_args().date or _espn.now_eastern().date() - timedelta(days=1)
    print(f"NBA finals check for {day}")
    api = _show("API-Sports (fallback)", _finals.api_sports_finals(day))
    db = SessionLocal()
    try:
        stored = _show("stored pred_nba_spread_actuals", _finals.stored_finals(db, day))
    finally:
        db.close()
    try:
        espn = _show(
            "ESPN scoreboard",
            _espn.parse_final_scores(
                requests.get(
                    _espn.ESPN_SCOREBOARD,
                    params={"dates": day.strftime("%Y%m%d")},
                    headers=_espn.ESPN_HEADERS,
                    timeout=15,
                ).json()
            ),
        )
    except Exception as exc:  # noqa: BLE001 - ESPN being down is the case being covered
        print(f"\n== ESPN scoreboard: unavailable ({exc})")
        espn = {}
    for name, ref in (("stored", stored), ("ESPN", espn)):
        if not ref:
            continue
        same = api == ref
        print(f"\nAPI-Sports vs {name}: {'MATCH' if same else 'MISMATCH'}")
        if not same:
            for k in sorted(set(api) | set(ref)):
                if api.get(k) != ref.get(k):
                    print(f"  {k}: api={api.get(k)} {name}={ref.get(k)}")


if __name__ == "__main__":
    main()
