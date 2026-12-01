"""Golden pin: NBA Streak Finder output must stay byte-identical across the shared-core refactor.

Regenerate on purpose with UPDATE_STREAK_GOLDEN=1; otherwise any difference fails with a diff.
"""

import difflib
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import inspect

from app.api.v1 import nba_streaks as api
from app.models.predictions_models import StreakPick
from app.services.etl.nba import streak_finder as sf
from app.services.etl.nba import streak_scoring as ss
from tests import test_nba_streak_finder as tf
from tests.test_nba_streak_scoring import CFG, G, T, season_games
from tests.test_nba_streaks_api import (
    TODAY,
    Env,
    _seed_board,
    _seed_card,
    _seed_record,
)

GOLDEN = Path(__file__).parent / "fixtures" / "streak_nba_golden.json"


def _fresh_env(monkeypatch, today=TODAY):
    monkeypatch.setenv("NBA_STREAK_FINDER_ENABLED", "all")
    monkeypatch.setattr(api, "eastern_today", lambda: today)
    api._CACHE.clear()
    return Env()


def _api_responses(monkeypatch) -> dict:
    out = {}
    # board scenario: live + withdrawn picks, every tier filter, a market filter
    e = _fresh_env(monkeypatch)
    _seed_board(e)
    for name, params in {
        "board_default": {},
        "board_qualified": {"tier": "qualified"},
        "board_near_miss": {"tier": "near_miss"},
        "board_all": {"tier": "all"},
        "board_market_points": {"market": "points"},
    }.items():
        out[name] = e.get("", **params).json()
    out["card_near_miss"] = e.get("/3").json()  # id 3 = the near-miss rebounds pick
    e.db.close()

    # card scenario: matchup games + ladder prices
    e = _fresh_env(monkeypatch)
    pick, _ = _seed_card(e)
    out["card_with_matchup_and_ladder"] = e.get(f"/{pick.id}").json()
    e.db.close()

    # record scenario: graded past date, withdrawn-after-publish, push/void, 30-day record
    e = _fresh_env(monkeypatch)
    _seed_record(e)
    out["board_past_graded"] = e.get("", date="2026-11-20").json()
    out["record_30"] = e.get("/record", days=30).json()
    e.db.close()
    return out


def _score_prop_cases() -> dict:
    def t(
        games,
    ):  # tonight's starter has met 5 hit games (older than the last 7), so the position filter passes
        return T(
            matchup_game_ids=frozenset(g.game_id for g in games[-12:-7]),
            matchup_note="vs X",
        )

    near = [G(i, 10, season=2025) for i in range(3)] + [
        G(100 + i, 20) for i in range(30)
    ]
    near[-1], near[-2] = G(129, 10), G(128, 10)  # L10 is 8/10, the rest pass
    cases = {
        "qualified": (season_games(20, 20), -150),
        "near_miss": (near, -110),
        "none": (season_games(20, 5), None),
        "early_season": (season_games(5, 5), -120),
        "with_push": (
            [ss.Game(i, 1000 + i, date(2026, 11, 29) - timedelta(days=i), 2026, 1, 7, True,
                     2, 30.0, {"points": 19.5 if i % 4 == 0 else 25}, True, "PG")
             for i in range(12)],
            -130,
        ),
    }  # fmt: skip
    return {
        k: ss.score_prop(g, "points", 19.5, p, t(g), CFG) for k, (g, p) in cases.items()
    }


def _line_of_record_cases() -> dict:
    def r(book, line, over, under):
        return SimpleNamespace(book=book, line=line, over_price=over, under_price=under)

    sets = {
        "default_book_closest_to_even": [
            r("fanduel", 20.5, -150, 120), r("fanduel", 21.5, -105, -115), r("draftkings", 19.5, -110, -110),
        ],
        "no_default_modal_line": [
            r("draftkings", 20.5, -110, -110), r("betmgm", 20.5, -120, 100), r("caesars", 21.5, -110, -110),
        ],
        "reference_only": [r("pinnacle", 20.5, -110, -110)],
        "empty": [],
    }  # fmt: skip
    res = {}
    for k, obs in sets.items():
        line, row = sf.line_of_record(obs, "fanduel")
        res[k] = {"line": line, "row": None if row is None else vars(row)}
    return res


def _finder_rows(monkeypatch) -> list:
    w = tf.World(monkeypatch)
    for pid, name, stats in (
        (1, "Ann Alpha", {"points": 30.0}),  # clears over
        (2, "Bob Beta", {"points": 10.0}),  # clears under
        (3, "Cy Gamma", {"points": 20.0, "rebounds": 20.0}),  # sits on the line
    ):
        w.player(pid, name, stats=stats)
        w.line(name, line=20.5, over=-120, under=100)
        w.line(name, line=19.5, over=-160, under=130, book="draftkings")
    w.run(tf.NOW, grade=False)
    cols = [c.key for c in inspect(StreakPick).mapper.column_attrs]
    skip = {"id", "created_at", "updated_at"}
    rows = [{c: getattr(p, c) for c in cols if c not in skip} for p in w.picks()]
    return json.loads(json.dumps(rows, default=str))


def _dump(d) -> str:
    return json.dumps(d, sort_keys=True, indent=1, default=str) + "\n"


def test_nba_streak_outputs_match_golden(monkeypatch):
    got = {
        **_api_responses(monkeypatch),
        "score_prop": _score_prop_cases(),
        "line_of_record": _line_of_record_cases(),
        "finder_run_rows": _finder_rows(monkeypatch),
    }
    text = _dump(got)
    if os.environ.get("UPDATE_STREAK_GOLDEN") == "1":
        GOLDEN.write_text(text)
        return
    want = GOLDEN.read_text()
    if text != want:
        diff = "".join(
            list(
                difflib.unified_diff(
                    want.splitlines(1), text.splitlines(1), "golden", "now"
                )
            )[:200]
        )
        raise AssertionError("NBA streak output changed:\n" + diff)
