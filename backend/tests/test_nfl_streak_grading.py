"""NFL Streak Finder grading: hit/miss/push at the row's own line and side, void when the team
played and the player has no row, pending before, regrade of a void, anytime TD = rushing +
receiving TDs only, window, best-effort closing line / CLV."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.predictions_models import (
    NFLPlayerGame,
    NFLStreakPick,
    OddsLineSnapshot,
)
from app.services import odds_snapshots as snaps
from app.services.etl.nfl import streak_finder as sf

TODAY = date(2026, 12, 8)  # Tuesday after week 13
D = date(2026, 12, 6)
RUN_AT = datetime(2026, 12, 4, 17, 0, tzinfo=timezone.utc)
KICK = datetime(2026, 12, 6, 18, 0)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    for t in (NFLStreakPick, NFLPlayerGame, OddsLineSnapshot):
        t.__table__.create(engine)
    s = sessionmaker(bind=engine)()
    yield s
    s.close()


def _pick(db, pid, side="over", line=250.5, market="passing_yards", d=D, week=13,
          price=-110, name=None, **kw):  # fmt: skip
    kw.setdefault("team", "PHI")
    kw.setdefault("opponent", "DAL")
    db.add(
        NFLStreakPick(
            season=2026, week=week, game_date=d, run_at=RUN_AT, player_id=pid, market=market,
            side=side, line=line, price=price, book="fanduel", tier="qualified",
            player_name=name, event_id="ev1", **kw,
        )
    )  # fmt: skip
    db.commit()


def _row(db, pid, team="PHI", opp="DAL", week=13, **stats):
    db.add(
        NFLPlayerGame(
            player_id=pid, season=2026, week=week, game_date=D, team=team, opponent=opp,
            offense_pct=0.8, **stats,
        )
    )  # fmt: skip
    db.commit()


def _by(db, pid):
    return db.query(NFLStreakPick).filter_by(player_id=pid).one()


def test_hit_miss_push_under(db):
    for pid, side, yds in (("a", "over", 300), ("b", "over", 200), ("c", "under", 200),
                           ("d", "under", 300), ("e", "over", 250)):  # fmt: skip
        _pick(db, pid, side, line=250.0 if pid == "e" else 250.5)
        _row(db, pid, passing_yards=yds)
    r = sf.grade(db, TODAY)
    assert r["graded"] == 5
    got = {p.player_id: (p.result, p.actual_value) for p in db.query(NFLStreakPick)}
    assert got == {
        "a": ("hit", 300), "b": ("miss", 200), "c": ("hit", 200), "d": ("miss", 300), "e": ("push", 250),
    }  # fmt: skip
    assert all(p.graded_at is not None for p in db.query(NFLStreakPick))


def test_receiving_yards_graded_at_the_rows_own_line(db):
    _pick(db, "a", market="receiving_yards", line=70.5)
    _row(db, "a", receiving_yards=71)
    sf.grade(db, TODAY)
    assert (_by(db, "a").result, _by(db, "a").actual_value) == ("hit", 71)


def test_anytime_td_counts_rushing_and_receiving_only(db):
    _pick(db, "pass", market="anytime_td", line=0.5)
    _row(
        db, "pass", passing_tds=3, rushing_tds=0, receiving_tds=0
    )  # a passing TD is not a score
    _pick(db, "rush", market="anytime_td", line=0.5)
    _row(db, "rush", rushing_tds=1, receiving_tds=0)
    _pick(db, "recv", market="anytime_td", line=0.5)
    _row(db, "recv", rushing_tds=0, receiving_tds=1)
    _pick(db, "none", market="anytime_td", line=0.5)
    _row(db, "none", rushing_tds=0, receiving_tds=0)
    sf.grade(db, TODAY)
    assert {p.player_id: (p.result, p.actual_value) for p in db.query(NFLStreakPick)} == {
        "pass": ("miss", 0), "rush": ("hit", 1), "recv": ("hit", 1), "none": ("miss", 0),
    }  # fmt: skip


def test_void_when_the_team_played_and_the_player_has_no_row(db):
    _pick(db, "a")
    _row(
        db, "other", team="DAL", opp="PHI", passing_yards=200
    )  # the game's box rows exist
    r = sf.grade(db, TODAY)
    p = _by(db, "a")
    assert (p.result, p.actual_value, r["void"]) == ("void", None, 1) and p.graded_at


def test_pending_before_the_game_has_rows(db):
    _pick(db, "a")
    _row(
        db, "elsewhere", team="KC", opp="LV", passing_yards=200
    )  # a different game only
    r = sf.grade(db, TODAY)
    p = _by(db, "a")
    assert (p.result, p.graded_at, r["graded"], r["pending"]) == (None, None, 0, 1)


def test_void_is_regraded_when_the_late_row_arrives(db):
    _pick(db, "a")
    _row(db, "other", team="DAL", opp="PHI", passing_yards=200)
    sf.grade(db, TODAY)
    assert _by(db, "a").result == "void"
    _row(db, "a", passing_yards=300)
    sf.grade(db, TODAY)
    assert (_by(db, "a").result, _by(db, "a").actual_value) == ("hit", 300)


def test_only_the_21_day_window_is_touched(db):
    old = TODAY - timedelta(days=22)
    for pid, d in (("old", old), ("new", D)):
        _pick(db, pid, d=d)
        _row(db, pid, passing_yards=300)
    sf.grade(db, TODAY)
    assert (_by(db, "old").result, _by(db, "new").result) == (None, "hit")


def test_grading_is_idempotent(db):
    _pick(db, "a")
    _row(db, "a", passing_yards=300)
    assert sf.grade(db, TODAY)["graded"] == 1
    assert sf.grade(db, TODAY) == {"graded": 0, "void": 0, "pending": 0}


def test_closing_line_and_clv_from_the_last_pre_kickoff_snapshot(db):
    _pick(db, "a", line=250.5, price=-110, name="Ann Alpha")
    _row(db, "a", passing_yards=300)
    for book, line, over, under in (
        ("fanduel", 253.5, -130, 110),
        ("draftkings", 253.5, -125, 105),
    ):
        db.add(
            OddsLineSnapshot(
                sport="americanfootball_nfl", event_id="ev1", commence_time=KICK, game_date=D,
                market="player_pass_yds", player_name="Ann Alpha",
                player_key=snaps.player_key("Ann Alpha"), book=book, line=line,
                over_price=over, under_price=under,
                first_seen_at=KICK - timedelta(hours=2), last_seen_at=KICK - timedelta(minutes=5),
            )
        )  # fmt: skip
    db.commit()
    sf.grade(db, TODAY)
    p = _by(db, "a")
    assert (p.closing_line, p.closing_price, p.line_clv) == (253.5, -130, 3.0)


def test_no_closing_snapshot_still_grades_and_anytime_td_skips_clv(db):
    _pick(db, "a", name="Ann Alpha")
    _row(db, "a", passing_yards=300)
    _pick(db, "td", market="anytime_td", line=0.5, name="Rex Runner")
    _row(db, "td", rushing_tds=1, receiving_tds=0)
    sf.grade(db, TODAY)
    for pid in ("a", "td"):
        p = _by(db, pid)
        assert p.result == "hit" and (p.closing_line, p.line_clv) == (None, None)
