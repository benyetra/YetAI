"""End to end: real snapshot writer -> real run() at 12:00 and 17:00 ET -> box scores -> grading
-> the real API through TestClient. Reuses the finder test's in-memory World."""

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.api.v1 import nba_streaks as api
from app.core.auth import get_current_user
from app.core.database import get_db
from app.services.etl.nba import streak_finder as sf
from tests import test_nba_streak_finder as tf
from tests.test_nba_streak_finder import NOW, SEEN, TODAY, World

LATER = NOW + timedelta(hours=5)  # 17:00 ET
URL = "/api/v1/nba/streaks"
RUNGS = (19.5, 20.5, 21.5)


@pytest.fixture
def w(monkeypatch):
    # routes run in a worker thread: the in-memory sqlite must be shareable
    monkeypatch.setattr(
        tf,
        "create_engine",
        lambda url: create_engine(
            url, connect_args={"check_same_thread": False}, poolclass=StaticPool
        ),
    )
    monkeypatch.setenv("NBA_STREAK_FINDER_ENABLED", "all")
    api._CACHE.clear()
    return World(monkeypatch)


def _client(w, monkeypatch, today):
    monkeypatch.setattr(api, "eastern_today", lambda: today)
    api._CACHE.clear()
    app = FastAPI()
    app.include_router(api.router)

    def _db():
        yield w.db

    async def _user():
        return {"subscription_tier": "PRO"}

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = _user
    return TestClient(app)


def _board(c, **q):
    r = c.get(URL, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def test_run_move_rule_out_grade_and_serve(w, monkeypatch):
    names = {1: "Ann Alpha", 2: "Bob Beta", 3: "Cy Gamma", 4: "Dee Delta"}
    for pid, name in names.items():
        w.player(pid, name)
        w.line(name, line=20.5, over=-120, under=100)  # published line
        w.line(name, line=19.5, over=-160, under=130, book="draftkings")  # ladder
        w.line(name, line=21.5, over=100, under=-120, book="draftkings")  # ladder
    # 12:00 ET
    r1 = w.run(NOW, grade=False)
    assert r1["qualified"] == 4

    # 17:00 ET: Ann's line moves up one and still qualifies, Bob's jumps out of reach,
    # Cy is ruled out, Dee is untouched
    seen2 = SEEN + timedelta(hours=4)
    for name, line, over, under in (
        ("Ann Alpha", 21.5, -130, 110),
        ("Bob Beta", 30.0, -110, -110),
        ("Cy Gamma", 20.5, -120, 100),
        ("Dee Delta", 20.5, -120, 100),
    ):
        w.line(name, line=line, over=over, under=under, seen=seen2)
    for line, over, under in (
        (19.5, -170, 140),
        (21.5, 105, -125),
    ):  # Dee's ladder, repriced
        w.line(
            "Dee Delta",
            line=line,
            over=over,
            under=under,
            seen=seen2,
            book="draftkings",
        )
    w.injury(3, "out", "knee")
    w.run(LATER, grade=False)

    # box scores arrive, next day grades (Ann 21 beats the published 20.5 but not 21.5)
    for pid, pts in ((1, 21.0), (2, 25.0), (4, 25.0)):
        w.games(pid, 10, 20, 1, {"points": pts}, first=TODAY)
    sf.grade(w.db, today=TODAY + timedelta(days=1))

    # today's board, before the box scores' day is over
    c = _client(w, monkeypatch, TODAY)
    body = _board(c, date=TODAY.isoformat())
    assert body["lines_as_of"] == "2026-11-30T19:00:00Z"
    by = {p["player_name"]: p for p in body["picks"]}
    assert set(by) == set(names.values())

    ann = by["Ann Alpha"]
    assert (ann["withdrawn_reason"], ann["line"], ann["price"]) == (None, 20.5, -120)
    assert (ann["current_line"], ann["current_price"]) == (21.5, -130)
    assert by["Bob Beta"]["withdrawn_reason"] == "line_moved"
    assert (by["Bob Beta"]["line"], by["Bob Beta"]["current_line"]) == (20.5, 30.0)
    assert by["Cy Gamma"]["withdrawn_reason"] == "ruled_out"
    assert by["Dee Delta"]["withdrawn_reason"] is None

    # ladder rungs carry the quotes in effect at the pick's run_at (the 17:00 capture)
    card = c.get(f"{URL}/{by['Dee Delta']['id']}").json()
    rungs = {x["line"]: (x["price"], x["book"]) for x in card["ladder"]}
    assert rungs[20.5][0] == -120 and rungs[19.5] == (-170, "draftkings")
    assert rungs[21.5] == (105, "draftkings")

    # next day: grading on the past-date board, and the record agrees with it
    c = _client(w, monkeypatch, TODAY + timedelta(days=1))
    past = {p["player_name"]: p for p in _board(c, date=TODAY.isoformat())["picks"]}
    assert (past["Ann Alpha"]["result"], past["Ann Alpha"]["actual_value"]) == (
        "hit",
        21.0,
    )
    assert past["Dee Delta"]["result"] == "hit"
    assert past["Bob Beta"]["withdrawn_reason"] == "line_moved"
    rec = c.get(f"{URL}/record", params={"days": 30}).json()["tiers"]["qualified"]
    graded = [p for p in past.values() if p["result"] in ("hit", "miss", "push")]
    assert (
        rec["picks"] == len(graded) == 3
    )  # Cy has no box score: ungraded, not counted
    assert rec["hits"] == sum(p["result"] == "hit" for p in graded)
    assert rec["misses"] == sum(p["result"] == "miss" for p in graded)
