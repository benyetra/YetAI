"""Arbitrage store (upsert/close) and GET /api/v1/arbitrage (gate, filters, shape)."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import arbitrage as api
from app.core.auth import get_current_user
from app.core.database import Base, get_db
from app.models.predictions_models import ArbOpportunity
from app.services.arbitrage import store

UTC = timezone.utc
NOW = datetime.now(UTC).replace(microsecond=0)
FUTURE = NOW + timedelta(hours=5)
OPP_KEYS = {
    "id", "sport_key", "event_id", "home_team", "away_team", "commence_time", "market",
    "line", "edge_pct", "legs", "first_seen_at", "last_seen_at", "closed_at",
}  # fmt: skip


def leg(book, outcome="home"):
    return {
        "outcome": outcome, "label": "X", "book": book, "price_american": 105,
        "price_decimal": 2.05, "stake_pct": 50.0, "book_updated_at": None,
    }  # fmt: skip


def opp(
    key="k1", edge=1.5, sport="basketball_nba", books=("fanduel", "draftkings"), **kw
):
    d = dict(
        dedupe_key=key, sport_key=sport, event_id=key, home_team="H", away_team="A",
        commence_time=FUTURE, market="h2h", line=None, edge_pct=edge,
        legs=[leg(books[0]), leg(books[1], "away")],
    )  # fmt: skip
    d.update(kw)
    return d


@pytest.fixture
def env(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine, tables=[ArbOpportunity.__table__])
    db = sessionmaker(bind=engine)()
    monkeypatch.setattr(store, "get_scanned_at", lambda: "2026-12-10T00:00:00Z")
    state = {"user": {"is_admin": True}}
    app = FastAPI()
    app.include_router(api.router)

    async def _user():
        return state["user"]

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = _user
    client = TestClient(app)
    client.db, client.state = db, state
    return client


def get(env, **params):
    return env.get("/api/v1/arbitrage", params=params)


def keys(env, **params):
    r = get(env, **params)
    assert r.status_code == 200, r.text
    return [
        o["dedupe_key"] if "dedupe_key" in o else o["event_id"]
        for o in r.json()["opportunities"]
    ]


def test_upsert_lifecycle(env):
    db = env.db
    new = store.upsert_opportunities(db, [opp("a"), opp("b")], NOW)
    assert {r.dedupe_key for r in new} == {"a", "b"}
    t1 = NOW + timedelta(minutes=1)
    new = store.upsert_opportunities(db, [opp("a", edge=2.0), opp("b")], t1)
    assert new == []
    a = db.query(ArbOpportunity).filter_by(dedupe_key="a").one()
    assert float(a.edge_pct) == 2.0 and a.first_seen_at.replace(tzinfo=UTC) == NOW
    assert a.last_seen_at.replace(tzinfo=UTC) == t1
    t2 = NOW + timedelta(minutes=2)
    assert store.upsert_opportunities(db, [opp("a")], t2) == []
    b = db.query(ArbOpportunity).filter_by(dedupe_key="b").one()
    assert b.closed_at is not None and a.closed_at is None
    t3 = NOW + timedelta(minutes=3)
    assert store.upsert_opportunities(db, [opp("a"), opp("b")], t3) == []
    assert b.closed_at is None  # reopened, not new
    store.upsert_opportunities(db, [], NOW + timedelta(minutes=4))
    assert (
        db.query(ArbOpportunity).filter(ArbOpportunity.closed_at.is_(None)).count() == 0
    )


@pytest.mark.parametrize(
    "flag,user,code",
    [
        ("0", {"is_admin": True}, 404),
        ("0", {"subscription_tier": "PRO"}, 404),
        ("admin", {"is_admin": True}, 200),
        ("admin", {"subscription_tier": "PRO"}, 404),
        ("1", {"is_admin": True}, 200),
        ("1", {"subscription_tier": "PRO"}, 200),
        ("1", {"subscription_tier": "FREE"}, 403),
    ],
)
def test_gate_matrix(env, monkeypatch, flag, user, code):
    monkeypatch.setenv("ARBITRAGE_ENABLED", flag)
    env.state["user"] = user
    assert get(env).status_code == code


@pytest.fixture
def open_gate(env, monkeypatch):
    monkeypatch.setenv("ARBITRAGE_ENABLED", "admin")
    return env


def test_shape_sort_filters(open_gate):
    env = open_gate
    store.upsert_opportunities(
        env.db,
        [
            opp("lo", 1.0),
            opp("hi", 3.0, sport="icehockey_nhl", books=("fanduel", "betmgm")),
            opp("mid", 2.0, market="totals", line=221.5),
            opp("started", 9.0, commence_time=NOW - timedelta(minutes=1)),
        ],
        NOW,
    )
    body = get(env).json()
    assert set(body) == {"scanned_at", "opportunities"}
    assert body["scanned_at"] == "2026-12-10T00:00:00Z"
    ops = body["opportunities"]
    assert [o["event_id"] for o in ops] == ["hi", "mid", "lo"]
    assert set(ops[0]) == OPP_KEYS and ops[1]["line"] == 221.5
    assert ops[0]["closed_at"] is None and ops[0]["first_seen_at"].endswith("Z")
    assert keys(env, sport="icehockey_nhl") == ["hi"]
    assert keys(env, min_edge=2.0) == ["hi", "mid"]
    assert keys(env, books="fanduel,draftkings") == ["mid", "lo"]
    assert keys(env, books="fanduel") == []


def test_status_recent(open_gate):
    env = open_gate
    store.upsert_opportunities(env.db, [opp("old"), opp("new"), opp("live")], NOW)
    env.db.query(ArbOpportunity).filter_by(dedupe_key="old").update(
        {"closed_at": NOW - timedelta(hours=30)}
    )
    env.db.query(ArbOpportunity).filter_by(dedupe_key="new").update(
        {"closed_at": NOW - timedelta(hours=2)}
    )
    env.db.commit()
    assert keys(env) == ["live"]
    assert sorted(keys(env, status="recent")) == ["live", "new"]
