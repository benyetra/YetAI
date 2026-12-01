"""pred_nfl_player_games ETL: join rules, upsert, run() gates, schedule fallback, wiring."""

from datetime import date, datetime

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.data.celery_tasks import ADMIN_FIREABLE_TASKS
from app.models.predictions_models import NFLPlayerGame
from app.services.etl.nfl import update_player_games as upg
from app.tasks import etl_pipeline as ep

TASK = "app.tasks.etl_pipeline.nfl.player_games"


def game(season, week, home, away, gameday, gametime="13:00", **kw):
    return {
        "season": season,
        "week": week,
        "home_team": home,
        "away_team": away,
        "gameday": gameday,
        "gametime": gametime,
        "game_type": kw.pop("game_type", "REG"),
        **kw,
    }


def weekly(pid, team, week, season=2024, position="WR", **kw):
    return {
        "player_id": pid,
        "player_display_name": kw.pop("name", f"Player {pid}"),
        "position": position,
        "season": season,
        "week": week,
        "recent_team": team,
        "targets": 1,  # offensive usage, so the row is kept
        **kw,
    }


def build(weekly_recs, sched, snaps=(), **kw):
    return upg.build_rows(
        weekly_recs, upg.schedule_index(sched), upg.snap_index(snaps), **kw
    )


def test_date_kickoff_home_opponent():
    sched = [game(2024, 1, "KC", "BAL", "2024-09-05", "20:20")]
    rows, skipped = build(
        [weekly("a", "KC", 1), weekly("b", "BAL", 1)],
        sched,
    )
    by = {r["player_id"]: r for r in rows}
    assert skipped == 0
    assert by["a"]["game_date"] == date(2024, 9, 5)
    assert by["a"]["kickoff"] == datetime(2024, 9, 6, 0, 20)  # 20:20 EDT -> UTC
    assert (by["a"]["is_home"], by["a"]["opponent"]) == (True, "BAL")
    assert (by["b"]["is_home"], by["b"]["opponent"]) == (False, "KC")


def test_traded_player_gets_each_weeks_team():
    sched = [
        game(2024, 1, "KC", "BAL", "2024-09-05"),
        game(2024, 2, "DAL", "NO", "2024-09-15"),
    ]
    rows, _ = build([weekly("a", "BAL", 1), weekly("a", "DAL", 2)], sched)
    by = {r["week"]: r for r in rows}
    assert (by[1]["team"], by[1]["opponent"], by[1]["is_home"]) == ("BAL", "KC", False)
    assert (by[2]["team"], by[2]["opponent"], by[2]["is_home"]) == ("DAL", "NO", True)


def test_neutral_site_is_home_follows_nominal_home():
    sched = [game(2024, 4, "MIN", "NYJ", "2024-10-06", location="Neutral")]
    rows, _ = build([weekly("a", "MIN", 4), weekly("b", "NYJ", 4)], sched)
    by = {r["player_id"]: r["is_home"] for r in rows}
    assert by == {"a": None, "b": None}  # neither home nor away


def test_special_teams_only_dropped_blocker_with_snaps_kept():
    sched = [game(2024, 1, "KC", "BAL", "2024-09-05")]
    snaps = [
        {"player_id": "te", "season": 2024, "week": 1, "offense_snaps": 30,
         "offense_pct": 0.5},
        {"player_id": "st", "season": 2024, "week": 1, "offense_snaps": 0,
         "offense_pct": 0.0},
    ]  # fmt: skip
    recs = [
        weekly("te", "KC", 1, position="TE", targets=0),
        weekly("st", "KC", 1, position="RB", targets=0),
        weekly("nosnap", "KC", 1, position="WR", targets=0),
    ]
    rows, _ = build(recs, sched, snaps)
    assert [r["player_id"] for r in rows] == ["te"]


def test_abbreviation_drift_joins_and_stores_schedule_set():
    sched = [
        game(2024, 1, "LA", "LV", "2024-09-08"),
        game(2024, 1, "LAC", "WAS", "2024-09-08"),
        game(2024, 1, "JAX", "ARI", "2024-09-08"),
    ]
    recs = [
        weekly("a", "LAR", 1),
        weekly("b", "OAK", 1),
        weekly("c", "SD", 1),
        weekly("d", "WSH", 1),
        weekly("e", "JAC", 1),
        weekly("f", "STL", 1),
    ]
    rows, skipped = build(recs, sched)
    by = {r["player_id"]: (r["team"], r["opponent"]) for r in rows}
    assert skipped == 0
    assert by == {
        "a": ("LA", "LV"),
        "b": ("LV", "LA"),
        "c": ("LAC", "WAS"),
        "d": ("WAS", "LAC"),
        "e": ("JAX", "ARI"),
        "f": ("LA", "LV"),
    }


def test_days_rest_schedule_computed_and_first_game():
    sched = [
        game(2024, 1, "KC", "BAL", "2024-09-05", home_rest=float("nan")),
        game(2024, 2, "KC", "CIN", "2024-09-15", home_rest=None),
        game(2024, 3, "KC", "ATL", "2024-09-22", home_rest=7),
        game(2024, 4, "KC", "LAC", "2024-09-29", home_rest=11),  # schedule value wins
    ]
    rows, _ = build([weekly("a", "KC", w) for w in (1, 2, 3, 4)], sched)
    rest = {r["week"]: r["days_rest"] for r in rows}
    assert rest == {1: None, 2: 10, 3: 7, 4: 11}


def test_snaps_scaling_absent_none_and_no_season_leak():
    snaps = [
        {
            "player_id": "a",
            "season": 2024,
            "week": 1,
            "offense_snaps": 50,
            "offense_pct": 0.8,
        },
        {
            "player_id": "b",
            "season": 2024,
            "week": 1,
            "offense_snaps": 40,
            "offense_pct": 64,
        },
        {
            "player_id": "c",
            "season": 2023,
            "week": 1,
            "offense_snaps": 40,
            "offense_pct": 0.5,
        },
    ]
    idx = upg.snap_index(snaps)
    assert idx[("a", 2024, 1)] == (50, 0.8)
    assert idx[("b", 2024, 1)] == (40, pytest.approx(0.64))
    sched = [game(2024, 1, "KC", "BAL", "2024-09-05")]
    rows, _ = build([weekly(p, "KC", 1) for p in "abcd"], sched, snaps)
    by = {r["player_id"]: r for r in rows}
    assert by["a"]["offense_pct"] == 0.8 and by["a"]["offense_snaps"] == 50
    assert by["b"]["offense_pct"] == pytest.approx(0.64)
    assert by["c"]["offense_pct"] is None and by["c"]["offense_snaps"] is None
    assert by["d"]["offense_pct"] is None  # absent is None, not 0


def test_post_rows_have_distinct_keys():
    sched = [
        game(2024, w, "KC", "BAL", f"2025-01-{d:02d}", game_type=t)
        for w, d, t in ((19, 11, "WC"), (20, 18, "DIV"), (21, 26, "CON"), (22, 9, "SB"))
    ] + [game(2024, 18, "KC", "DEN", "2025-01-05")]
    rows, _ = build([weekly("a", "KC", w) for w in (18, 19, 20, 21, 22)], sched)
    assert {r["week"]: r["season_type"] for r in rows} == {
        18: "REG",
        19: "POST",
        20: "POST",
        21: "POST",
        22: "POST",
    }
    assert len({(r["player_id"], r["season"], r["week"]) for r in rows}) == 5


def test_field_cleaning_and_filtering():
    sched = [game(2024, 1, "KC", "BAL", "2024-09-05")]
    recs = [
        weekly(
            "qb",
            "KC",
            1,
            position="QB",
            name="Pat QB",
            attempts=30,
            passing_yards=float("nan"),
            receptions=0,
            targets=0,
            receiving_yards=0.0,
        ),
        weekly("k", "KC", 1, position="K", targets=0),
        weekly("lb", "KC", 1, position="LB", targets=0),
        weekly("ghost", "KC", 9),  # no schedule game
    ]
    rows, skipped = build(recs, sched)
    assert [r["player_id"] for r in rows] == ["qb"] and skipped == 1
    r = rows[0]
    assert r["headshot_url"] is None  # column missing
    assert r["player_name"] == "Pat QB"
    assert r["passing_yards"] is None and r["rushing_yards"] is None  # NaN / absent
    assert r["receptions"] == 0 and r["targets"] == 0 and r["receiving_yards"] == 0.0
    assert r["attempts"] == 30


def test_two_way_player_with_offensive_usage_keeps_row():
    sched = [game(2026, 1, "JAX", "CAR", "2026-09-13")]
    recs = [
        weekly("hunter", "JAX", 1, season=2026, position="CB", targets=2, carries=1),
        weekly("cb", "JAX", 1, season=2026, position="CB", targets=0, carries=0),
    ]
    rows, _ = build(recs, sched)
    assert [(r["player_id"], r["position"]) for r in rows] == [("hunter", "CB")]


def test_weeks_filter():
    sched = [
        game(2024, 1, "KC", "BAL", "2024-09-05"),
        game(2024, 2, "KC", "CIN", "2024-09-15"),
    ]
    rows, _ = build([weekly("a", "KC", 1), weekly("a", "KC", 2)], sched, weeks={2})
    assert [r["week"] for r in rows] == [2]


# --- upsert -----------------------------------------------------------------------


@pytest.fixture
def db():
    engine = sa.create_engine("sqlite://")
    NFLPlayerGame.__table__.create(engine)
    with Session(engine) as session:
        yield session


def sample_rows(n):
    sched = [
        game(2024, w, "KC", "BAL", f"2024-09-{w + 4:02d}") for w in range(1, n + 1)
    ]
    recs = [
        weekly("a", "KC", w, receiving_yards=10.0 * w, targets=w)
        for w in range(1, n + 1)
    ]
    rows, _ = build(recs, sched)
    return rows


def test_upsert_insert_skip_update_dry_run(db):
    rows = sample_rows(4)
    assert upg.upsert_rows(db, rows, dry_run=True) == {
        "inserted": 4,
        "updated": 0,
        "skipped": 0,
    }
    assert db.query(NFLPlayerGame).count() == 0
    assert upg.upsert_rows(db, rows) == {"inserted": 4, "updated": 0, "skipped": 0}
    assert upg.upsert_rows(db, rows) == {"inserted": 0, "updated": 0, "skipped": 4}
    changed = [dict(r) for r in rows]
    changed[2]["receiving_yards"] = 99.0
    assert upg.upsert_rows(db, changed, dry_run=True)["updated"] == 1
    assert upg.upsert_rows(db, changed) == {"inserted": 0, "updated": 1, "skipped": 3}
    got = db.query(NFLPlayerGame).filter_by(week=3).one()
    assert got.receiving_yards == 99.0
    assert db.query(NFLPlayerGame).count() == 4


def test_upsert_batches(db, monkeypatch):
    monkeypatch.setattr(upg, "BATCH_SIZE", 3)
    calls = []
    real = db.execute
    monkeypatch.setattr(
        db, "execute", lambda stmt, *a, **k: calls.append(stmt) or real(stmt, *a, **k)
    )
    assert upg.upsert_rows(db, sample_rows(7))["inserted"] == 7
    assert db.query(NFLPlayerGame).count() == 7
    assert len([c for c in calls if isinstance(c, sa.sql.dml.Insert)]) == 3


# --- run() --------------------------------------------------------------------------


def test_run_never_raises_when_loaders_raise(monkeypatch, db):
    def boom(season):
        raise RuntimeError("down")

    monkeypatch.setattr(upg, "load_season_inputs", boom)
    out = upg.run([2024], db=db)
    assert out["status"] == "error"
    assert out["seasons"][2024]["status"] == "error"


def test_run_offseason_gate_and_explicit_seasons(monkeypatch, db):
    import app.services.odds_api_service as odds

    monkeypatch.setattr(odds, "sport_in_season", lambda key, **k: False)
    monkeypatch.setattr(upg, "load_season_inputs", lambda s: ([], None, []))
    assert upg.run(db=db) == {"status": "skipped", "reason": "offseason"}
    out = upg.run([2024], db=db)  # explicit seasons bypass the gate
    assert out["status"] == "no_data"  # nflverse down is not reported as ok
    assert out["seasons"][2024]["status"] == "no_data"


@pytest.mark.parametrize(
    "current,expected",
    [(13, {11, 12, 13}), (1, {1}), (18, {16, 17, 18, 19, 20, 21, 22})],
)
def test_run_default_weeks_window(monkeypatch, db, current, expected):
    import app.services.etl.nfl.nfl_common as common
    import app.services.odds_api_service as odds

    monkeypatch.setattr(odds, "sport_in_season", lambda key, **k: True)
    monkeypatch.setattr(common, "get_current_nfl_week", lambda *a, **k: current)
    monkeypatch.setattr(common, "get_nfl_season", lambda: 2026)
    seen = {}

    def fake_update(db_, season, *, weeks=None, **k):
        seen[season] = weeks
        return {"status": "ok"}

    monkeypatch.setattr(upg, "update_season", fake_update)
    assert upg.run(db=db)["status"] == "ok"
    assert seen == {2026: expected}


# --- schedule loader fallback -------------------------------------------------------


def test_load_schedule_rows_falls_back_to_parquet(monkeypatch):
    import sys
    import types

    import pandas as pd

    from app.services.etl.nfl import recv_yds_usage as usage

    def bad(_):
        raise OSError("404")

    fake = types.ModuleType("nfl_data_py")
    fake.import_schedules = bad
    monkeypatch.setitem(sys.modules, "nfl_data_py", fake)
    frame = pd.DataFrame(
        [
            {"season": 2024, "week": 1, "home_team": "KC"},
            {"season": 2023, "week": 1, "home_team": "DET"},
        ]
    )
    from app.services.etl.nfl import schedule_source as ss

    seen = []
    monkeypatch.setattr(ss, "_fetch_release_bytes", lambda t: seen.append(1) or b"x")
    monkeypatch.setattr(pd, "read_parquet", lambda buf: frame)
    rows = usage.load_schedule_rows(2024)
    assert seen == [1]
    assert [r["home_team"] for r in rows] == ["KC"]

    # A working import is returned as-is (even empty): no network fallback.
    seen.clear()
    fake.import_schedules = lambda years: frame.iloc[0:0]
    assert usage.load_schedule_rows(2024) == []
    assert seen == []


# --- backfill coverage ----------------------------------------------------------------


def test_coverage_flags_short_team_games():
    from scripts.nfl_streak_backfill import coverage

    def r(pid, pos, team, week=1):
        return {
            "season": 2024, "week": week, "team": team, "position": pos,
            "player_id": pid, "offense_pct": 0.5, "days_rest": 7, "headshot_url": None,
        }  # fmt: skip

    rows = [r("q1", "QB", "KC")] + [r(f"w{i}", "WR", "KC") for i in range(3)]  # healthy
    rows += [r("w9", "WR", "BAL"), r("w8", "WR", "BAL"), r("w7", "WR", "BAL")]  # no QB
    rows += [r("q2", "QB", "DEN"), r("w6", "WR", "DEN")]  # too few others
    out = coverage(rows)[2024]
    assert out["team_games"] == 3
    assert out["suspicious"] == ["w1 BAL (QB 0, others 3)", "w1 DEN (QB 1, others 1)"]


# --- Celery wiring ----------------------------------------------------------------------


def test_task_wired_in_actuals_non_critical_and_fireable():
    actuals = next(tasks for phase, tasks in ep.NFL_PHASES if phase == "actuals")
    assert TASK in [t.name for t in actuals]
    assert TASK not in ep.CRITICAL_PIPELINE_TASKS
    assert ADMIN_FIREABLE_TASKS[TASK] == 900.0
