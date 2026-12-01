"""ETL writes team_id / position and never erases them with a payload that lacks pos."""

from datetime import date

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
