"""NFL streak backtest: point-in-time (no look-ahead), grading, report shape, host guard."""

from argparse import Namespace
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.predictions_models import NFLPlayerGame, OddsLineSnapshot
from app.services import odds_snapshots as snaps
from app.services.etl.nfl.streak_config import load_config
from scripts import nfl_streak_backtest as bt

CFG = load_config()
SEASON, LAST_WEEK = 2026, 10
MARKETS = ["receiving_yards", "anytime_td"]


def wk_date(w):
    return date(2026, 9, 10) + timedelta(days=7 * (w - 1))


def _row(pid, name, team, opp, season, week, yds, tds=1):
    d = date(season, 9, 10) + timedelta(days=7 * (week - 1))
    return NFLPlayerGame(
        player_id=pid, player_name=name, position="WR", season=season, week=week,
        season_type="REG", game_date=d, kickoff=datetime.combine(d, datetime.min.time()) + timedelta(hours=17),
        team=team, opponent=opp, is_home=team == "AAA", days_rest=7, targets=8, receptions=5,
        receiving_yards=yds, receiving_tds=tds, rushing_tds=0, offense_snaps=60, offense_pct=0.9,
    )  # fmt: skip


def make_db():
    engine = create_engine("sqlite://")
    for m in (NFLPlayerGame, OddsLineSnapshot):
        m.__table__.create(engine)
    db = sessionmaker(bind=engine)()
    for season in (2025, 2026):
        for w in range(1, 18 if season == 2025 else LAST_WEEK + 1):
            db.add(_row("00-1", "Wr One", "AAA", "BBB", season, w, 100.0))
            db.add(_row("00-2", "Wr Two", "BBB", "AAA", season, w, 60.0, tds=0))
    db.commit()
    return db


def args(**kw):
    d = dict(start=wk_date(LAST_WEEK), end=wk_date(LAST_WEEK), four_filter=False,
             synthetic_lines=True, t_minus=60, sensitivity=None)  # fmt: skip
    d.update(kw)
    return Namespace(**d)


def run(db, **kw):
    rows, cov, sens = bt.run_backtest(db, args(**kw), CFG, MARKETS)
    return rows, cov


GRADE = {"actual", "result", "units"}


def picks(rows):
    return [{k: v for k, v in r.items() if k not in GRADE} for r in rows]


def test_no_look_ahead():
    db = make_db()
    base, _ = run(db)
    assert len(base) == 4  # two players x two markets
    # mutate the replayed week's stats and add games after it: picks must not move
    for r in db.query(NFLPlayerGame).filter(
        NFLPlayerGame.week >= LAST_WEEK, NFLPlayerGame.season == SEASON
    ):
        r.receiving_yards, r.receiving_tds = 0.0, 0
    for w in (LAST_WEEK + 1, LAST_WEEK + 2):
        db.add(_row("00-1", "Wr One", "AAA", "BBB", SEASON, w, 0.0, tds=0))
        db.add(_row("00-2", "Wr Two", "BBB", "AAA", SEASON, w, 500.0))
    db.commit()
    again, _ = run(db)
    assert picks(again) == picks(base)
    assert [r["result"] for r in again] != [
        r["result"] for r in base
    ]  # grading does read the week


def test_synthetic_line_is_trailing_median_and_both_sides_scored():
    rows, _ = run(make_db())
    r = next(
        r for r in rows if (r["player_id"], r["market"]) == ("00-1", "receiving_yards")
    )
    assert (r["line"], r["price"], r["side"], r["tier"]) == (
        100.0,
        None,
        "over",
        "none",
    )
    assert r["result"] == "push"  # 100 yards on a 100 line: dropped, not a win
    assert next(x for x in rows if x["market"] == "anytime_td")["line"] == 0.5


def test_anytime_td_is_over_only_and_graded_on_rush_plus_receiving():
    rows, _ = run(make_db())
    r = next(
        r for r in rows if r["market"] == "anytime_td" and r["player_id"] == "00-1"
    )
    assert r["side"] == "over" and r["actual"] == 1.0 and r["result"] == "hit"


def _quote(db, market, name, line, over, under, seen, tip):
    out = [{"name": n, "description": name, "price": p, "point": line}
           for n, p in (("Yes" if market == "player_anytime_td" else "Over", over),
                        ("No" if market == "player_anytime_td" else "Under", under))]  # fmt: skip
    payload = {
        "id": f"e-{market}", "commence_time": tip.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "home_team": "A", "away_team": "B",
        "bookmakers": [{"key": "fanduel", "markets": [{"key": market, "outcomes": out}]}],
    }  # fmt: skip
    snaps.record_rows(
        db, snaps.parse_payload("americanfootball_nfl", payload), now=seen
    )


def test_priced_mode_uses_snapshot_at_cutoff_and_posted_price():
    db = make_db()
    tip = datetime.combine(wk_date(LAST_WEEK), datetime.min.time()) + timedelta(
        hours=17
    )
    _quote(
        db,
        "player_reception_yds",
        "Wr One",
        89.5,
        -120,
        100,
        tip - timedelta(hours=3),
        tip,
    )
    _quote(
        db,
        "player_reception_yds",
        "Wr One",
        70.5,
        -120,
        100,
        tip - timedelta(minutes=30),
        tip,
    )  # too late
    _quote(
        db,
        "player_anytime_td",
        "Wr One",
        None,
        -150,
        120,
        tip - timedelta(hours=3),
        tip,
    )
    db.commit()
    rows, _ = run(db, synthetic_lines=False)
    ry = next(r for r in rows if r["market"] == "receiving_yards")
    assert (ry["line"], ry["price"], ry["book"], ry["side"], ry["result"]) == (
        89.5,
        -120,
        "fanduel",
        "over",
        "hit",
    )
    assert ry["units"] == pytest.approx(100 / 120)
    td = next(r for r in rows if r["market"] == "anytime_td")
    assert (td["line"], td["price"], td["side"], td["result"]) == (
        0.5,
        -150,
        "over",
        "hit",
    )


def test_four_filter_marks_defense_tier_off():
    five, _ = run(make_db())
    four, _ = run(make_db(), four_filter=True)
    assert {r["mode"] for r in four} == {"4-filter"} and {
        r["position_status"] for r in four
    } == {"off"}
    assert {r["mode"] for r in five} == {"5-filter"} and {
        r["position_status"] for r in five
    } != {"off"}


def test_report_shape():
    a = args(sensitivity=[0.85])
    rows, cov, sens = bt.run_backtest(make_db(), a, CFG, MARKETS)
    md = bt.build_report(a, CFG, "cfg.json", rows, cov, MARKETS, sens, "the command")
    for needle in (CFG.config_version, "5 filters", "SYNTHETIC", "Count of opportunities, not a betting result",
                   "Opportunities by week", "Coverage", "Sensitivity (not tuned)", "Wilson", "the command"):  # fmt: skip
        assert needle in md


def test_host_guard(monkeypatch):
    with pytest.raises(bt.Stop) as e:
        bt.check_db_host("postgresql://u:p@db.prod.example.com:5432/x", False)
    assert e.value.code == 2
    bt.check_db_host("sqlite:////tmp/x.db", False)
    monkeypatch.setattr(bt, "bootstrap_env", lambda: None)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db.prod.example.com:5432/x")
    assert bt.main(["--start", "2026-09-01", "--end", "2026-09-30"]) == 2


def test_neutral_site_week_has_no_venue_filter_like_the_run():
    db = make_db()
    for r in db.query(NFLPlayerGame).filter(
        NFLPlayerGame.week == LAST_WEEK, NFLPlayerGame.season == SEASON
    ):
        r.is_home = None  # Super Bowl / international game
    db.commit()
    rows, _ = run(db)
    assert rows and all(r["venue_status"] == "off" for r in rows)
