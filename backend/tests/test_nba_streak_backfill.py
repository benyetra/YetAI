"""nba_streak_backfill: dry run writes nothing, --apply writes."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.predictions_models import RecentGames
from scripts import nba_streak_backfill as script


@pytest.fixture
def session_factory(monkeypatch):
    engine = create_engine(
        "sqlite://", poolclass=__import__("sqlalchemy").pool.StaticPool
    )
    RecentGames.__table__.create(engine)
    Session = sessionmaker(bind=engine)
    s = Session()
    for i in range(6):
        s.add(
            RecentGames(
                player_id=i,
                game_date=date(2026, 11, 3),
                opponent_team_id=2,
                home_game=True,
                minutes=30 - i,
            )
        )
        s.add(
            RecentGames(
                player_id=50 + i,
                game_date=date(2026, 11, 3),
                opponent_team_id=1,
                home_game=False,
                minutes=30 - i,
            )
        )
    s.commit()
    s.close()
    import app.core.database as database

    monkeypatch.setattr(database, "SessionLocal", Session)
    monkeypatch.setattr("scripts._bootstrap_env.bootstrap_env", lambda **k: None)
    monkeypatch.setattr("scripts._bootstrap_env.ensure_database_url", lambda **k: None)
    monkeypatch.setattr(
        "scripts._db_script_guard.assert_not_local_default_db", lambda: None
    )
    return Session


def filled(Session):
    s = Session()
    try:
        return s.query(RecentGames).filter(RecentGames.team_id.isnot(None)).count()
    finally:
        s.close()


def test_dry_run_is_default_and_writes_nothing(session_factory, capsys):
    assert script.main([]) == 0
    assert filled(session_factory) == 0
    out = capsys.readouterr().out
    assert "would fill 12" in out and "nothing written" in out


def test_apply_writes(session_factory, capsys):
    assert script.main(["--apply"]) == 0
    assert filled(session_factory) == 12
    assert "100.0%" in capsys.readouterr().out
