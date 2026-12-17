"""Snapshot store: parse real Odds API payloads, dedupe, closing / at-time reads."""

import copy
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.predictions_models import OddsLineSnapshot
from app.services import odds_snapshots as snaps

FIX = Path(__file__).parent / "fixtures" / "odds_api"
EVENT_ID = "6cb4c8feeadd57aa6ab46ebdee60818a"  # DEN @ NOP, 2026-11-15T00:10Z


def _event():
    return json.loads((FIX / f"nba_event_props_{EVENT_ID}.json").read_text())["body"]


def _lines():
    return json.loads((FIX / "nba_game_lines_2026-11-14.json").read_text())["body"]


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    OddsLineSnapshot.__table__.create(engine)
    s = sessionmaker(bind=engine)()
    yield s
    s.close()


def test_parse_event_props_every_book_both_prices():
    rows = snaps.parse_payload("basketball_nba", _event())
    books = {r["book"] for r in rows}
    assert len(books) >= 5 and "fanduel" in books and "draftkings" in books
    r = next(
        r
        for r in rows
        if r["book"] == "fanduel" and r["market"] == "player_points" and r["line"]
    )
    assert r["over_price"] is not None and r["under_price"] is not None
    assert r["player_key"] == snaps.player_key(r["player_name"])
    assert r["commence_time"] == datetime(2026, 11, 15, 0, 10)
    assert r["game_date"] == date(2026, 11, 14)  # Eastern date
    assert {r["market"] for r in rows} >= {"player_steals", "player_blocks"}


def test_parse_game_lines():
    rows = snaps.parse_payload("basketball_nba", _lines())
    ev = _lines()[0]
    mine = [r for r in rows if r["event_id"] == ev["id"] and r["book"] == "fanduel"]
    by_m = {r["market"]: r for r in mine}
    assert set(by_m) == {"h2h", "spreads", "totals"}
    assert by_m["h2h"]["line"] is None and by_m["h2h"]["home_price"] is not None
    assert by_m["spreads"]["line"] is not None and by_m["spreads"]["away_price"]
    assert by_m["totals"]["over_price"] and by_m["totals"]["under_price"]
    assert all(r["player_key"] == "" for r in mine)


def test_dedupe_change_and_reads(db):
    t0 = datetime(2026, 11, 14, 20, 45)
    first = snaps.record_rows(db, snaps.parse_payload("basketball_nba", _event()), t0)
    n = db.query(OddsLineSnapshot).count()
    assert first["inserted"] == n > 0

    # Identical fetch: nothing inserted, every row touched.
    again = snaps.record_rows(
        db, snaps.parse_payload("basketball_nba", _event()), t0 + timedelta(hours=1)
    )
    assert again == {"inserted": 0, "touched": n}
    assert db.query(OddsLineSnapshot).count() == n

    # One FanDuel line moves by a point: exactly one new observation.
    ev = copy.deepcopy(_event())
    fd = next(b for b in ev["bookmakers"] if b["key"] == "fanduel")
    mkt = next(m for m in fd["markets"] if m["key"] == "player_rebounds")
    who = mkt["outcomes"][0]["description"]
    old_line = mkt["outcomes"][0]["point"]
    for o in mkt["outcomes"]:
        if o["description"] == who:
            o["point"] = old_line + 1
    t2 = t0 + timedelta(hours=3)  # 23:45 UTC, before the 00:10 tip
    moved = snaps.record_rows(db, snaps.parse_payload("basketball_nba", ev), t2)
    assert moved["inserted"] == 1
    assert db.query(OddsLineSnapshot).count() == n + 1

    # A fetch after tip-off with yet another line must not become the close.
    for o in mkt["outcomes"]:
        if o["description"] == who:
            o["point"] = old_line + 5
    in_play = snaps.record_rows(
        db, snaps.parse_payload("basketball_nba", ev), datetime(2026, 11, 15, 1, 0)
    )
    assert in_play == {"inserted": 0, "touched": 0}  # started game: not recorded

    close = [
        r
        for r in snaps.closing_quotes(db, date(2026, 11, 14), "player_rebounds", who)
        if r.book == "fanduel"
    ]
    assert [r.line for r in close] == [old_line + 1]
    assert close[0].first_seen_at == t2
    assert len(snaps.closing_quotes(db, date(2026, 11, 14), "player_rebounds", who)) > 1

    # At projection time (between the fetches) the old line was in effect.
    at = snaps.quotes_at(
        db, date(2026, 11, 14), "player_rebounds", who, t0 + timedelta(hours=2)
    )
    fd_at = [r for r in at if r.book == "fanduel"]
    assert [r.line for r in fd_at] == [old_line]
    assert fd_at[0].last_seen_at == t0 + timedelta(hours=1)


def test_line_moving_back_is_a_new_observation(db):
    base = [
        {
            "sport": "basketball_nba",
            "event_id": "e1",
            "commence_time": datetime(2026, 11, 15, 0, 0),
            "game_date": date(2026, 11, 14),
            "home_team": "H",
            "away_team": "A",
            "market": "player_points",
            "player_name": "X Y",
            "player_key": "x y",
            "book": "fanduel",
            "book_updated_at": None,
            "line": 24.5,
            "over_price": -110,
            "under_price": -110,
        }
    ]
    t = datetime(2026, 11, 14, 12)
    snaps.record_rows(db, base, t)
    snaps.record_rows(db, [{**base[0], "line": 25.5}], t + timedelta(hours=1))
    out = snaps.record_rows(db, base, t + timedelta(hours=2))
    assert out["inserted"] == 1
    assert db.query(OddsLineSnapshot).count() == 3


def test_record_response_filters_endpoints(monkeypatch):
    seen = []
    monkeypatch.setattr(snaps, "record_rows", lambda db, rows, now=None: seen.append(1))
    url = (
        f"https://api.the-odds-api.com/v4/sports/basketball_nba/events/{EVENT_ID}/odds"
    )
    # Decimal odds, events lists and historical payloads are not recorded.
    assert snaps.record_response(url, {"oddsFormat": "decimal"}, _event()) is None
    assert (
        snaps.record_response(
            "https://api.the-odds-api.com/v4/sports/basketball_nba/events",
            {"oddsFormat": "american"},
            [],
        )
        is None
    )
    assert (
        snaps.record_response(
            "https://api.the-odds-api.com/v4/historical/sports/basketball_nba/odds",
            {"oddsFormat": "american"},
            {"data": []},
        )
        is None
    )
    assert seen == []
    monkeypatch.setenv("ODDS_SNAPSHOTS_ENABLED", "0")
    assert snaps.record_response(url, {"oddsFormat": "american"}, _event()) is None


# ---------- retention ----------


def _obs(event, market, book, first_seen, commence, line, game_date, player=""):
    return OddsLineSnapshot(
        sport="basketball_nba",
        event_id=event,
        commence_time=commence,
        game_date=game_date,
        market=market,
        player_key=player,
        book=book,
        line=line,
        over_price=-110,
        under_price=-110,
        first_seen_at=first_seen,
        last_seen_at=first_seen,
    )


def _old_game(db, gd, event="ev-old"):
    """Five fanduel observations and two draftkings ones for one game on ``gd``."""
    tip = datetime(gd.year, gd.month, gd.day, 23, 0)
    fd = [tip - timedelta(hours=h) for h in (10, 8, 6, 3, 1)]
    for i, t in enumerate(fd):
        db.add(_obs(event, "totals", "fanduel", t, tip, 220.5 + i, gd))
    # Two alternate lines seen in one fetch share a first_seen_at: kept together.
    db.add(_obs(event, "totals", "fanduel", fd[-1], tip, 230.5, gd))
    dk = [tip - timedelta(hours=h) for h in (9, 2)]
    for i, t in enumerate(dk):
        db.add(_obs(event, "totals", "draftkings", t, tip, 221.0 + i, gd))
    db.commit()
    return tip, fd, dk


def test_prune_keeps_opening_and_close_per_book(db):
    today = date(2026, 12, 17)
    old = today - timedelta(days=60)
    recent = today - timedelta(days=10)
    tip, fd, dk = _old_game(db, old)
    _old_game(db, recent, event="ev-recent")
    before_close = {
        (r.book, r.line)
        for r in snaps.close_of(
            db.query(OddsLineSnapshot).filter_by(event_id="ev-old").all()
        )
    }
    total = db.query(OddsLineSnapshot).count()

    dry = snaps.prune(db, today, 45)
    assert dry["deleted"] == 3 and dry["dates"] == 1 and not dry["apply"]
    assert db.query(OddsLineSnapshot).count() == total  # dry run deletes nothing

    res = snaps.prune(db, today, 45, apply=True)
    assert res["deleted"] == 3
    left = db.query(OddsLineSnapshot).filter_by(event_id="ev-old").all()
    fd_left = sorted((r.first_seen_at, r.line) for r in left if r.book == "fanduel")
    # Opening, plus both rows of the closing fetch.
    assert fd_left == [(fd[0], 220.5), (fd[-1], 224.5), (fd[-1], 230.5)]
    assert {r.first_seen_at for r in left if r.book == "draftkings"} == set(dk)
    assert {(r.book, r.line) for r in snaps.close_of(left)} == before_close
    # The recent game is untouched.
    assert db.query(OddsLineSnapshot).filter_by(event_id="ev-recent").count() == 8
    # A second run finds nothing more.
    assert snaps.prune(db, today, 45, apply=True)["deleted"] == 0


def test_prune_never_reaches_inside_the_floor(db):
    today = date(2026, 12, 17)
    _old_game(db, today - timedelta(days=31))
    res = snaps.prune(db, today, 7, apply=True)
    assert res["keep_days"] == snaps.MIN_KEEP_DAYS
    assert res["deleted"] == 0 and db.query(OddsLineSnapshot).count() == 8


def test_prune_oldest_bound_and_no_start_time(db):
    today = date(2026, 12, 17)
    _old_game(db, today - timedelta(days=90), event="ev-ancient")
    gd = today - timedelta(days=50)
    for h in (5, 3, 1):
        t = datetime(gd.year, gd.month, gd.day, 20 - h, 0)
        db.add(_obs("ev-nostart", "h2h", "fanduel", t, None, None, gd))
    db.commit()
    res = snaps.prune(db, today, 45, apply=True, oldest=today - timedelta(days=59))
    assert res["dates"] == 1 and res["deleted"] == 1  # middle of the no-start game
    assert db.query(OddsLineSnapshot).filter_by(event_id="ev-ancient").count() == 8
    left = db.query(OddsLineSnapshot).filter_by(event_id="ev-nostart").all()
    assert len(left) == 2  # earliest and latest stay


def test_keep_days_env(monkeypatch):
    monkeypatch.delenv("ODDS_SNAPSHOT_KEEP_DAYS", raising=False)
    assert snaps.keep_days() == snaps.DEFAULT_KEEP_DAYS
    monkeypatch.setenv("ODDS_SNAPSHOT_KEEP_DAYS", "10")
    assert snaps.keep_days() == snaps.MIN_KEEP_DAYS
    monkeypatch.setenv("ODDS_SNAPSHOT_KEEP_DAYS", "nope")
    assert snaps.keep_days() == snaps.DEFAULT_KEEP_DAYS
    monkeypatch.delenv("ODDS_SNAPSHOT_PRUNE_ENABLED", raising=False)
    assert not snaps.retention_enabled()
    monkeypatch.setenv("ODDS_SNAPSHOT_PRUNE_ENABLED", "true")
    assert snaps.retention_enabled()


def test_prune_task_is_off_by_default(monkeypatch):
    monkeypatch.delenv("ODDS_SNAPSHOT_PRUNE_ENABLED", raising=False)
    from app.tasks.odds_retention import prune_snapshots

    assert prune_snapshots.run() == {"status": "disabled"}
