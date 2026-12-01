"""Streak Finder grading: hit/miss/push/void, void guard, CLV, idempotence, window."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.predictions_models import OddsLineSnapshot, RecentGames, StreakPick
from app.services import odds_snapshots as snaps
from app.services.etl.nba import streak_finder as sf

TODAY = date(2026, 11, 30)
D = date(2026, 11, 29)  # yesterday: inside the 3-day grading window
RUN_AT = datetime(2026, 11, 29, 17, 0, tzinfo=timezone.utc)
SEEN = datetime(2026, 11, 29, 15, 0)
TIP = datetime(2026, 11, 30, 0, 30)


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://")
    for t in (StreakPick, RecentGames, OddsLineSnapshot):
        t.__table__.create(engine)
    s = sessionmaker(bind=engine)()
    yield s
    s.close()


def _pick(
    db, pid, side="over", line=20.5, d=D, market="points", price=-110, name=None, **kw
):
    kw.setdefault("team_id", 1)
    kw.setdefault("opponent_team_id", 2)  # the box rows below are all against team 2
    db.add(
        StreakPick(
            game_date=d, run_at=RUN_AT, player_id=pid, market=market, side=side, line=line,
            price=price, book="fanduel", tier="qualified", player_name=name, **kw,
        )
    )  # fmt: skip
    db.commit()


def _box(db, pid, points, d=D, minutes=30.0, **kw):
    db.add(
        RecentGames(
            player_id=pid,
            game_date=d,
            opponent_team_id=2,
            points=points,
            minutes=minutes,
            **kw,
        )
    )
    db.commit()


def _by(db, pid):
    return db.query(StreakPick).filter_by(player_id=pid).one()


def test_hit_miss_push_under_and_pra(db):
    _pick(db, 1, "over")
    _box(db, 1, 25)
    _pick(db, 2, "over")
    _box(db, 2, 15)
    _pick(db, 3, "over", line=20.0)
    _box(db, 3, 20)  # push
    _pick(db, 4, "under")
    _box(db, 4, 15)
    _pick(db, 5, "under")
    _box(db, 5, 25)
    _pick(db, 6, "over", line=29.5, market="pra")
    _box(db, 6, 10, rebounds=10, assists=10)  # 30
    r = sf.grade(db, TODAY)
    assert r["graded"] == 6
    got = {p.player_id: (p.result, p.actual_value) for p in db.query(StreakPick)}
    assert got == {
        1: ("hit", 25), 2: ("miss", 15), 3: ("push", 20), 4: ("hit", 15), 5: ("miss", 25), 6: ("hit", 30),
    }  # fmt: skip
    assert all(p.graded_at is not None for p in db.query(StreakPick))


def test_minutes_under_the_cutoff_still_grade(db):
    _pick(db, 1)
    _box(db, 1, 25, minutes=4.0)
    sf.grade(db, TODAY)
    assert _by(db, 1).result == "hit"


def test_void_when_other_players_have_box_rows_but_he_has_none(db):
    _pick(db, 1)
    _box(db, 2, 30)  # the day's box ETL ran
    r = sf.grade(db, TODAY)
    p = _by(db, 1)
    assert (p.result, p.actual_value, r["void"]) == ("void", None, 1) and p.graded_at


def test_no_void_guard_when_the_day_has_no_box_rows_at_all(db):
    _pick(db, 1)
    r = sf.grade(db, TODAY)
    p = _by(db, 1)
    assert (p.result, p.graded_at, r["graded"], r["pending"]) == (None, None, 0, 1)
    _box(db, 2, 30)  # the box ETL catches up: now it voids
    sf.grade(db, TODAY)
    assert _by(db, 1).result == "void"


def test_only_the_grading_window_is_touched(db):
    old, today_row = D - timedelta(days=5), TODAY
    for pid, d in ((1, old), (2, today_row), (3, D)):
        _pick(db, pid, d=d)
        _box(db, pid, 25, d=d)
    sf.grade(db, TODAY)
    assert (_by(db, 1).result, _by(db, 2).result, _by(db, 3).result) == (
        None,
        None,
        "hit",
    )


def test_clv_is_stored_from_the_close(db):
    _pick(db, 1, line=20.5, price=-110, name="Ann Alpha")
    _box(db, 1, 25)
    for book, line, over, under in (
        ("fanduel", 21.5, -130, 110),
        ("draftkings", 21.5, -125, 105),
    ):
        db.add(
            OddsLineSnapshot(
                sport="basketball_nba", event_id="e1", commence_time=TIP, game_date=D,
                market="player_points", player_name="Ann Alpha", player_key=snaps.player_key("Ann Alpha"),
                book=book, line=line, over_price=over, under_price=under,
                first_seen_at=TIP - timedelta(hours=1), last_seen_at=TIP - timedelta(minutes=5),
            )
        )  # fmt: skip
    db.commit()
    sf.grade(db, TODAY)
    p = _by(db, 1)
    assert (p.closing_line, p.closing_price, p.line_clv) == (21.5, -130, 1.0)
    assert p.prob_clv is not None


def test_no_close_leaves_clv_empty_and_void_has_none(db):
    _pick(db, 1, name="Ann Alpha")
    _box(db, 1, 25)
    _pick(db, 2, name="Bob Beta")
    sf.grade(db, TODAY)
    p = _by(db, 1)
    assert p.result == "hit" and (p.closing_line, p.line_clv, p.prob_clv) == (
        None,
        None,
        None,
    )
    assert _by(db, 2).result == "void" and _by(db, 2).closing_line is None


def test_regrade_changes_nothing(db):
    _pick(db, 1)
    _box(db, 1, 25)
    first = sf.grade(db, TODAY)
    snap = [(p.result, p.actual_value, p.graded_at) for p in db.query(StreakPick)]
    db.query(RecentGames).update({"points": 1})  # a later box edit must not re-grade
    db.commit()
    again = sf.grade(db, TODAY)
    assert first["graded"] == 1 and again["graded"] == 0
    assert [
        (p.result, p.actual_value, p.graded_at) for p in db.query(StreakPick)
    ] == snap


@pytest.mark.parametrize("minutes", [0.0, None])
def test_a_zero_minute_box_row_is_void_not_a_miss(db, minutes):
    # the book voids a player prop when he does not play; a 0-minute row must not grade as an Over miss
    _pick(db, 1)
    _box(db, 1, 0, minutes=minutes)
    r = sf.grade(db, TODAY)
    p = _by(db, 1)
    assert (p.result, p.actual_value, r["void"]) == ("void", None, 1)


def test_partial_day_box_does_not_void_other_games(db):
    # S1 (reviewer): player 2's game has no box rows yet although another game's do.
    _pick(db, 1)
    _box(db, 1, 25)
    _pick(db, 2, opponent_team_id=9, team_id=8)
    r = sf.grade(db, TODAY)
    assert _by(db, 2).result is None and r["pending"] == 1
    # his game's rows arrive (a teammate's), he has none -> now it is a DNP void
    db.add(
        RecentGames(
            player_id=3,
            game_date=D,
            opponent_team_id=9,
            team_id=8,
            minutes=20.0,
            points=5,
        )
    )
    db.commit()
    sf.grade(db, TODAY)
    assert _by(db, 2).result == "void"


def test_a_void_is_regraded_when_the_box_row_arrives_inside_the_window(db):
    _pick(db, 1)
    _box(db, 2, 30)  # the game has rows, he has none
    sf.grade(db, TODAY)
    assert _by(db, 1).result == "void"
    _box(db, 1, 25)  # his row lands late
    r = sf.grade(db, TODAY)
    p = _by(db, 1)
    assert (p.result, p.actual_value, r["graded"], r["void"]) == ("hit", 25, 1, 0)


def test_a_standing_void_is_left_alone(db):
    _pick(db, 1)
    _box(db, 2, 30)
    sf.grade(db, TODAY)
    stamp = _by(db, 1).graded_at
    r = sf.grade(db, TODAY)
    assert (r["graded"], r["void"], _by(db, 1).graded_at) == (0, 0, stamp)


def test_missing_game_rows_void_only_on_the_last_day_of_the_window(db):
    last = TODAY - timedelta(days=3)  # first (oldest) date of the 3-day window
    _pick(db, 1, d=last, opponent_team_id=9, team_id=8)
    _box(db, 5, 30, d=last)  # the day has rows, but none for this game
    _pick(db, 2, opponent_team_id=9, team_id=8)  # yesterday, same shape
    _box(db, 5, 30)
    sf.grade(db, TODAY)
    assert (_by(db, 1).result, _by(db, 2).result) == ("void", None)


def test_grading_never_loads_the_json_of_unshown_rows(db):
    _pick(db, 1)
    _box(db, 1, 25)
    db.query(StreakPick).update({"tier": "none", "filters": [{"key": "x"}]})
    db.commit()
    db.expire_all()
    seen = []
    from sqlalchemy import event

    event.listen(
        db.get_bind(), "before_cursor_execute", lambda c, cur, st, *a: seen.append(st)
    )
    sf.grade(db, TODAY)
    assert _by(db, 1).result == "hit"
    grade_sql = [
        q for q in seen if "FROM pred_nba_streak_picks" in q and "SELECT" in q
    ][0]
    assert "filters" not in grade_sql and "warnings" not in grade_sql


@pytest.fixture
def dup_db():
    """Like ``db`` but pred_recent_games without its unique constraints, to model ETL duplicates."""
    from sqlalchemy import MetaData, UniqueConstraint

    engine = create_engine("sqlite://")
    for t in (StreakPick, OddsLineSnapshot):
        t.__table__.create(engine)
    t = RecentGames.__table__.to_metadata(MetaData())
    for c in [c for c in t.constraints if isinstance(c, UniqueConstraint)]:
        t.constraints.discard(c)
    t.create(engine)
    s = sessionmaker(bind=engine)()
    yield s
    s.close()


def test_zero_minute_stub_beside_the_real_row_does_not_void(dup_db):
    db = dup_db
    _pick(db, 40, "over")
    _box(db, 40, 0, minutes=0)  # stub first
    _box(db, 40, 25, minutes=30.0)
    sf.grade(db, today=TODAY)
    p = _by(db, 40)
    assert (p.result, p.actual_value) == ("hit", 25)


def test_pick_game_row_wins_by_api_game_id(dup_db):
    db = dup_db
    _pick(db, 41, "over", api_game_id=7)
    _box(db, 41, 10, minutes=40.0, api_game_id=8)  # other game, more minutes
    _box(db, 41, 25, minutes=20.0, api_game_id=7)
    sf.grade(db, today=TODAY)
    assert _by(db, 41).actual_value == 25
