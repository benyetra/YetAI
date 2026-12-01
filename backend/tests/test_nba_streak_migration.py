"""Streak context migration: chained after game best price, re-runnable, reversible."""

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic/versions/20261130_recent_games_streak_cols.py"
)
NEW = {"team_id", "started", "days_rest", "position"}


def _mig():
    spec = importlib.util.spec_from_file_location("streak_cols_mig", PATH)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    return mig


def _cols(conn):
    return {c["name"] for c in sa.inspect(conn).get_columns("pred_recent_games")}


def test_chain_and_model_columns():
    from app.models.predictions_models import RecentGames

    assert _mig().down_revision == "20261118_game_best_price"
    cols = RecentGames.__table__.columns
    assert NEW <= set(cols.keys())
    assert isinstance(cols["team_id"].type, sa.Integer)
    assert isinstance(cols["started"].type, sa.Boolean)
    assert isinstance(cols["days_rest"].type, sa.SmallInteger)
    assert (
        isinstance(cols["position"].type, sa.String)
        and cols["position"].type.length == 8
    )
    assert all(cols[c].nullable for c in NEW)


def test_sqlite_upgrade_is_rerunnable_and_downgrade_removes_columns():
    mig = _mig()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(
            sa.text("CREATE TABLE pred_recent_games (id INTEGER, team_id INTEGER)")
        )
        with Operations.context(MigrationContext.configure(conn)):
            mig.upgrade()
            mig.upgrade()
        assert NEW <= _cols(conn)
        with Operations.context(MigrationContext.configure(conn)):
            mig.downgrade()
        assert _cols(conn) == {"id"}
