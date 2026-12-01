"""NFL Streak Finder wiring: phases, beat, admin catalogs, never-raise task."""

import sys
import types

from app.celery_app import celery_app
from app.data.celery_tasks import ADMIN_FIREABLE_TASKS, PIPELINE_ENQUEUE_CATALOG
from app.tasks import etl_pipeline as ep

NAME = "app.tasks.etl_pipeline.nfl.streak_finder"


def _names(phases):
    return [t.name for _, tasks in phases for t in tasks]


def test_task_is_the_last_phase_of_both_runs_and_not_critical():
    for phases in (ep.NFL_PHASES, ep.NFL_GAMEDAY_AVAILABILITY_PHASES):
        assert phases[-1] == ("streak_finder", [ep.nfl_streak_finder])
        assert _names(phases)[-1] == NAME
    assert NAME not in ep.CRITICAL_PIPELINE_TASKS


def test_beat_entry_tue_to_sat_1130():
    e = celery_app.conf.beat_schedule["nfl-streak-finder"]
    assert e["task"] == NAME
    s = e["schedule"]
    assert s._orig_hour == 11 and s._orig_minute == 30
    assert s.day_of_week == {2, 3, 4, 5, 6}
    assert e["options"] == {"expires": 3600}


def test_admin_catalogs():
    assert ADMIN_FIREABLE_TASKS[NAME] == 600.0
    (entry,) = [e for e in PIPELINE_ENQUEUE_CATALOG if e["task_name"] == NAME]
    assert entry["label"] == "NFL Streak Finder" and entry["sport"] == "nfl"
    assert entry["timeout_s"] == ADMIN_FIREABLE_TASKS[NAME]


def test_task_returns_error_dict_when_run_raises(monkeypatch):
    def boom():
        raise RuntimeError("x")

    fake = types.ModuleType("app.services.etl.nfl.streak_finder")
    fake.run = boom
    monkeypatch.setitem(sys.modules, "app.services.etl.nfl.streak_finder", fake)
    assert ep.nfl_streak_finder.run() == {"status": "error", "error": "RuntimeError: x"}
    fake.run = lambda: {"status": "ok"}
    assert ep.nfl_streak_finder.run() == {"status": "ok"}
