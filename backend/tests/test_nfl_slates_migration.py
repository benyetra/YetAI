"""pred_nfl_slates migration + slate_store: one head, model == migration, upsert / load / open."""

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy.orm import sessionmaker

from app.models.predictions_models import NFLSlate
from app.services.etl.nfl import slate_store as ss

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "alembic/versions/20261201_nfl_slates.py"
GAME = {"home": "PHI", "away": "DAL", "gameday": "2026-12-06", "kickoff": "2026-12-06T18:00:00+00:00",
        "home_rest": 7, "away_rest": 7, "neutral": False}  # fmt: skip


def _mig():
    spec = importlib.util.spec_from_file_location("nfl_slates_mig", PATH)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    return mig


def test_chain_single_head_and_id_length():
    mig = _mig()
    assert mig.revision == "20261201_nfl_slates" and len(mig.revision) <= 32
    assert mig.down_revision == "20261201_nfl_streak_picks"
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1  # later migrations may build on this one
    assert mig.revision in {r.revision for r in script.walk_revisions("base", heads[0])}


def test_model_matches_migration_unique_week_and_downgrade_drops_table():
    mig = _mig()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mig.upgrade()
            mig.upgrade()  # re-runnable
        insp = sa.inspect(conn)
        assert {c["name"] for c in insp.get_columns(mig.TABLE)} == set(
            NFLSlate.__table__.columns.keys()
        )
        assert insp.get_unique_constraints(mig.TABLE)[0]["column_names"] == [
            "season",
            "week",
        ]
        with Operations.context(MigrationContext.configure(conn)):
            mig.downgrade()
        assert mig.TABLE not in sa.inspect(conn).get_table_names()


def _db():
    e = sa.create_engine("sqlite://")
    NFLSlate.__table__.create(e)
    return sessionmaker(bind=e)()


def test_save_upserts_and_load_returns_the_newest():
    db = _db()
    assert ss.load_slate(db) is None
    ss.save_slate(db, 2026, 12, [GAME])
    ss.save_slate(db, 2026, 13, [GAME])
    ss.save_slate(db, 2026, 13, [GAME, {**GAME, "home": "KC", "away": "LV"}])  # upsert
    assert db.query(NFLSlate).count() == 2
    assert len(ss.load_slate(db)["games"]) == 2 and ss.load_slate(db)["week"] == 13
    assert ss.load_slate(db, 2026, 12)["week"] == 12 and ss.load_slate(db, 2025) is None
    ss.record_run(
        db, 2026, 13, "reported", datetime(2026, 12, 2, 15, tzinfo=timezone.utc)
    )
    s = ss.load_slate(db, 2026, 13)
    assert s["availability"] == "reported" and s["last_run_at"] is not None
    ss.save_slate(db, 2026, 13, [GAME])  # a reload keeps the run's availability
    assert ss.load_slate(db, 2026, 13)["availability"] == "reported"


def test_open_week_and_latest_open():
    db = _db()
    ss.save_slate(db, 2026, 12, [{**GAME, "gameday": "2026-11-29", "kickoff": None}])
    ss.save_slate(db, 2026, 13, [GAME])
    before = datetime(2026, 12, 6, 17, 0, tzinfo=timezone.utc)
    after = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)
    assert ss.open_week(ss.load_slate(db), before) and not ss.open_week(
        ss.load_slate(db), after
    )
    assert ss.latest_open(db, before)["week"] == 13
    assert ss.latest_open(db, after) is None  # week 12 (no kickoff time) is also over
    day = datetime(2026, 11, 29, 20, 0, tzinfo=timezone.utc)
    assert (
        ss.kicked_off({"gameday": "2026-11-29", "kickoff": None}, day) is False
    )  # day not over
