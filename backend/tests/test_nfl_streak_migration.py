"""pred_nfl_streak_picks migration: chained after nfl player games, one head, reversible."""

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "alembic/versions/20261201_nfl_streak_picks.py"


def _mig():
    spec = importlib.util.spec_from_file_location("nfl_streak_picks_mig", PATH)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    return mig


def test_chain_single_head_and_id_length():
    mig = _mig()
    assert mig.revision == "20261201_nfl_streak_picks" and len(mig.revision) <= 32
    assert mig.down_revision == "20261201_nfl_player_games"
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    sd = ScriptDirectory.from_config(cfg)
    assert len(sd.get_heads()) == 1  # a later migration may chain after this one
    assert mig.revision in {r.revision for r in sd.walk_revisions()}


def test_model_matches_migration_on_sqlite_and_downgrade_drops_table():
    from app.models.predictions_models import NFLStreakPick

    mig = _mig()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mig.upgrade()
            mig.upgrade()  # re-runnable
        insp = sa.inspect(conn)
        cols = {c["name"] for c in insp.get_columns(mig.TABLE)}
        assert cols == set(NFLStreakPick.__table__.columns.keys())
        assert {"matchup_player_id", "team_id", "api_game_id"}.isdisjoint(cols)
        assert {i["name"] for i in insp.get_indexes(mig.TABLE)} == {
            n for n, _ in mig.INDEXES
        }
        uq = insp.get_unique_constraints(mig.TABLE)[0]
        assert uq["name"] == "uq_nfl_streak_pick_run"
        assert uq["column_names"] == [
            "season", "week", "player_id", "market", "run_at", "side", "tier",
        ]  # fmt: skip
        with Operations.context(MigrationContext.configure(conn)):
            mig.downgrade()
        assert mig.TABLE not in sa.inspect(conn).get_table_names()
