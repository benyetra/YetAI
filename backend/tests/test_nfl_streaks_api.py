"""NFL Streak Finder read API: board, card, record, access matrix, cache, contract key sets."""

import json
import os
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import nfl_streaks as api
from app.core.auth import get_current_user
from app.core.database import Base, get_db
from app.models.predictions_models import (
    NFLPlayerGame,
    NFLSlate,
    NFLStreakPick,
    OddsLineSnapshot,
)
from app.services import odds_snapshots
from app.services.etl.nfl import slate_store

TODAY = date(2026, 12, 2)
W13, W12 = date(2026, 12, 6), date(2026, 11, 29)
UTC = timezone.utc
R1 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
R2 = datetime(2026, 12, 2, 17, 0, tzinfo=UTC)

BOARD_KEYS = {
    "season", "week", "week_label", "previous_week", "weeks", "date", "run_at", "availability",
    "lines_as_of",
    "starters", "position_filter_enabled", "counts", "markets", "games", "record", "picks",
}  # fmt: skip
PICK_KEYS = {
    "id", "player_id", "player_name", "position", "team_abbr", "opponent_abbr", "is_home",
    "event_id", "matchup", "tip_time", "week", "game_date", "headshot_url", "market",
    "market_label", "side", "line", "price", "book", "best_price", "best_book", "current_line",
    "current_price", "tier", "near_miss_reason", "near_miss_detail", "filters", "info_filters",
    "min_rate", "implied_prob", "edge", "total_games", "rank", "matchup_player", "defense",
    "warnings", "withdrawn_reason", "result", "actual_value",
}  # fmt: skip
FILTER_KEYS = {"key", "label", "hits", "games", "rate", "min_games", "status", "note"}
GAME_KEYS = {"event_id", "matchup", "away_abbr", "home_abbr", "tip_time"}
CARD_KEYS = {"pick", "game_log", "ladder", "matchup_games"}
LOG_KEYS = {
    "game_id", "date", "season", "week", "opponent_abbr", "is_home", "days_rest", "minutes",
    "snap_pct", "value", "counted", "excluded_reason", "result", "in",
}  # fmt: skip
IN_KEYS = {"l10", "position", "season", "venue", "rest"}
LADDER_KEYS = {"offset", "line", "hits", "games", "rate", "price", "book"}
MATCHUP_GAME_KEYS = {
    "date",
    "season",
    "week",
    "opponent_abbr",
    "value",
    "snap_pct",
    "result",
}
TALLY_KEYS = {"picks", "hits", "misses", "pushes", "hit_rate", "units", "roi"}
RECORD_KEYS = {"days", "from", "to", "tiers", "by_market"}
BY_MARKET_KEYS = {"tier", "market", "market_label"} | TALLY_KEYS

FIXTURES = Path(
    os.environ.get(
        "NFL_STREAK_API_FIXTURES",
        "/Users/byetz/Development/YetAI/YetAI/.factory/nfl-streak-engine/artifacts/api-fixtures.json",
    )
)


def f(key, label, hits, games, status="pass", mn=5, note=None, ids=()):
    return {
        "key": key, "label": label, "hits": hits, "games": games,
        "rate": round(hits / games, 4) if games else None, "min_games": mn,
        "status": status, "note": note, "game_ids": list(ids),
    }  # fmt: skip


class Env:
    def __init__(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(
            self.engine,
            tables=[
                t.__table__
                for t in (NFLStreakPick, NFLPlayerGame, OddsLineSnapshot, NFLSlate)
            ],
        )
        self.db = sessionmaker(bind=self.engine)()
        self.user = {"subscription_tier": "PRO"}
        app = FastAPI()
        app.include_router(api.router)

        def _db():
            yield self.db

        async def _user():
            if self.user is None:
                raise HTTPException(status_code=401, detail="Invalid token")
            return self.user

        app.dependency_overrides[get_db] = _db
        app.dependency_overrides[get_current_user] = _user
        self.client = TestClient(app)

    def pick(self, **kw) -> NFLStreakPick:
        d = dict(
            season=2026, week=13, game_date=W13, run_at=R1, player_id="00-1", player_name="Player One",
            position="WR", headshot_url="https://img/1.png", team="DAL", opponent="PHI",
            is_home=False, event_id="e1", commence_time=datetime(2026, 12, 6, 18, 0),
            market="receiving_yards", side="over", line=70.5, price=-150, book="fanduel",
            best_price=-138, best_book="draftkings", current_line=70.5, tier="qualified",
            filters=[], warnings=[], min_rate=0.933, implied_prob=0.6, edge=0.333,
            rank_score=100, total_games=40,
            defense={"abbr": "PHI", "tier": "soft", "rank": 28, "of": 32,
                     "stat_label": "rec yds allowed to WR/g", "value": 171.4, "basis": "2026 to date"},
        )  # fmt: skip
        d.update(kw)
        row = NFLStreakPick(**d)
        self.db.add(row)
        self.db.commit()
        return row

    def get(self, path="", **params):
        return self.client.get(f"/api/v1/nfl/streaks{path}", params=params)


def seed_quotes(db, rows, now, market="player_reception_yds", player="Player One"):
    """Quotes through the real path: Odds API payload -> parse_payload -> record_rows."""
    books = defaultdict(list)
    for book, line, over, under in rows:
        books[book].append((line, over, under))
    payload = {
        "id": "e1",
        "commence_time": "2026-12-06T18:00:00Z",
        "home_team": "Philadelphia Eagles",
        "away_team": "Dallas Cowboys",
        "bookmakers": [
            {
                "key": book,
                "markets": [
                    {
                        "key": market,
                        "outcomes": [
                            o
                            for line, over, under in quotes
                            for o in (
                                {"name": "Over", "description": player, "price": over, "point": line},
                                {"name": "Under", "description": player, "price": under, "point": line},
                            )
                        ],
                    }
                ],
            }
            for book, quotes in books.items()
        ],
    }  # fmt: skip
    parsed = odds_snapshots.parse_payload("americanfootball_nfl", payload)
    assert parsed and all(r["market"] == market for r in parsed)
    odds_snapshots.record_rows(db, parsed, now=now)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("NFL_STREAK_FINDER_ENABLED", "all")
    monkeypatch.setattr(api, "eastern_today", lambda: TODAY)
    api._CACHE.clear()
    e = Env()
    slate_store.save_slate(e.db, 2026, 13, [])  # the open week, saved by the run
    yield e
    e.db.close()


def _board(env, **params):
    r = env.get("", **params)
    assert r.status_code == 200, r.text
    return r.json()


def _ids(body, withdrawn=None):
    return [
        (p["player_id"], p["market"])
        for p in body["picks"]
        if withdrawn is None or (p["withdrawn_reason"] is not None) == withdrawn
    ]


# ---------- board ----------


def _seed_board(env):
    base = [
        f("l10", "L10", 10, 10, mn=10),
        f("position", "Def", 5, 5, mn=4, note="vs soft rec D (PHI 28th)"),
    ]
    env.pick(player_id="00-1", rank_score=50, filters=base)
    env.pick(player_id="00-2", market="passing_yards", side="under", line=240.5, rank_score=90, price=-250, is_home=True, team="PHI", opponent="DAL")  # fmt: skip
    env.pick(player_id="00-3", market="anytime_td", line=0.5, price=120, tier="near_miss", rank_score=70, near_miss_reason="rate_short", warnings=["questionable"], filters=[f("l10", "L10", 10, 10, mn=10), f("venue", "Away", 8, 9, status="near")])  # fmt: skip
    env.pick(player_id="00-4", tier="near_miss", rank_score=60, price=-110, near_miss_reason="rate_short", filters=[f("venue", "Home", 8, 9, status="near")])  # fmt: skip
    env.pick(player_id="00-5", tier="near_miss", rank_score=80, price=None, near_miss_reason="rate_short", filters=[f("venue", "Home", 7, 8, status="near")])  # fmt: skip
    env.pick(player_id="00-6", tier="near_miss", rank_score=99, withdrawn_reason="line_moved", filters=[f("venue", "Home", 8, 9, status="near")])  # fmt: skip
    env.pick(player_id="00-7", tier="none", rank_score=1000, event_id="e2", team="KC", opponent="DEN")  # fmt: skip
    env.pick(player_id="00-8", rank_score=500, withdrawn_reason="ruled_out")
    # an older run's unpublished (tier none) row never shows
    env.pick(
        player_id="00-9", tier="none", run_at=datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
    )


def test_board_shape_order_and_counts(env):
    _seed_board(env)
    body = _board(env)
    assert set(body) == BOARD_KEYS
    assert (body["season"], body["week"], body["week_label"]) == (2026, 13, "Week 13")
    assert body["date"] == "2026-12-06" and body["run_at"] == "2026-12-02T12:00:00Z"
    assert body["starters"] is None and body["position_filter_enabled"] is True
    assert body["markets"] == ["passing_yards", "receiving_yards", "anytime_td"]
    assert set(body["record"]) == {"days", "qualified", "near_miss"}
    assert set(body["record"]["qualified"]) == TALLY_KEYS | {"avg_line_clv"}
    # live qualified by rank (2, 1), near_miss (5, 3, 4), then withdrawn (qualified, near_miss)
    assert _ids(body) == [
        ("00-2", "passing_yards"), ("00-1", "receiving_yards"),
        ("00-5", "receiving_yards"), ("00-3", "anytime_td"), ("00-4", "receiving_yards"),
        ("00-8", "receiving_yards"), ("00-6", "receiving_yards"),
    ]  # fmt: skip
    assert [p["rank"] for p in body["picks"]] == [1, 2, 1, 2, 3, None, None]
    assert body["counts"] == {"qualified": 2, "near_miss": 3}
    assert {"00-7", "00-9"}.isdisjoint(p["player_id"] for p in body["picks"])


def test_pick_object_exact_shape(env):
    _seed_board(env)
    body = _board(env)
    lamb = next(p for p in body["picks"] if p["player_id"] == "00-1")
    assert set(lamb) == PICK_KEYS and all(
        set(x) == FILTER_KEYS for x in lamb["filters"]
    )
    assert lamb["matchup"] == "DAL @ PHI" and lamb["team_abbr"] == "DAL"
    assert lamb["matchup_player"] is None and lamb["info_filters"] == []
    assert (lamb["position"], lamb["week"], lamb["game_date"]) == (
        "WR",
        13,
        "2026-12-06",
    )
    assert (
        lamb["headshot_url"] == "https://img/1.png"
        and lamb["market_label"] == "Rec Yds"
    )
    assert (
        lamb["defense"]["tier"] == "soft" and lamb["tip_time"] == "2026-12-06T18:00:00Z"
    )
    assert "game_ids" not in lamb["filters"][0]
    home = next(p for p in body["picks"] if p["player_id"] == "00-2")
    assert home["matchup"] == "DAL @ PHI" and home["market_label"] == "Pass Yds"
    td = next(p for p in body["picks"] if p["player_id"] == "00-3")
    assert td["market_label"] == "Anytime TD" and td["line"] == 0.5
    assert td["warnings"] == ["questionable"] and td["near_miss_detail"]


def test_tier_all_adds_the_latest_runs_unshown_props_and_whole_slate_games(env):
    _seed_board(env)
    body = _board(env, tier="all")
    shown = _ids(_board(env))
    assert _ids(body)[: len(shown)] == shown
    extra = body["picks"][len(shown) :]
    # 00-9 was not re-scored by the latest run (kicked off) but keeps its last unshown row
    assert sorted(p["player_id"] for p in extra) == ["00-7", "00-9"]
    assert extra[0]["tier"] == "none" and extra[0]["rank"] is None
    assert {g["event_id"] for g in body["games"]} == {"e1", "e2"}
    # every tab describes the whole slate: a tab with no published pick still knows the week's
    # games and when lines were read (the UI needs both to label the week correctly)
    assert {g["event_id"] for g in _board(env)["games"]} == {"e1", "e2"}
    empty_tab = _board(env, tier="qualified", market="anytime_td", min_price=99999)
    assert empty_tab["picks"] == []
    assert empty_tab["games"] == body["games"]
    assert empty_tab["lines_as_of"] == body["lines_as_of"]
    # the game filter covers every scored game on this tab, even with filters applied
    assert _board(env, tier="all", side="under")["games"] == body["games"]
    assert body["counts"] == {"qualified": 2, "near_miss": 3}
    assert (
        next(g for g in body["games"] if g["event_id"] == "e2")["matchup"] == "KC @ DEN"
    )
    assert _board(env, tier="all", side="under")["picks"][-1]["player_id"] != "00-7"


def test_filters_tier_market_side(env):
    _seed_board(env)
    assert [p["tier"] for p in _board(env, tier="near_miss")["picks"]] == [
        "near_miss"
    ] * 4
    assert _ids(_board(env, market="anytime_td")) == [("00-3", "anytime_td")]
    assert _ids(_board(env, side="under")) == [("00-2", "passing_yards")]
    # counts honour every filter except tier
    assert _board(env, tier="qualified", market="anytime_td")["counts"] == {"qualified": 0, "near_miss": 1}  # fmt: skip


def test_min_price_semantics(env):
    _seed_board(env)
    assert ("00-5", "receiving_yards") not in _ids(
        _board(env, min_price=-200)
    )  # unpriced
    assert ("00-2", "passing_yards") not in _ids(
        _board(env, min_price=-200)
    )  # -250 < -200
    assert ("00-3", "anytime_td") in _ids(_board(env, min_price=100))


def test_week_default_previous_week_and_weeks_list(env):
    env.pick(season=2026, week=11, game_date=date(2026, 11, 15))
    env.pick(
        season=2026, week=12, game_date=W12, player_id="00-2", tier="none"
    )  # nothing published
    env.pick(season=2025, week=18, game_date=date(2026, 1, 4), player_id="00-3")
    body = _board(env)  # default = the open slate week 13: no run yet -> empty board
    assert (body["week"], body["run_at"], body["picks"], body["date"]) == (
        13,
        None,
        [],
        None,
    )
    assert body["previous_week"] == {
        "season": 2026,
        "week": 11,
    }  # 12 has no published pick
    assert body["weeks"] == [
        {"season": 2026, "week": 12, "label": "Week 12"},
        {"season": 2026, "week": 11, "label": "Week 11"},
        {"season": 2025, "week": 18, "label": "Week 18"},
    ]
    assert set(body) == BOARD_KEYS and body["counts"] == {
        "qualified": 0,
        "near_miss": 0,
    }
    past = _board(env, season=2026, week=11)
    assert past["date"] == "2026-11-15" and len(past["picks"]) == 1
    assert past["previous_week"] == {"season": 2025, "week": 18}
    assert _board(env, season=2025, week=18)["previous_week"] is None


def test_weeks_list_is_capped_at_25(env):
    for w in range(1, 31):
        env.pick(week=w, player_id=f"p{w}", game_date=W12)
    ws = _board(env)["weeks"]
    assert len(ws) == 25 and ws[0]["week"] == 30 and ws[-1]["week"] == 6


def test_default_week_is_the_newer_of_newest_run_and_saved_slate(env):
    env.pick(week=12, game_date=W12)
    assert api._default_week(env.db) == (2026, 13)  # saved slate is newer: no lines yet
    env.pick(week=14, game_date=W13 + timedelta(days=7))
    assert api._default_week(env.db) == (2026, 14)  # a run is newer than the slate
    env.db.query(NFLStreakPick).delete()
    env.db.query(NFLSlate).delete()
    env.db.commit()
    assert api._default_week(env.db) is None
    body = _board(env)  # neither: an empty board, no error
    assert (
        body["picks"] == [] and body["run_at"] is None and body["availability"] is None
    )


def test_unshown_rows_order_by_passes_near_history_then_score(env):  # review ordering
    ok, nr = f("l10", "L10", 10, 10), f("venue", "Home", 8, 9, status="near")
    env.pick(
        player_id="rookie", tier="none", total_games=2, rank_score=999, filters=[ok]
    )
    env.pick(
        player_id="deep", tier="none", total_games=40, rank_score=1, filters=[ok, ok]
    )
    env.pick(
        player_id="vet", tier="none", total_games=30, rank_score=5, filters=[ok, nr]
    )
    env.pick(
        player_id="vet2", tier="none", total_games=30, rank_score=9, filters=[ok, nr]
    )
    env.pick(player_id="shown")  # published rows still lead
    ids = [p["player_id"] for p in _board(env, tier="all")["picks"]]
    assert ids == ["shown", "deep", "vet2", "vet", "rookie"]


def test_season_without_week_is_the_newest_week_of_that_season_with_a_run(env):  # M9
    env.pick(season=2025, week=17, game_date=date(2026, 1, 3), player_id="a")
    env.pick(season=2025, week=18, game_date=date(2026, 1, 10), player_id="b")
    env.pick(season=2026, week=12, game_date=W12, player_id="c")
    body = _board(env, season=2025)
    assert (body["season"], body["week"]) == (2025, 18)
    assert [p["player_id"] for p in body["picks"]] == ["b"]
    body = _board(env, season=2024)  # no run that season: empty board, not 2026's week
    assert (body["season"], body["picks"]) == (2024, [])


def test_board_availability_comes_from_the_slate_row_of_its_week(env):
    env.pick(week=13)
    assert _board(env)["availability"] is None
    slate_store.record_run(env.db, 2026, 13, "report_pending", R1)
    api._CACHE.clear()
    assert _board(env)["availability"] == "report_pending"
    assert (
        _board(env, season=2026, week=12)["availability"] is None
    )  # no slate row for 12
    slate_store.record_run(env.db, 2026, 13, "reported", R2)
    api._CACHE.clear()
    assert _board(env)["availability"] == "reported"


def test_no_route_touches_the_schedule_or_network(env, monkeypatch):  # S3
    from app.services.etl.nfl import recv_yds_usage, schedule_source, streak_finder

    def boom(*a, **k):
        raise AssertionError("a request must not load a schedule")

    for mod in (streak_finder, schedule_source, recv_yds_usage):
        for name in dir(mod):
            if "schedule" in name.lower() and name.startswith(
                ("_load", "load", "import")
            ):
                monkeypatch.setattr(mod, name, boom)
    import nfl_data_py

    monkeypatch.setattr(nfl_data_py, "import_schedules", boom, raising=False)
    pick = env.pick()
    for path in ("", "/record", f"/{pick.id}"):
        assert env.get(path).status_code == 200
    assert env.get("", season=2026).status_code == 200
    assert env.get("", season=2026, week=13, tier="all").status_code == 200


def test_neutral_game_matchup_and_games_do_not_crash(env):
    env.pick(player_id="00-1", team="DAL", opponent="PHI", is_home=None)
    env.pick(player_id="00-2", team="PHI", opponent="DAL", is_home=None)
    body = _board(env)
    assert {p["matchup"] for p in body["picks"]} == {"DAL vs PHI"}
    assert all(p["is_home"] is None for p in body["picks"])
    assert [(g["away_abbr"], g["home_abbr"]) for g in body["games"]] == [("DAL", "PHI")]


def test_lines_as_of_uses_last_seen_before_run(env):
    env.pick()
    seed_quotes(env.db, [("fanduel", 70.5, -150, 120)], datetime(2026, 12, 2, 10, 0))
    seed_quotes(
        env.db, [("fanduel", 71.5, -110, -110)], datetime(2026, 12, 2, 13, 0)
    )  # after the run
    assert _board(env)["lines_as_of"] == "2026-12-02T10:00:00Z"


def test_graded_past_week_shape(env):
    env.pick(week=12, game_date=W12, result="hit", actual_value=91, run_at=datetime(2026, 11, 28, 12, 0, tzinfo=UTC))  # fmt: skip
    env.pick(week=12, game_date=W12, player_id="00-2", tier="near_miss", result="miss", actual_value=40, near_miss_reason="rate_short", run_at=datetime(2026, 11, 28, 12, 0, tzinfo=UTC))  # fmt: skip
    body = _board(env, season=2026, week=12)
    assert [(p["result"], p["actual_value"]) for p in body["picks"]] == [
        ("hit", 91),
        ("miss", 40),
    ]
    assert (body["week"], body["date"], body["counts"]) == (12, "2026-11-29", {"qualified": 1, "near_miss": 1})  # fmt: skip


def test_board_keeps_a_pick_whose_game_started_before_the_latest_run(env):
    env.pick(
        player_id="00-1", run_at=R1
    )  # game already kicked off by R2: not re-scored
    env.pick(player_id="00-2", run_at=R2)
    body = _board(env)
    assert {p["player_id"] for p in body["picks"]} == {"00-1", "00-2"}
    assert body["run_at"] == "2026-12-02T17:00:00Z"


def test_withdrawn_rows_after_live_ones_newest_row_wins(env):
    env.pick(player_id="00-1", run_at=R1, rank_score=10)
    env.pick(player_id="00-1", run_at=R2, rank_score=10, withdrawn_reason="line_moved")
    env.pick(player_id="00-2", run_at=R2, rank_score=1)
    body = _board(env)
    assert _ids(body) == [("00-2", "receiving_yards"), ("00-1", "receiving_yards")]
    assert [p["withdrawn_reason"] for p in body["picks"]] == [None, "line_moved"]
    assert body["counts"]["qualified"] == 1


# ---------- card ----------


def _seed_card(env):
    ids = {}

    def game(
        key,
        season,
        week,
        d,
        val,
        opp,
        home=True,
        snap=0.8,
        rest=7,
        pid="00-1",
        td=None,
        **kw,
    ):
        r = NFLPlayerGame(
            player_id=pid, season=season, week=week, game_date=d, team="DAL", opponent=opp,
            is_home=home, days_rest=rest, receiving_yards=val, rushing_tds=(td or 0),
            receiving_tds=0, offense_pct=snap, position="WR", **kw,
        )  # fmt: skip
        env.db.add(r)
        env.db.commit()
        ids[key] = r.id

    game("old", 2025, 14, date(2025, 12, 7), 95, "BAL")  # last season, used by l10
    game(
        "unused_old", 2025, 3, date(2025, 9, 21), 12, "PHI"
    )  # last season, no filter uses it
    game("g1", 2026, 9, date(2026, 11, 1), 88, "PHI", td=1)
    game("g2", 2026, 10, date(2026, 11, 8), 77, "NYG", False, rest=10)
    game(
        "g3", 2026, 11, date(2026, 11, 15), 12, "WAS", snap=0.1
    )  # under snaps: not counted
    game("g4", 2026, 12, date(2026, 11, 29), 70.5, "KC", td=2)  # push at 70.5
    game(
        "later", 2026, 13, date(2026, 12, 6), 99, "PHI"
    )  # the pick's own game: never shown
    game("other", 2026, 9, date(2026, 11, 1), 99, "PHI", pid="00-X")  # another player
    seed_quotes(env.db, [("fanduel", 70.5, -150, 120), ("draftkings", 70.5, -138, 110), ("draftkings", 80.5, 110, -140)], datetime(2026, 12, 2, 10, 0))  # fmt: skip
    seed_quotes(
        env.db, [("draftkings", 90.5, 300, -400)], datetime(2026, 12, 2, 13, 0)
    )  # after run
    filters = [
        f("l10", "L10", 4, 4, mn=10, ids=[ids[k] for k in ("old", "g1", "g2", "g4")]),
        f("position", "Def", 1, 1, mn=4, status="low_sample", note="vs soft rec D (PHI 28th)", ids=[ids["g1"]]),
        f("season", "Szn", 2, 2, mn=5, status="low_sample", ids=[ids["g1"], ids["g2"]]),
        f("venue", "Away", 1, 1, mn=4, status="low_sample", ids=[ids["g2"]]),
        f("rest", "Normal", 1, 1, mn=5, status="low_sample", ids=[ids["g1"]]),
    ]  # fmt: skip
    return env.pick(player_name="Player One", filters=filters), ids


def test_card_shape_game_log_and_matchup_games(env):
    pick, ids = _seed_card(env)
    r = env.get(f"/{pick.id}")
    assert r.status_code == 200, r.text
    card = r.json()
    assert (
        set(card) == CARD_KEYS
        and set(card["pick"]) == PICK_KEYS
        and card["pick"]["rank"] == 1
    )
    log = card["game_log"]
    assert [g["game_id"] for g in log] == [
        ids[k] for k in ("old", "g1", "g2", "g3", "g4")
    ]
    assert all(set(g) == LOG_KEYS and set(g["in"]) == IN_KEYS for g in log)
    assert "unused_old" not in {
        g["game_id"] for g in log
    }  # earlier season, no filter used it
    old, g1, g2, g3, g4 = log
    assert (old["season"], old["week"], old["in"]["l10"], old["in"]["season"]) == ("2025", 14, True, False)  # fmt: skip
    assert (g1["season"], g1["week"], g1["opponent_abbr"], g1["snap_pct"]) == (
        "2026",
        9,
        "PHI",
        0.8,
    )
    assert (
        g1["minutes"] is None
        and g1["counted"] is True
        and g1["excluded_reason"] is None
    )
    assert g1["result"] == "hit" and g1["value"] == 88 and g1["in"]["position"] is True
    assert (g3["counted"], g3["excluded_reason"], g3["snap_pct"]) == (
        False,
        "under_snaps",
        0.1,
    )
    assert g4["result"] == "push" and g4["value"] == 70.5
    assert (
        g2["is_home"] is False and g2["days_rest"] == 10 and g2["in"]["venue"] is True
    )
    # context only: this player's earlier games against this week's opponent (PHI)
    mg = card["matchup_games"]
    assert [m["date"] for m in mg] == ["2025-09-21", "2026-11-01"]
    assert all(set(m) == MATCHUP_GAME_KEYS for m in mg)
    assert mg[1] == {"date": "2026-11-01", "season": "2026", "week": 9, "opponent_abbr": "PHI", "value": 88, "snap_pct": 0.8, "result": "hit"}  # fmt: skip


def test_card_ladder_uses_this_seasons_counted_games_and_quotes_at_run(env):
    pick, _ = _seed_card(env)
    ladder = env.get(f"/{pick.id}").json()["ladder"]
    assert all(set(r) == LADDER_KEYS for r in ladder)
    by_line = {r["line"]: r for r in ladder}
    # published rung shows what was published; 80.5 comes from the best book at run time
    assert (by_line[70.5]["price"], by_line[70.5]["book"]) == (-150, "fanduel")
    assert (by_line[80.5]["price"], by_line[80.5]["book"]) == (110, "draftkings")
    assert by_line[90.5]["price"] is None  # quoted only after the run
    # counted 2026 games: 88, 77, 70.5 -> over 70.5 hits 2 of 2 (push dropped)
    assert (by_line[70.5]["hits"], by_line[70.5]["games"]) == (2, 2)


def test_card_anytime_td_ladder_published_yes_price_and_null_second_rung(env):
    pick, ids = _seed_card(env)
    td = env.pick(player_name="Player One", market="anytime_td", line=0.5, price=125, book="fanduel", filters=[f("l10", "L10", 2, 3, ids=[ids["g1"], ids["g2"], ids["g4"]])], tier="near_miss", near_miss_reason="rate_short")  # fmt: skip
    card = env.get(f"/{td.id}").json()
    assert [(r["line"], r["price"], r["book"]) for r in card["ladder"]] == [(0.5, 125, "fanduel"), (1.5, None, None)]  # fmt: skip
    assert [(r["hits"], r["games"]) for r in card["ladder"]] == [
        (2, 3),
        (1, 3),
    ]  # g1 1TD, g2 0, g4 2TD
    vals = {g["game_id"]: (g["value"], g["result"]) for g in card["game_log"]}
    assert vals[ids["g1"]] == (1, "hit") and vals[ids["g2"]] == (0, "miss") and vals[ids["g4"]] == (2, "hit")  # fmt: skip
    assert [r["offset"] for r in card["ladder"]] == [0, 1]
    assert card["pick"]["market_label"] == "Anytime TD"


def test_card_404_and_record_not_captured(env):
    assert env.get("/99999").status_code == 404
    env.pick()
    r = env.get("/record")  # would 422 if /{pick_id} captured it
    assert r.status_code == 200 and set(r.json()) == RECORD_KEYS


def test_card_rank_equals_board_rank_for_every_pick(env):
    _seed_board(env)
    for p in _board(env)["picks"]:
        assert env.get(f"/{p['id']}").json()["pick"]["rank"] == p["rank"]


# ---------- record ----------


def _seed_record(env):
    def p(d, run, result, **kw):
        t = datetime(2026, 11, d, run, 0, tzinfo=UTC)
        return env.pick(
            game_date=date(2026, 11, d), week=d, run_at=t, result=result, **kw
        )

    # A: published 12:00 at 74.5, withdrawn 17:00 -> counts once at the 12:00 line/price
    p(20, 12, "hit", player_id="a", line=74.5, price=-110, line_clv=0.5)
    p(
        20,
        17,
        "hit",
        player_id="a",
        line=80.5,
        price=-130,
        withdrawn_reason="line_moved",
    )
    # B: tier none at 12:00 (never counts), first shown at 17:00 as near_miss at +100
    p(21, 12, "hit", player_id="b", tier="none")
    p(
        21,
        17,
        "miss",
        player_id="b",
        tier="near_miss",
        price=100,
        near_miss_reason="rate_short",
    )
    p(22, 12, "push", player_id="c", price=-150)  # push counts as a pick, 0 units
    p(23, 12, "void", player_id="d")  # excluded
    p(24, 12, None, player_id="e")  # ungraded
    p(25, 12, "hit", player_id="f", market="passing_yards", price=-110, line_clv=1.0)
    p(26, 12, "miss", player_id="g", market="anytime_td", price=-120, line_clv=-0.5)
    p(30, 12, "hit", player_id="h")  # Nov 30: inside the window
    env.pick(
        game_date=date(2026, 10, 30), result="hit", player_id="i"
    )  # before the window


def test_record_first_published_rule_and_math(env):
    _seed_record(env)
    body = env.get("/record").json()
    assert set(body) == RECORD_KEYS
    assert (body["days"], body["from"], body["to"]) == (30, "2026-11-02", "2026-12-01")
    q, nm = body["tiers"]["qualified"], body["tiers"]["near_miss"]
    assert set(q) == TALLY_KEYS | {"avg_line_clv"} and set(nm) == set(q)
    # A hit, C push, F hit, G miss, H hit -> 5 picks
    assert (q["picks"], q["hits"], q["misses"], q["pushes"]) == (5, 3, 1, 1)
    assert q["hit_rate"] == 0.75 and q["avg_line_clv"] == 0.333  # 0.5, 1.0, -0.5
    assert (nm["picks"], nm["hits"], nm["misses"]) == (1, 0, 1) and nm["units"] == -1.0
    bm = body["by_market"]
    assert all(set(x) == BY_MARKET_KEYS for x in bm)
    assert [(x["tier"], x["market"], x["market_label"], x["picks"]) for x in bm] == [
        ("qualified", "passing_yards", "Pass Yds", 1), ("qualified", "receiving_yards", "Rec Yds", 3),
        ("qualified", "anytime_td", "Anytime TD", 1), ("near_miss", "receiving_yards", "Rec Yds", 1),
    ]  # fmt: skip


def test_record_first_published_is_per_season_week_player_market(env):
    t1, t2 = R1, R1 + timedelta(hours=5)
    env.pick(season=2025, week=13, game_date=date(2026, 11, 20), run_at=t1, result="hit", player_id="a", price=100)  # fmt: skip
    env.pick(season=2026, week=13, game_date=date(2026, 11, 21), run_at=t2, result="miss", player_id="a", price=100)  # fmt: skip
    q = env.get("/record").json()["tiers"]["qualified"]
    assert (q["picks"], q["hits"], q["misses"]) == (
        2,
        1,
        1,
    )  # same week number, different season


def test_record_empty_and_days_validation(env):
    body = env.get("/record", days=7).json()
    assert body["days"] == 7 and body["from"] == "2026-11-25"
    q = body["tiers"]["qualified"]
    assert (
        q["picks"] == 0
        and q["hit_rate"] is None
        and q["roi"] is None
        and q["avg_line_clv"] is None
    )
    assert body["by_market"] == []
    assert env.get("/record", days=0).status_code == 422
    assert env.get("/record", days=366).status_code == 422


def test_board_record_matches_record_endpoint(env):
    _seed_record(env)
    env.pick()
    rec = env.get("/record").json()["tiers"]
    board = _board(env)["record"]
    for t in ("qualified", "near_miss"):
        assert board[t] == rec[t]


# ---------- access ----------


FREE = {"subscription_tier": "free"}
PAID = {"subscription_tier": "PRO"}
ADMIN = {"subscription_tier": "free", "is_admin": True}


@pytest.mark.parametrize("path", ["", "/record", "/1"])
@pytest.mark.parametrize(
    "flag,user,status",
    [
        ("off", PAID, 404), ("off", ADMIN, 404), ("0", PAID, 404), ("", ADMIN, 404),
        ("admin", FREE, 404), ("admin", PAID, 404), ("admin", ADMIN, 200),
        ("all", FREE, 403), ("all", PAID, 200), ("all", ADMIN, 200),
        ("1", PAID, 200), ("true", FREE, 403),
        ("all", None, 401), ("admin", None, 401),
    ],
)  # fmt: skip
def test_access_matrix(env, monkeypatch, path, flag, user, status):
    monkeypatch.setenv("NFL_STREAK_FINDER_ENABLED", flag)
    env.user = user
    if path == "/1":
        env.pick()
    r = env.get(path)
    assert r.status_code == status, r.text
    if status == 404:
        assert r.json() == {"detail": "streak_finder_disabled"}


# ---------- cache ----------


def test_new_run_changes_cache_key_and_cache_is_used(env):
    env.pick()
    first = _board(env)
    _board(env)
    boards = [k for k in api._CACHE if ":board:" in k]
    assert len(boards) == 1 and all(
        k.startswith("nfl_streaks:board:2026:13:") for k in boards
    )
    env.pick(player_id="00-2", run_at=R2)
    second = _board(env)
    boards = [k for k in api._CACHE if ":board:" in k]
    assert len(boards) == 2 and any("17:00:00Z" in k for k in boards)
    assert (
        second["run_at"] == "2026-12-02T17:00:00Z"
        and first["run_at"] == "2026-12-02T12:00:00Z"
    )
    _board(env, side="over")  # filters are part of the key
    assert len([k for k in api._CACHE if ":board:" in k]) == 3


def test_ttl_expiry_rebuilds(env, monkeypatch):
    calls = []
    api._cached("k", lambda: calls.append(1) or {"a": 1})
    api._cached("k", lambda: calls.append(1) or {"a": 1})
    assert len(calls) == 1
    monkeypatch.setattr(api.ac.time, "monotonic", lambda: 10**9)
    api._cached("k", lambda: calls.append(1) or {"a": 1})
    assert len(calls) == 2


def test_record_has_own_key_and_board_header_reuses_it(env, monkeypatch):
    env.pick(game_date=TODAY)
    builds = []
    real = api._build_record
    monkeypatch.setattr(
        api, "_build_record", lambda *a: builds.append(a[1]) or real(*a)
    )
    _board(env)
    _board(env, side="over")
    assert builds == [30]
    env.get("/record")
    assert builds == [30]


def test_routes_are_sync_defs():
    import inspect

    for fn in (api.get_board, api.get_card, api.get_record, api.streak_access):
        assert not inspect.iscoroutinefunction(fn), fn.__name__


# ---------- contract / fixtures ----------


def test_router_registered_in_main_and_route_order():
    main = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text()
    assert "app.include_router(nfl_streaks_router)" in main
    assert "app.include_router(nba_streaks_router)" in main
    paths = [r.path for r in api.router.routes]
    assert paths.index("/api/v1/nfl/streaks/record") < paths.index(
        "/api/v1/nfl/streaks/{pick_id}"
    )


@pytest.mark.skipif(not FIXTURES.exists(), reason="api-fixtures.json not available")
def test_fixture_key_sets_match_endpoints(env):
    fx = json.loads(FIXTURES.read_text())
    for name in ("board", "board_all"):
        b = fx[name]
        assert (
            set(b) | {"availability"} == BOARD_KEYS and set(b["games"][0]) == GAME_KEYS
        )
        assert set(b["weeks"][0]) == {"season", "week", "label"}
        assert set(b["previous_week"]) == {"season", "week"}
        assert set(b["record"]["qualified"]) == TALLY_KEYS | {"avg_line_clv"}
        for p in b["picks"]:
            assert set(p) == PICK_KEYS and all(
                set(x) == FILTER_KEYS for x in p["filters"]
            )
    for name in ("card_receiving", "card_anytime_td"):
        c = fx[name]
        assert set(c) == CARD_KEYS and set(c["pick"]) == PICK_KEYS
        assert all(
            set(x) == LOG_KEYS and set(x["in"]) == IN_KEYS for x in c["game_log"]
        )
        assert all(set(x) == LADDER_KEYS for x in c["ladder"])
        assert all(set(x) == MATCHUP_GAME_KEYS for x in c["matchup_games"])
    assert set(fx["record"]) == RECORD_KEYS
    assert all(set(x) == BY_MARKET_KEYS for x in fx["record"]["by_market"])
    # the live endpoints return those same key sets
    _seed_board(env)
    body = _board(env)
    assert set(body) == set(fx["board"]) | {"availability"} and set(
        body["weeks"][0]
    ) == set(fx["board"]["weeks"][0])
    assert set(body["picks"][0]) == set(fx["board"]["picks"][0])
    env.db.query(
        NFLStreakPick
    ).delete()  # the card seed reuses the board seed's first pick
    env.db.commit()
    pick, _ = _seed_card(env)
    card = env.get(f"/{pick.id}").json()
    assert set(card) == set(fx["card_receiving"])
    assert set(card["game_log"][0]) == set(fx["card_receiving"]["game_log"][0])
    assert set(card["ladder"][0]) == set(fx["card_receiving"]["ladder"][0])
    assert set(card["matchup_games"][0]) == set(
        fx["card_receiving"]["matchup_games"][0]
    )
    assert set(env.get("/record").json()) == set(fx["record"])


def test_card_matchup_games_find_the_rams_stored_as_la(env):
    """The table keeps nflverse's 'LA'; picks store the normalised 'LAR'. The card must bridge it."""
    for wk, d, val in ((3, date(2026, 9, 27), 80), (5, date(2025, 10, 5), 60)):
        env.db.add(
            NFLPlayerGame(
                player_id="00-1", season=2026 if wk == 3 else 2025, week=wk, game_date=d,
                team="DAL", opponent="LA", is_home=True, days_rest=7, receiving_yards=val,
                offense_pct=0.8, position="WR",
            )
        )  # fmt: skip
    env.db.commit()
    pick = env.pick(opponent="LAR")
    card = env.get(f"/{pick.id}").json()
    assert [m["value"] for m in card["matchup_games"]] == [60, 80]
    assert {m["opponent_abbr"] for m in card["matchup_games"]} == {"LAR"}
    assert {g["opponent_abbr"] for g in card["game_log"]} == {"LAR"}
