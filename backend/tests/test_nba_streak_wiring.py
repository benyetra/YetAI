"""Streak Finder wiring: phases, beat, admin catalogs, never-raise task, model + migration."""

import importlib.util
import sys
import types
from datetime import date, datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy.orm import Session

from app.celery_app import celery_app
from app.core.database import Base
from app.data.celery_tasks import ADMIN_FIREABLE_TASKS, PIPELINE_ENQUEUE_CATALOG
from app.models.predictions_models import StreakPick
from app.tasks import etl_pipeline as ep

NAME = "app.tasks.etl_pipeline.nba.streak_finder"
BACKEND = Path(__file__).resolve().parents[1]
REV = "20261130_nba_streak_picks"


def _names(phases):
    return [t.name for _, tasks in phases for t in tasks]


def test_task_is_the_last_phase_of_both_runs_and_not_critical():
    for phases in (ep.NBA_PHASES, ep.NBA_PREGAME_PHASES):
        assert phases[-1] == ("streak_finder", [ep.nba_streak_finder])
        assert _names(phases)[-1] == NAME
    assert NAME not in ep.CRITICAL_PIPELINE_TASKS


def test_beat_entry_at_1030():
    e = celery_app.conf.beat_schedule["nba-streak-finder"]
    assert e["task"] == NAME
    assert e["schedule"]._orig_hour == 10 and e["schedule"]._orig_minute == 30
    assert e["options"] == {"expires": 3600}


def test_admin_catalogs():
    assert ADMIN_FIREABLE_TASKS[NAME] == 600.0
    (entry,) = [e for e in PIPELINE_ENQUEUE_CATALOG if e["task_name"] == NAME]
    assert entry["label"] == "NBA Streak Finder" and entry["sport"] == "nba"
    assert entry["timeout_s"] == ADMIN_FIREABLE_TASKS[NAME]


def test_task_returns_error_dict_when_run_raises(monkeypatch):
    def boom():
        raise RuntimeError("x")

    fake = types.ModuleType("app.services.etl.nba.streak_finder")
    fake.run = boom
    monkeypatch.setitem(sys.modules, "app.services.etl.nba.streak_finder", fake)
    assert ep.nba_streak_finder.run() == {
        "status": "error",
        "error": "RuntimeError: x",
    }
    fake.run = lambda: {"status": "ok"}
    assert ep.nba_streak_finder.run() == {"status": "ok"}


def test_one_head_and_chain():
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    assert len(script.get_heads()) == 1  # later builds stack on top
    assert script.get_revision(REV).down_revision == "20261130_recent_games_streak"
    assert (
        script.get_revision("20261130_recent_games_streak").down_revision
        == "20261118_game_best_price"
    )


def test_migration_up_down_on_sqlite_and_model_roundtrip():
    rev = ScriptDirectory.from_config(
        Config(str(BACKEND / "alembic.ini"))
    ).get_revision(REV)
    spec = importlib.util.spec_from_file_location(REV, rev.path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        ops = Operations(MigrationContext.configure(conn))
        with Operations.context(ops.migration_context):
            mod.upgrade()
        insp = sa.inspect(conn)
        assert {c["name"] for c in insp.get_columns(mod.TABLE)} == set(
            StreakPick.__table__.columns.keys()
        )
        assert {i["name"] for i in insp.get_indexes(mod.TABLE)} >= {
            n for n, _ in mod.INDEXES
        }
        with Session(conn) as s:
            s.add(
                StreakPick(
                    game_date=date(2026, 11, 30),
                    run_at=datetime(2026, 11, 30, 15, tzinfo=timezone.utc),
                    player_id=1,
                    market="points",
                    side="over",
                    tier="strict",
                    rank_score=123456789012345,
                    filters={"a": 1},
                )
            )
            s.flush()
            row = s.query(StreakPick).one()
            assert row.rank_score == 123456789012345 and row.filters == {"a": 1}
        with Operations.context(ops.migration_context):
            mod.downgrade()
        assert mod.TABLE not in sa.inspect(conn).get_table_names()


def test_model_table_is_registered():
    assert Base.metadata.tables["pred_nba_streak_picks"] is StreakPick.__table__
