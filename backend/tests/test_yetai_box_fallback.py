"""ESPN 403s the worker: NBA props grade from the stored box score, only when unambiguous."""

from datetime import date, datetime, timedelta, timezone

import pytest
import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.database_models import BetType, YetAIBet
from app.models.predictions_models import RecentGames, TeamRoster
from app.services import espn_results as er
from app.services import yetai_grading as yg
from app.services import yetai_nba_box_fallback as box

DAY = date(2026, 12, 2)
TIP = datetime(2026, 12, 3, 0, 10)  # naive UTC: 7:10pm ET on DAY
AFTER = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
DET, MEM, BOS, CHA = 1610612765, 1610612763, 1610612738, 1610612766
ROBINSON, DIABATE = 2000, 2001


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    RecentGames.__table__.create(engine)
    TeamRoster.__table__.create(engine)
    s = sessionmaker(bind=engine)()
    s.add_all(
        [
            TeamRoster(
                team_id=DET,
                player_id=ROBINSON,
                player_name="Duncan Robinson",
                last_updated=datetime(2026, 12, 3),
            ),
            TeamRoster(
                team_id=CHA,
                player_id=DIABATE,
                player_name="Moussa Diabate",
                last_updated=datetime(2026, 12, 3),
            ),
        ]
    )
    s.commit()
    return s


def line(db, pid, opp, day=DAY, **kw):
    kw.setdefault("minutes", 30.0)
    db.add(RecentGames(player_id=pid, game_date=day, opponent_team_id=opp, **kw))
    db.commit()


def spec(player="Duncan Robinson", stat="points", home="Detroit Pistons", **kw):
    return {
        "market": "player_prop",
        "league": "NBA",
        "game_date": DAY.isoformat(),
        "home_team": home,
        "away_team": "Memphis Grizzlies",
        "player": player,
        "stat": stat,
        "side": "over",
        "line": 10.5,
        **kw,
    }


def test_reads_the_stored_line(db):
    line(db, ROBINSON, MEM, points=12.0)
    assert box.box_stat(db, spec(), TIP, AFTER) == 12.0


def test_combined_stats_sum_columns(db):
    line(db, ROBINSON, MEM, points=12.0, rebounds=3.0, assists=2.0, three_pt_made=4.0)
    assert box.box_stat(db, spec(stat="pra"), TIP, AFTER) == 17.0
    assert box.box_stat(db, spec(stat="threes"), TIP, AFTER) == 4.0


@pytest.mark.parametrize(
    "case",
    [
        "no_row",
        "dnp_zero_minutes",
        "no_minutes",
        "stat_missing",
        "wrong_opponent",
        "wrong_date",
        "game_not_over",
        "unknown_player",
        "unknown_team",
        "unsupported_stat",
        "not_nba",
        "not_prop",
    ],
)
def test_answers_none_unless_unambiguous(db, case):
    kw, s, commence, now = {"points": 12.0}, spec(), TIP, AFTER
    opp, day = MEM, DAY
    if case == "dnp_zero_minutes":
        kw["minutes"] = 0.0
    if case == "no_minutes":
        kw["minutes"] = None
    if case == "stat_missing":
        kw["points"] = None
    if case == "wrong_opponent":
        opp = BOS
    if case == "wrong_date":
        day = DAY + timedelta(days=1)
    if case == "game_not_over":
        now = datetime(2026, 12, 3, 2, 0, tzinfo=timezone.utc)  # 1h50 after tip
    if case == "unknown_player":
        s = spec(player="Nobody Atall")
    if case == "unknown_team":
        s = spec(home="Springfield Isotopes")
    if case == "unsupported_stat":
        s = spec(stat="dunks")
    if case == "not_nba":
        s = spec(league="WNBA")
    if case == "not_prop":
        s = spec(market="spread")
    if case != "no_row":
        line(db, ROBINSON, opp, day=day, **kw)
    assert box.box_stat(db, s, commence, now) is None


def test_two_players_with_one_name_is_ambiguous(db):
    db.add(
        TeamRoster(
            team_id=BOS,
            player_id=3000,
            player_name="Duncan Robinson",
            last_updated=datetime(2026, 12, 3),
        )
    )
    db.commit()
    line(db, ROBINSON, MEM, points=12.0)
    assert box.box_stat(db, spec(), TIP, AFTER) is None


def test_no_database_means_no_fallback():
    assert box.box_stat(None, spec(), TIP, AFTER) is None


# --- through grade_pick: only when ESPN is unreachable ---------------------


def pick(player="Duncan Robinson", selection=None, side="over", line_=10.5):
    return YetAIBet(
        title="t",
        bet_type=BetType.PROP,
        odds=-110,
        confidence=70,
        sport="NBA",
        selection=selection or f"{player} {side.upper()} {line_} points",
        home_team="Detroit Pistons",
        away_team="Memphis Grizzlies",
        commence_time=TIP,
        prediction_factors={
            "grading": spec(player=player, side=side, line=line_),
        },
    )


@pytest.fixture
def espn_down(monkeypatch):
    def forbidden(url, params=None):
        raise requests.HTTPError("403 Client Error: Forbidden")

    monkeypatch.setattr(er, "_get_json", forbidden)
    monkeypatch.setattr(box, "datetime", _Clock)


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return AFTER


@pytest.mark.parametrize(
    "side,line_,kind",
    [("over", 10.5, "won"), ("under", 10.5, "lost"), ("over", 12.0, "pushed")],
)
def test_espn_403_grades_from_the_stored_line(db, espn_down, side, line_, kind):
    line(db, ROBINSON, MEM, points=12.0)
    out = yg.grade_pick(pick(side=side, line_=line_), db)
    assert out.kind == kind
    assert "(12)" in out.result and "Duncan Robinson" in out.result


def test_espn_403_without_a_stored_line_stays_a_retry(db, espn_down):
    out = yg.grade_pick(pick(), db)
    assert out.kind == "error" and "403" in out.result


def test_espn_403_without_a_session_stays_a_retry(espn_down):
    assert yg.grade_pick(pick(), None).kind == "error"


def test_espn_up_never_consults_the_box_table(db, monkeypatch):
    called = []
    monkeypatch.setattr(box, "box_stat", lambda *a, **k: called.append(1) or 99.0)
    monkeypatch.setattr(er, "_get_json", lambda url, params=None: {"events": []})
    out = yg.grade_pick(pick(), db)
    assert out.kind == "not_ready" and not called
