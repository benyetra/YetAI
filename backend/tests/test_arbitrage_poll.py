"""Arbitrage poll task + notify: flag, budget cap, scan-always, notification rules."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models.database_models import User
from app.models.predictions_models import ArbOpportunity, OddsLineSnapshot
from app.services import notification_router
from app.services.arbitrage import notify, store
from app.services.odds_api_service import sport_in_season
from app.tasks import arbitrage as task

NOW = datetime.utcnow().replace(microsecond=0)


@pytest.fixture
def env(monkeypatch):
    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        eng,
        tables=[ArbOpportunity.__table__, OddsLineSnapshot.__table__, User.__table__],
    )
    Session = sessionmaker(bind=eng)
    monkeypatch.setattr(task, "SessionLocal", Session)
    monkeypatch.setenv("ARBITRAGE_ENABLED", "admin")
    monkeypatch.setattr(task, "sport_in_season", lambda s: s == "basketball_nba")
    monkeypatch.setattr(store, "set_scanned_at", lambda now: None)
    monkeypatch.setattr(
        task, "_allowed", lambda cap, now: cap
    )  # pacing tested on its own
    calls = []

    def fake_get(url, **kw):
        calls.append((url, kw))
        body = [{"id": "e"}] if url.endswith("/events") else []
        return SimpleNamespace(status_code=200, json=lambda: body)

    monkeypatch.setattr(task, "sync_odds_get", fake_get)
    monkeypatch.setattr(task.odds_api_budget, "_usage", lambda: 0)
    monkeypatch.setattr(task.odds_api_budget, "get_usage_by_group_sync", lambda d: {})
    ws, sms = [], []

    async def fake_sms(phone, body):
        sms.append((phone, body))

    monkeypatch.setattr(
        notify, "_publish_ws", lambda msg, uids: ws.extend((msg, u) for u in uids)
    )
    monkeypatch.setattr(notification_router, "_send_sms", fake_sms)
    db = Session()
    yield SimpleNamespace(db=db, calls=calls, ws=ws, sms=sms)
    db.close()


def snap(book, **kw):
    d = dict(
        sport="basketball_nba", event_id="e1", commence_time=NOW + timedelta(hours=5),
        home_team="Celtics", away_team="Knicks", market="totals", player_key="",
        book=book, line=221.5, first_seen_at=NOW, last_seen_at=NOW,
    )  # fmt: skip
    d.update(kw)
    return OddsLineSnapshot(**d)


def seed_arb(db):
    db.add_all([snap("fanduel", over_price=110, under_price=-150),
                snap("draftkings", over_price=-150, under_price=110)])  # fmt: skip
    db.commit()


def add_users(db):
    db.add_all([
        User(id=1, email="a@x", username="a", password_hash="x", is_admin=True, is_active=True,
             notification_settings={"sms_enabled": True, "phone": "+1555"}),
        User(id=2, email="b@x", username="b", password_hash="x", is_admin=False, is_active=True,
             subscription_tier="pro", notification_settings={"sms_enabled": True, "phone": "+1666"}),
        User(id=3, email="c@x", username="c", password_hash="x", is_admin=True, is_active=True,
             notification_settings={"sms_enabled": False, "phone": "+1777"}),
    ])  # fmt: skip
    db.commit()


def test_flag_off_no_http_no_rows(env, monkeypatch):
    monkeypatch.setenv("ARBITRAGE_ENABLED", "0")
    seed_arb(env.db)
    task.poll_and_scan()
    assert env.calls == []
    assert env.db.query(ArbOpportunity).count() == 0


def test_poll_params_and_season(env):
    task.poll_and_scan()
    urls = [c[0] for c in env.calls]
    assert all("basketball_nba" in u for u in urls)  # out-of-season sports not called
    ev, odds = env.calls
    assert ev[1]["caller"] == "arbitrage.events" and ev[1]["estimated_cost"] == 0
    assert odds[1]["caller"] == "arbitrage.poll" and odds[1]["estimated_cost"] == 3
    p = odds[1]["params"]
    assert p["markets"] == "h2h,spreads,totals" and p["oddsFormat"] == "american"
    assert "fanduel" in p["bookmakers"] and "commenceTimeTo" in p


def test_arb_sports_limits_polling(env, monkeypatch):
    monkeypatch.setattr(task, "sport_in_season", lambda s: True)
    task.poll_and_scan()
    odds = [c[0] for c in env.calls if c[0].endswith("/odds")]
    assert (
        len(odds) == 2
        and "basketball_nba" in odds[0]
        and "americanfootball_nfl" in odds[1]
    )
    env.calls.clear()
    monkeypatch.setenv("ARB_SPORTS", "icehockey_nhl")
    task.poll_and_scan()
    assert [c[0] for c in env.calls if c[0].endswith("/odds")][0].count(
        "icehockey_nhl"
    ) == 1
    assert len(env.calls) == 2  # one free events call, one odds call


def test_no_events_no_odds_call(env, monkeypatch):
    monkeypatch.setattr(
        task, "sync_odds_get",
        lambda url, **kw: env.calls.append((url, kw)) or SimpleNamespace(status_code=200, json=lambda: []),
    )  # fmt: skip
    r = task.poll_and_scan()
    assert len(env.calls) == 1 and r["skipped_no_events"] == 1


def test_cap_hit_still_scans(env, monkeypatch):
    monkeypatch.setattr(
        task.odds_api_budget, "get_usage_by_group_sync", lambda d: {"arbitrage": 148}
    )
    seed_arb(env.db)
    r = task.poll_and_scan()
    assert [c[0].endswith("/events") for c in env.calls] == [True]
    assert r["skipped_budget"] == 1 and r["polled"] == 0 and r["new"] == 1


def test_pacing_spreads_cap_over_utc_day():
    from app.tasks.arbitrage import _allowed

    day = datetime(2026, 12, 10, tzinfo=timezone.utc)
    assert _allowed(150, day) == 0
    assert _allowed(150, day + timedelta(hours=12)) == 75
    assert _allowed(150, day + timedelta(hours=24) - timedelta(seconds=1)) < 150


def test_sms_capped_per_scan(env):
    add_users(env.db)
    rows = [
        ArbOpportunity(id=i, dedupe_key=str(i), sport_key="basketball_nba", event_id="e", home_team="H",
                       away_team="A", commence_time=NOW, market="h2h", edge_pct=e, legs=[],
                       first_seen_at=NOW, last_seen_at=NOW)
        for i, e in enumerate([4.0, 6.0, 5.0, 3.5, 3.4])
    ]  # fmt: skip
    assert (
        notify.notify_new(env.db, rows) == 4
    )  # 3.4 is under the 3.5 default; 3.5 itself counts
    assert len(env.sms) == notify.SMS_MAX_PER_SCAN  # one opted-in admin, best two arbs
    assert "6.00%" in env.sms[0][1] or "6.00%" in env.sms[1][1]


def test_redis_down_skips_poll_still_scans(env, monkeypatch):
    monkeypatch.setattr(task.odds_api_budget, "_usage", lambda: None)
    seed_arb(env.db)
    r = task.poll_and_scan()
    assert r["polled"] == 0 and r["skipped_budget"] == 1 and r["new"] == 1


def test_notify_admin_payload_dedupe_and_sms(env):
    add_users(env.db)
    seed_arb(env.db)
    r = task.poll_and_scan()
    assert r["new"] == 1
    row = env.db.query(ArbOpportunity).one()
    assert sorted(uid for _, uid in env.ws) == ["1", "3"]  # admins only under 'admin'
    assert env.ws[0][0] == {"type": "arbitrage_opportunity", "data": store.to_api(row)}
    assert [p for p, _ in env.sms] == ["+1555"]  # only the opted-in admin
    assert "[YetAI] Arb" in env.sms[0][1]
    task.poll_and_scan()  # same arb again -> nothing new
    assert len(env.ws) == 2 and len(env.sms) == 1


def test_notify_all_includes_paid_and_min_edge(env, monkeypatch):
    add_users(env.db)
    seed_arb(env.db)
    monkeypatch.setenv("ARBITRAGE_ENABLED", "1")
    task.poll_and_scan()
    assert sorted(uid for _, uid in env.ws) == ["1", "2", "3"]
    env.ws.clear()
    row = env.db.query(ArbOpportunity).one()
    monkeypatch.setenv("ARB_NOTIFY_MIN_EDGE", str(float(row.edge_pct) + 1))
    assert notify.notify_new(env.db, [row]) == 0 and env.ws == []


def test_ncaab_season():
    assert sport_in_season("basketball_ncaab", month=12)
    assert not sport_in_season("basketball_ncaab", month=7)


def test_api_process_relays_arbitrage_message_to_each_socket():
    import json

    from app.core.admin_notification_subscriber import AdminNotificationSubscriber

    sent = []

    async def send(msg, uid):
        sent.append((msg, uid))

    msg = {"type": "arbitrage_opportunity", "data": {"id": 7}}
    raw = json.dumps({"user_ids": ["1", "3"], "message": msg}).encode()
    asyncio.run(AdminNotificationSubscriber(send_fn=send)._relay(raw))
    assert sent == [(msg, "1"), (msg, "3")]


def test_notify_min_edge_default(monkeypatch):
    from app.services.arbitrage import notify

    monkeypatch.delenv("ARB_NOTIFY_MIN_EDGE", raising=False)
    assert notify._min_edge() == 3.5
