"""Streak backtest: point-in-time (no look-ahead), grading, Wilson, host guard, modes, holdout."""

import sys
import types
from argparse import Namespace
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.models.predictions_models import OddsLineSnapshot, RecentGames, TeamRoster
from app.services import odds_snapshots as snaps
from app.services.etl.nba.streak_config import load_config
from app.services.fair_price.backtest import NAME_TABLES, wilson
from scripts import nba_streak_backtest as bt

BOS, NYK = 1610612738, 1610612752
SLOTS = ("PG", "SG", "SF", "PF", "C")
START = date(2026, 11, 1)
N_DAYS = 24  # box days START .. START+23; props on the last 3 days
LAST = START + timedelta(days=N_DAYS - 1)
CFG = load_config()


@pytest.fixture(autouse=True)
def stub_positions(monkeypatch):
    """Deterministic stand-in for streak-data's _positions (real module may not be merged)."""
    m = types.ModuleType("app.services.etl.nba._positions")
    m.position_slots = lambda t: (t,) if t in SLOTS else ()
    m.assign_lineup_slots = lambda ps: {
        p["player_id"]: p["position"] for p in ps if p["position"] in SLOTS
    }
    monkeypatch.setitem(sys.modules, "app.services.etl.nba._positions", m)


def _row(pid, d, team, opp, game, started, pts, minutes=30.0):
    return RecentGames(
        player_id=pid, game_date=d, opponent_team_id=opp, team_id=team, started=started,
        points=pts, rebounds=5.0, assists=5.0, minutes=minutes, home_game=team == NYK,
        api_game_id=game, position=None,
    )  # fmt: skip


def _quote(db, event, tip, name, line, over, under, seen):
    """A prop quote written as production writes it (Odds API payload -> record_rows)."""
    out = [{"name": n, "description": name, "price": pr, "point": line}
           for n, pr in (("Over", over), ("Under", under))]  # fmt: skip
    payload = {
        "id": event, "commence_time": tip.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "home_team": "New York Knicks", "away_team": "Boston Celtics",
        "bookmakers": [{"key": "fanduel", "markets": [{"key": "player_points", "outcomes": out}]}],
    }  # fmt: skip
    snaps.record_rows(db, snaps.parse_payload("basketball_nba", payload), now=seen)


def make_db(prop_days=3, pts=25.0):
    engine = create_engine("sqlite://")
    for m in (RecentGames, TeamRoster, OddsLineSnapshot):
        m.__table__.create(engine)
    db = sessionmaker(bind=engine)()
    for t in NAME_TABLES:
        if t != "pred_team_roster":
            db.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {t} (player_id int, player_name text)"
                )
            )
    for i, slot in enumerate(SLOTS):
        for pid, team, nm in (
            (1 + i, BOS, f"Bos Player{i}"),
            (101 + i, NYK, f"Nyk Player{i}"),
        ):
            db.add(TeamRoster(team_id=team, player_id=pid, player_name=nm, position=slot,
                              last_updated=datetime(2026, 11, 1)))  # fmt: skip
    for k in range(N_DAYS):
        d = START + timedelta(days=k)
        for i in range(5):
            db.add(_row(1 + i, d, BOS, NYK, 500 + k, True, pts if i == 0 else 8.0))
            db.add(_row(101 + i, d, NYK, BOS, 500 + k, True, 12.0))
    for k in range(N_DAYS - prop_days, N_DAYS):
        d = START + timedelta(days=k)
        seen = datetime.combine(d, datetime.min.time()) + timedelta(
            hours=10
        )  # 05:00 ET
        _quote(
            db,
            f"e{k}",
            seen + timedelta(hours=12),
            "Bos Player0",
            24.5,
            -120,
            100,
            seen,
        )
    db.commit()
    return db


def args(**kw):
    d = dict(start=LAST - timedelta(days=2), end=LAST, line_time="12:00", t_minus=None,
             holdout_days=1, four_filter=False, sensitivity=None)  # fmt: skip
    d.update(kw)
    return Namespace(**d)


def run(db, **kw):
    a = args(**kw)
    rows, cov, _ = bt.run_backtest(db, a, CFG, ["points"])
    return rows, cov


GRADE_KEYS = {"actual", "result", "units"}


def picks(rows, upto=None):
    return [
        {k: v for k, v in r.items() if k not in GRADE_KEYS}
        for r in rows
        if upto is None or r["date"] <= upto.isoformat()
    ]


def test_no_look_ahead():
    db = make_db()
    base, _ = run(db)
    assert len(base) == 3
    cut = LAST - timedelta(days=1)  # D
    for r in db.query(RecentGames).filter(RecentGames.game_date >= cut):
        r.points = 0.0  # mutate box rows on D and after
        r.minutes = 31.0
    db.add(_row(999, cut, BOS, NYK, 9999, True, 40.0))  # add rows on D and after
    db.add(_row(1, LAST + timedelta(days=1), BOS, NYK, 9998, True, 0.0))
    db.commit()
    again, _ = run(db)
    assert picks(again, cut) == picks(base, cut)
    assert picks(again, cut)  # non-vacuous
    assert [r["result"] for r in again if r["date"] == cut.isoformat()] != [
        r["result"] for r in base if r["date"] == cut.isoformat()
    ]  # grading, by contrast, does read D


def test_grading_and_units():
    db = make_db()  # history 25 pts -> over kept; line 24.5; actual 25 -> hit at -120
    rows, _ = run(db)
    r = rows[-1]
    assert (r["side"], r["line"], r["price"], r["result"], r["actual"]) == (
        "over",
        24.5,
        -120,
        "hit",
        25.0,
    )
    assert r["units"] == pytest.approx(100 / 120)
    assert r["book"] == "fanduel" and r["mode"] == "5-filter"
    db.query(OddsLineSnapshot).update({"line": 25.0})
    db.commit()
    assert run(db)[0][-1]["result"] == "push" and run(db)[0][-1]["units"] == 0.0
    db.query(OddsLineSnapshot).update({"line": 24.5})
    db.query(RecentGames).filter(
        RecentGames.player_id == 1, RecentGames.game_date == LAST
    ).delete()
    db.commit()
    last = run(db)[0][-1]  # no box row on the day -> void, not a loss
    assert last["result"] == "void" and last["units"] is None
    s = bt.summarize(run(db)[0])
    assert s["void"] == 1 and s["hits"] == 2


def test_wilson_known_values():
    lo, hi = wilson(9, 10)
    assert (round(lo, 3), round(hi, 3)) == (0.596, 0.982)
    assert wilson(0, 0) == (None, None)
    s = bt.summarize(
        [{"result": "hit", "units": 1.0, "edge": 0.1, "implied_prob": 0.5, "date": "d"}]
        * 10
    )
    assert s["hit_rate"] == 1.0 and s["hi"] == pytest.approx(1.0) and s["roi"] == 1.0


def test_host_guard():
    with pytest.raises(bt.Stop) as e:
        bt.check_db_host("postgresql://u:p@db.prod.example.com:5432/x", False)
    assert e.value.code == 2
    bt.check_db_host("postgresql://u:p@db.prod.example.com:5432/x", True)
    bt.check_db_host("postgresql://u@localhost/x", False)
    bt.check_db_host("postgresql://u@127.0.0.1/x", False)
    bt.check_db_host("sqlite:////tmp/x.db", False)


def test_four_filter_marks_position_off():
    db = make_db()
    five, _ = run(db)
    four, _ = run(db, four_filter=True)
    assert {r["mode"] for r in five} == {"5-filter"}
    assert {r["mode"] for r in four} == {"4-filter"}
    assert {r["position_status"] for r in four} == {"off"}
    assert {r["position_status"] for r in five} != {"off"}


def test_missing_position_module_counts_off(monkeypatch):
    monkeypatch.setitem(
        sys.modules, "app.services.etl.nba._positions", None
    )  # import -> ImportError
    rows, cov = run(make_db())
    assert cov["position_off_module_missing"] == 3
    assert {r["mode"] for r in rows} == {"4-filter"}


def test_holdout_split():
    rows = [{"date": (LAST - timedelta(days=i)).isoformat()} for i in range(5)]
    train, hold = bt.split_holdout(rows, LAST, 2)
    assert [r["date"] for r in hold] == [
        LAST.isoformat(),
        (LAST - timedelta(days=1)).isoformat(),
    ]
    assert len(train) == 3
    assert bt.split_holdout(rows, LAST, 0) == (rows, [])


def test_report_and_unmatched(tmp_path):
    db = make_db()
    _quote(
        db,
        "x",
        datetime(2026, 11, 24, 22),
        "Nobody Known",
        9.5,
        -110,
        -110,
        datetime(2026, 11, 24, 10),
    )
    db.commit()
    a = args(sensitivity=[0.85])
    rows, cov, sens = bt.run_backtest(db, a, CFG, ["points"])
    assert cov["unmatched_distinct"] == 1 and len(rows) == 3
    md = bt.build_report(a, CFG, "cfg.json", rows, cov, ["points"], sens)
    for needle in (CFG.config_version, "5 filters", "Held-out final 1 days", "Coverage",
                   "Sensitivity (not tuned; held-out month shown)", "Wilson"):  # fmt: skip
        assert needle in md


def test_matchup_games_found_without_api_game_ids_via_the_shared_helper():
    # real history leaves api_game_id NULL on many rows: the backtest must match the run's rule
    a, _ = run(make_db())
    db = make_db()
    db.query(RecentGames).update({"api_game_id": None})
    db.commit()
    b, _ = run(db)
    key = ("position_status", "position_hits", "position_games", "tier")
    assert [tuple(r[k] for k in key) for r in b] == [
        tuple(r[k] for k in key) for r in a
    ]
    assert b[0]["position_status"] == "pass" and b[0]["position_games"] > 0


def test_stale_history_is_skipped_and_counted():
    db = make_db()
    # Bos Player0's box rows stop; his team keeps playing >= max_missed games
    cut = LAST - timedelta(days=CFG.max_missed_team_games + 4)
    db.query(RecentGames).filter(
        RecentGames.player_id == 1, RecentGames.game_date > cut
    ).delete()
    db.commit()
    rows, cov = run(db)
    assert rows == [] and cov["stale_history"] == 3 and cov["stale_distinct"] == 1
    assert "Skipped for stale box history" in bt.build_report(
        args(), CFG, "cfg", rows, cov, ["points"]
    )
