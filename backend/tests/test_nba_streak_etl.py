"""ETL writes team_id / position and never erases them with a payload that lacks pos."""

from datetime import date, timedelta

import pytest

from app.models.predictions_models import RecentGames
from app.services.etl.nba import update_recent_games as urg
from tests.test_nba_recent_games_identity import AWAY_API, HOME_API, db  # noqa: F401


def _run(monkeypatch, line):
    game = {
        "id": 900,
        "league": "standard",
        "date": {"start": "2026-11-10T00:30:00Z"},
        "teams": {"home": {"id": HOME_API}, "visitors": {"id": AWAY_API}},
    }
    base = {
        "player": {"id": 7, "firstname": "P", "lastname": "7"},
        "min": "30",
        "points": 10,
    }

    def fake(endpoint, params=None):
        return {"response": [game] if endpoint == "games" else [{**base, **line}]}

    monkeypatch.setattr(urg, "api_request", fake)
    urg._process_day(date(2026, 11, 9))


def test_team_id_and_position_written(db, monkeypatch):
    _run(monkeypatch, {"team": {"id": HOME_API}, "pos": " pg "})
    row = db.query(RecentGames).one()
    assert (row.team_id, row.position) == (10, "PG")


def test_missing_pos_is_null_and_does_not_erase_on_rerun(db, monkeypatch):
    _run(monkeypatch, {"team": {"id": AWAY_API}})
    row = db.query(RecentGames).one()
    assert (row.team_id, row.position) == (20, None)
    _run(monkeypatch, {"team": {"id": AWAY_API}, "pos": "C"})
    assert db.query(RecentGames).one().position == "C"
    _run(monkeypatch, {"team": {"id": AWAY_API}})
    row = db.query(RecentGames).one()
    assert row.position == "C" and row.team_id == 20


def test_unmapped_team_is_none_not_zero(db, monkeypatch):
    _run(monkeypatch, {"team": {"id": 99}, "pos": "x" * 20})
    row = db.query(RecentGames).one()
    assert row.team_id is None and row.position == "X" * 8


@pytest.mark.parametrize(
    "start, filed",
    [
        ("2026-11-10T00:30:00Z", date(2026, 11, 9)),
        # Queried by UTC date: a 7:30 pm ET tip on the 8th comes back under the 9th.
        ("2026-11-09T00:30:00Z", date(2026, 11, 8)),
    ],
)
def test_process_day_fills_started_and_days_rest(db, monkeypatch, start, filed):
    game = {
        "id": 901,
        "league": "standard",
        "date": {"start": start},
        "teams": {"home": {"id": HOME_API}, "visitors": {"id": AWAY_API}},
    }
    # Six home players; API-Sports gives `pos` to the five starters only.
    lines = [
        {
            "player": {"id": pid, "firstname": "P", "lastname": str(pid)},
            "team": {"id": HOME_API},
            "min": str(40 - pid),
            "points": 10,
            **({"pos": "G"} if pid <= 5 else {}),
        }
        for pid in range(1, 7)
    ]

    def fake(endpoint, params=None):
        return {"response": [game] if endpoint == "games" else lines}

    monkeypatch.setattr(urg, "api_request", fake)
    db.add(
        RecentGames(
            player_id=1,
            game_date=filed - timedelta(days=1),
            opponent_team_id=30,
            minutes=30.0,
        )
    )
    db.commit()
    urg._process_day(date(2026, 11, 9))
    rows = {r.player_id: r for r in db.query(RecentGames).filter_by(api_game_id=901)}
    assert rows[1].game_date == filed
    assert [rows[p].started for p in range(1, 7)] == [True] * 5 + [False]
    assert rows[1].days_rest == 1 and rows[2].days_rest is None
