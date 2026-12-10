"""NBA finals without ESPN: stored finals, then API-Sports; used by settlement and the ETL."""

from datetime import date, datetime

import pytest
import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.database_models import BetType, YetAIBet
from app.models.predictions_models import NBASpreadActuals
from app.services import espn_results as er
from app.services import yetai_grading as yg
from app.services.etl.nba import _espn, _finals

DAY = date(2026, 12, 2)
DET_API, MEM_API, BOS_API, CHA_API = 10, 19, 2, 5  # API-Sports team ids


@pytest.fixture(autouse=True)
def fresh_cache():
    _finals.clear_cache()
    yield
    _finals.clear_cache()


def game(gid, home, away, start, hs=97, aws=89, status="Finished", league="standard"):
    short = {"Finished": 3, "Scheduled": 1, "In Play": 2}[status]
    return {
        "id": gid,
        "league": league,
        "date": {"start": start},
        "status": {"clock": None, "halftime": False, "short": short, "long": status},
        "teams": {"home": {"id": home}, "visitors": {"id": away}},
        "scores": {"home": {"points": hs}, "visitors": {"points": aws}},
    }


DET_MEM = game(1, DET_API, MEM_API, "2026-12-03T00:10:00.000Z")  # 7:10pm ET on DAY
EXPECT = {
    "home_team_name": "Detroit Pistons",
    "away_team_name": "Memphis Grizzlies",
    "home_score": 97,
    "away_score": 89,
}


# --- parsing ---------------------------------------------------------------


def test_parses_a_finished_game_under_its_eastern_date():
    assert _finals.parse_api_sports_finals([DET_MEM], DAY) == [EXPECT]
    assert _finals.parse_api_sports_finals([DET_MEM], date(2026, 12, 3)) == []


@pytest.mark.parametrize(
    "bad",
    [
        game(1, DET_API, MEM_API, "2026-12-03T00:10:00Z", status="Scheduled"),
        game(1, DET_API, MEM_API, "2026-12-03T00:10:00Z", status="In Play"),
        game(1, DET_API, MEM_API, "2026-12-03T00:10:00Z", league="vegas"),
        game(1, DET_API, 9999, "2026-12-03T00:10:00Z"),
        game(1, DET_API, DET_API, "2026-12-03T00:10:00Z"),
        game(1, DET_API, MEM_API, "2026-12-03T00:10:00Z", hs=None),
        game(1, DET_API, MEM_API, "2026-12-03T00:10:00Z", aws=None),
    ],
)
def test_drops_anything_that_is_not_a_clean_final(bad):
    assert _finals.parse_api_sports_finals([bad], DAY) == []


def test_two_queried_days_do_not_duplicate_a_game():
    assert _finals.parse_api_sports_finals([DET_MEM, DET_MEM], DAY) == [EXPECT]


def test_accepts_the_v1_total_key_and_short_ft():
    g = game(1, DET_API, MEM_API, "2026-12-03T00:10:00Z")
    g["status"] = {"short": "FT", "long": None}
    g["scores"] = {"home": {"total": 97}, "visitors": {"total": 89}}
    assert _finals.parse_api_sports_finals([g], DAY) == [EXPECT]


# --- fetching --------------------------------------------------------------


def test_reads_the_queried_day_and_the_next_and_caches(monkeypatch):
    calls = []

    def fake(endpoint, params=None):
        calls.append((endpoint, params["date"]))
        later = params["date"] == "2026-12-03"
        return {"response": [DET_MEM] if later else []}

    monkeypatch.setattr(_finals, "api_request", fake)
    assert _finals.api_sports_finals(DAY) == [EXPECT]
    assert calls == [("games", "2026-12-02"), ("games", "2026-12-03")]
    assert _finals.api_sports_finals(DAY) == [EXPECT]
    assert len(calls) == 2  # cached


def test_any_api_failure_is_an_empty_answer_not_an_error(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("NBA_API_KEY env var is required")

    monkeypatch.setattr(_finals, "api_request", boom)
    assert _finals.api_sports_finals(DAY) == []
    monkeypatch.setattr(_finals, "api_request", lambda *a, **k: None)
    assert _finals.api_sports_finals(DAY) == []


def test_offseason_days_are_never_fetched(monkeypatch):
    monkeypatch.setattr(
        _finals, "api_request", lambda *a, **k: pytest.fail("fetched offseason")
    )
    assert _finals.api_sports_finals(date(2026, 7, 15)) == []


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    NBASpreadActuals.__table__.create(engine)
    return sessionmaker(bind=engine)()


def store(db, hs=97, aws=89, home="Detroit Pistons", away="Memphis Grizzlies"):
    db.add(
        NBASpreadActuals(
            game_date=DAY,
            home_team_name=home,
            away_team_name=away,
            home_score=hs,
            away_score=aws,
            actual_margin=hs - aws,
            home_won=hs > aws,
            created_at=datetime(2026, 12, 3, 8),
        )
    )
    db.commit()


def test_stored_finals_come_first_and_cost_nothing(db, monkeypatch):
    store(db)
    monkeypatch.setattr(
        _finals, "api_request", lambda *a, **k: pytest.fail("called the API")
    )
    assert _finals.fallback_finals(DAY, db) == ([EXPECT], "pred_nba_spread_actuals")


def test_api_sports_when_nothing_is_stored(db, monkeypatch):
    monkeypatch.setattr(
        _finals,
        "api_request",
        lambda e, params=None: {"response": [DET_MEM]},
    )
    assert _finals.fallback_finals(DAY, db) == ([EXPECT], "api_sports")


def test_nothing_anywhere(db, monkeypatch):
    monkeypatch.setattr(_finals, "api_request", lambda *a, **k: {"response": []})
    assert _finals.fallback_finals(DAY, db) == ([], "none")


# --- the ETL: fetch_final_scores -------------------------------------------


def test_fetch_final_scores_falls_back_when_espn_403s(monkeypatch):
    def forbidden(*a, **k):
        raise requests.HTTPError("403 Client Error: Forbidden")

    monkeypatch.setattr(_espn.requests, "get", forbidden)
    monkeypatch.setattr(_finals, "api_request", lambda *a, **k: {"response": [DET_MEM]})
    assert _espn.fetch_final_scores(DAY) == [EXPECT]


def test_fetch_final_scores_still_raises_when_nothing_knows_the_date(monkeypatch):
    def forbidden(*a, **k):
        raise requests.HTTPError("403 Client Error: Forbidden")

    monkeypatch.setattr(_espn.requests, "get", forbidden)
    monkeypatch.setattr(_finals, "api_request", lambda *a, **k: {"response": []})
    with pytest.raises(requests.HTTPError):
        _espn.fetch_final_scores(DAY)


# --- settlement: game markets when ESPN is unreachable ----------------------


def pick(market, selection, side, line=None, home="Detroit Pistons", **extra):
    bet_type = {"moneyline": BetType.MONEYLINE, "spread": BetType.SPREAD}.get(
        market, BetType.TOTAL
    )
    return YetAIBet(
        title="t",
        bet_type=bet_type,
        odds=-110,
        confidence=70,
        sport="NBA",
        selection=selection,
        home_team=home,
        away_team=(
            "Memphis Grizzlies" if home == "Detroit Pistons" else "Detroit Pistons"
        ),
        commence_time=datetime(2026, 12, 3, 0, 10),
        prediction_factors={
            "grading": {
                "market": market,
                "league": "NBA",
                "game_date": DAY.isoformat(),
                "home_team": home,
                "away_team": (
                    "Memphis Grizzlies"
                    if home == "Detroit Pistons"
                    else "Detroit Pistons"
                ),
                "side": side,
                "line": line,
                **extra,
            }
        },
    )


@pytest.fixture
def espn_down(monkeypatch):
    def forbidden(url, params=None):
        raise requests.HTTPError("403 Client Error: Forbidden")

    monkeypatch.setattr(er, "_get_json", forbidden)


@pytest.mark.parametrize(
    "market,side,line,kind",
    [
        ("moneyline", "home", None, "won"),
        ("moneyline", "away", None, "lost"),
        ("spread", "home", -7.5, "won"),  # won by 8
        ("spread", "home", -8.0, "pushed"),
        ("spread", "away", 7.5, "lost"),
        ("total", "over", 185.5, "won"),  # 97 + 89 = 186
        ("total", "over", 186.0, "pushed"),
    ],
)
def test_game_markets_grade_from_stored_finals(db, espn_down, market, side, line, kind):
    store(db)  # 97-89
    out = yg.grade_pick(pick(market, "x", side, line), db)
    assert out.kind == kind, out
    assert "97-89" in out.result or "total 186" in out.result or "89-97" in out.result


def test_total_under_loses_on_186(db, espn_down):
    store(db)
    assert yg.grade_pick(pick("total", "x", "under", 185.5), db).kind == "lost"


def test_grades_from_api_sports_when_nothing_is_stored(db, espn_down, monkeypatch):
    monkeypatch.setattr(_finals, "api_request", lambda *a, **k: {"response": [DET_MEM]})
    out = yg.grade_pick(pick("moneyline", "x", "home"), db)
    assert (out.kind, out.result) == ("won", "Won: Detroit Pistons ML (97-89)")


def test_orients_scores_to_the_pick_when_home_and_away_are_swapped(db, espn_down):
    store(db, hs=89, aws=97, home="Memphis Grizzlies", away="Detroit Pistons")
    # pick lists Detroit at home; the stored row has Memphis at home: still 97-89 Detroit
    assert yg.grade_pick(pick("moneyline", "x", "home"), db).kind == "won"


def test_no_final_anywhere_stays_a_retry(db, espn_down, monkeypatch):
    monkeypatch.setattr(_finals, "api_request", lambda *a, **k: {"response": []})
    out = yg.grade_pick(pick("moneyline", "x", "home"), db)
    assert out.kind == "error" and "403" in out.result


def test_unknown_team_or_no_line_stays_a_retry(db, espn_down):
    store(db)
    assert (
        yg.grade_pick(pick("moneyline", "x", "home", home="Gotham Bats"), db).kind
        == "error"
    )
    assert yg.grade_pick(pick("spread", "x", "home", None), db).kind in (
        "error",
        "void",
        "ungradeable",
    )


def test_other_leagues_are_not_touched(db, espn_down):
    store(db)
    b = pick("moneyline", "x", "home")
    b.sport = "NHL"
    b.prediction_factors["grading"]["league"] = "NHL"
    assert yg.grade_pick(b, db).kind == "error"


def test_espn_up_never_consults_the_fallback(db, monkeypatch):
    monkeypatch.setattr(
        _finals, "fallback_finals", lambda *a, **k: pytest.fail("consulted")
    )
    monkeypatch.setattr(er, "_get_json", lambda url, params=None: {"events": []})
    assert yg.grade_pick(pick("moneyline", "x", "home"), db).kind == "not_ready"
