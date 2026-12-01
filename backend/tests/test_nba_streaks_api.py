"""Streak Finder read API: board, card, record, access matrix, cache, contract key sets."""

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import nba_streaks as api
from app.core.auth import get_current_user
from app.core.database import Base, get_db
from app.models.predictions_models import (
    OddsLineSnapshot,
    RecentGames,
    StreakPick,
    TeamRoster,
    TodayActivePlayers,
)
from app.services.odds_snapshots import player_key

BOS, NYK, MIA, PHI = 1610612738, 1610612752, 1610612748, 1610612755
TODAY = date(2026, 11, 30)
UTC = timezone.utc
R1 = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
R2 = datetime(2026, 11, 30, 17, 0, tzinfo=UTC)

BOARD_KEYS = {
    "date", "run_at", "lines_as_of", "starters", "position_filter_enabled", "counts",
    "markets", "games", "record", "picks",
}  # fmt: skip
PICK_KEYS = {
    "id", "player_id", "player_name", "team_abbr", "opponent_abbr", "is_home", "event_id",
    "matchup", "tip_time", "market", "market_label", "side", "line", "price", "book",
    "best_price", "best_book", "current_line", "tier", "near_miss_reason", "near_miss_detail",
    "filters", "info_filters", "min_rate", "implied_prob", "edge", "total_games", "rank",
    "matchup_player", "warnings", "withdrawn_reason", "result", "actual_value",
}  # fmt: skip
FILTER_KEYS = {"key", "label", "hits", "games", "rate", "min_games", "status", "note"}
GAME_KEYS = {"event_id", "matchup", "away_abbr", "home_abbr", "tip_time"}
MATCHUP_PLAYER_KEYS = {"id", "name", "source"}
CARD_KEYS = {"pick", "game_log", "ladder", "matchup_games"}
LOG_KEYS = {
    "game_id", "date", "season", "opponent_abbr", "is_home", "days_rest", "minutes", "value",
    "counted", "excluded_reason", "result", "in",
}  # fmt: skip
IN_KEYS = {"l10", "position", "season", "venue", "rest"}
LADDER_KEYS = {"offset", "line", "hits", "games", "rate", "price", "book"}
MATCHUP_GAME_KEYS = {
    "date", "opponent_abbr", "value", "minutes", "opponent_player_minutes", "result",
}  # fmt: skip
TALLY_KEYS = {"picks", "hits", "misses", "pushes", "hit_rate", "units", "roi"}
RECORD_KEYS = {"days", "from", "to", "tiers", "by_market"}
BY_MARKET_KEYS = {"tier", "market", "market_label"} | TALLY_KEYS

FIXTURES = Path(
    os.environ.get(
        "STREAK_API_FIXTURES",
        "/Users/byetz/Development/YetAI/YetAI/.factory/streak-engine/artifacts/api-fixtures.json",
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
                for t in (
                    StreakPick,
                    RecentGames,
                    OddsLineSnapshot,
                    TeamRoster,
                    TodayActivePlayers,
                )
            ],
        )
        self.Session = sessionmaker(bind=self.engine)
        self.db = self.Session()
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

    def pick(self, **kw) -> StreakPick:
        d = dict(
            game_date=TODAY, run_at=R1, player_id=1, player_name="Player One", team_id=BOS,
            opponent_team_id=NYK, is_home=False, event_id="e1",
            commence_time=datetime(2026, 12, 1, 0, 30), market="points", side="over",
            line=22.5, price=-150, book="fanduel", best_price=-138, best_book="draftkings",
            current_line=22.5, tier="qualified", filters=[], warnings=[], min_rate=0.933,
            implied_prob=0.6, edge=0.333, rank_score=100, total_games=57,
        )  # fmt: skip
        d.update(kw)
        row = StreakPick(**d)
        self.db.add(row)
        self.db.commit()
        return row

    def get(self, path="", **params):
        return self.client.get(f"/api/v1/nba/streaks{path}", params=params)


class FakeCache:
    def __init__(self):
        self.store = {}
        self.keys = []

    async def get(self, key):
        self.keys.append(key)
        return self.store.get(key)

    async def set(self, key, data, expire_seconds=300):
        self.store[key] = json.loads(json.dumps(data))


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("NBA_STREAK_FINDER_ENABLED", "all")
    monkeypatch.setattr(api, "eastern_today", lambda: TODAY)
    monkeypatch.setattr(api, "cache_service", FakeCache())
    e = Env()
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
    pos = f("position", "Pos", 3, 3, mn=3, note="vs J. Brunson")
    pall = f(
        "position_all", "vs PG", 15, 17, status="info", mn=0, note="all opposing PGs"
    )
    base = [
        f("l10", "L10", 10, 10, mn=10),
        pos,
        f("season", "Szn", 17, 18, mn=10),
        pall,
    ]
    env.db.add(
        TeamRoster(
            team_id=NYK, player_id=77, player_name="Jalen Brunson", last_updated=R1
        )
    )
    env.db.commit()
    env.pick(
        player_id=1,
        market="points",
        rank_score=50,
        filters=base,
        matchup_player_id=77,
        matchup_source="projected",
    )
    env.pick(
        player_id=2,
        market="assists",
        side="under",
        rank_score=90,
        price=-250,
        is_home=True,
        team_id=NYK,
        opponent_team_id=BOS,
    )
    env.pick(
        player_id=3, market="rebounds", tier="near_miss", rank_score=70, price=-300,
        near_miss_reason="rate_short", warnings=["questionable"],
        filters=[f("l10", "L10", 10, 10, mn=10), f("venue", "Away", 8, 9, status="near")],
    )  # fmt: skip
    env.pick(
        player_id=4,
        market="points",
        tier="near_miss",
        rank_score=60,
        price=-110,
        near_miss_reason="rate_short",
        filters=[f("venue", "Home", 8, 9, status="near")],
    )
    env.pick(
        player_id=5,
        market="points",
        tier="near_miss",
        rank_score=80,
        price=None,
        near_miss_reason="rate_short",
        filters=[f("venue", "Home", 7, 8, status="near")],
    )
    env.pick(
        player_id=6,
        market="blocks",
        tier="near_miss",
        rank_score=99,
        withdrawn_reason="line_moved",
        filters=[f("venue", "Home", 8, 9, status="near")],
    )
    env.pick(player_id=7, market="points", tier="none", rank_score=1000)
    env.pick(
        player_id=8,
        market="points",
        rank_score=500,
        withdrawn_reason="ruled_out",
        run_at=R1,
    )
    # an older run's unpublished (tier none) row never shows
    env.pick(
        player_id=9,
        market="points",
        tier="none",
        run_at=datetime(2026, 11, 30, 9, 0, tzinfo=UTC),
    )


def test_board_shape_order_and_counts(env):
    _seed_board(env)
    body = _board(env)
    assert set(body) == BOARD_KEYS
    assert body["date"] == "2026-11-30" and body["run_at"] == "2026-11-30T12:00:00Z"
    assert body["starters"] == "projected" and body["position_filter_enabled"] is True
    assert body["markets"] == [
        "points",
        "rebounds",
        "assists",
        "three_pt_made",
        "pra",
        "steals",
        "blocks",
    ]
    assert set(body["record"]) == {"days", "qualified", "near_miss"}
    assert set(body["record"]["qualified"]) == TALLY_KEYS
    # live qualified (2, 1), near_miss by rank_score (5, 3, 4), then withdrawn (qualified, near_miss)
    assert _ids(body) == [
        (2, "assists"), (1, "points"),
        (5, "points"), (3, "rebounds"), (4, "points"),
        (8, "points"), (6, "blocks"),
    ]  # fmt: skip
    assert [p["rank"] for p in body["picks"]] == [1, 2, 1, 2, 3, None, None]
    assert body["counts"] == {"qualified": 2, "near_miss": 3}
    assert 7 not in [p["player_id"] for p in body["picks"]]  # tier none never shown
    assert 9 not in [p["player_id"] for p in body["picks"]]  # older run


def test_pick_object_exact_shape(env):
    _seed_board(env)
    body = _board(env)
    tatum = next(p for p in body["picks"] if p["player_id"] == 1)
    assert set(tatum) == PICK_KEYS
    assert tatum["team_abbr"] == "BOS" and tatum["opponent_abbr"] == "NYK"
    assert (
        tatum["matchup"] == "BOS @ NYK" and tatum["tip_time"] == "2026-12-01T00:30:00Z"
    )
    assert tatum["market_label"] == "PTS"
    assert [x["key"] for x in tatum["filters"]] == ["l10", "position", "season"]
    assert all(set(x) == FILTER_KEYS for x in tatum["filters"])  # game_ids stripped
    assert [x["key"] for x in tatum["info_filters"]] == ["position_all"]
    assert set(tatum["info_filters"][0]) == FILTER_KEYS
    assert tatum["matchup_player"] == {
        "id": 77,
        "name": "Jalen Brunson",
        "source": "projected",
    }
    assert set(tatum["matchup_player"]) == MATCHUP_PLAYER_KEYS
    assert tatum["min_rate"] == 0.933 and tatum["edge"] == 0.333
    other = next(p for p in body["picks"] if p["player_id"] == 2)
    assert other["matchup_player"] is None and other["info_filters"] == []
    assert other["matchup"] == "BOS @ NYK" and other["is_home"] is True
    near = next(p for p in body["picks"] if p["player_id"] == 3)
    assert near["near_miss_detail"] == "Away 8/9 (89%)" and near["warnings"] == [
        "questionable"
    ]
    assert set(body["games"][0]) == GAME_KEYS
    assert body["games"] == [
        {
            "event_id": "e1",
            "matchup": "BOS @ NYK",
            "away_abbr": "BOS",
            "home_abbr": "NYK",
            "tip_time": "2026-12-01T00:30:00Z",
        }
    ]


def test_filters_tier_market_side(env):
    _seed_board(env)
    assert set(_ids(_board(env, tier="qualified"))) == {
        (2, "assists"),
        (1, "points"),
        (8, "points"),
    }
    nm = _board(env, tier="near_miss")
    # counts ignore the tier filter (tab badges) but honour the others
    assert nm["counts"] == {"qualified": 2, "near_miss": 3}
    assert _ids(_board(env, market="points")) == [
        (1, "points"),
        (5, "points"),
        (4, "points"),
        (8, "points"),
    ]
    body = _board(env, side="under")
    assert _ids(body) == [(2, "assists")] and body["counts"] == {
        "qualified": 1,
        "near_miss": 0,
    }
    # ranks are within the filtered list
    assert [p["rank"] for p in _board(env, market="points")["picks"]] == [1, 1, 2, None]


def test_min_price_semantics(env):
    _seed_board(env)
    body = _board(env, min_price=-250)
    ids = {p["player_id"] for p in body["picks"]}
    assert 2 in ids  # -250 kept
    assert 4 in ids  # -110 kept
    assert 3 not in ids  # -300 dropped
    assert 5 not in ids  # no price dropped
    assert body["counts"] == {"qualified": 2, "near_miss": 1}
    assert 3 in {p["player_id"] for p in _board(env)["picks"]}  # no min_price keeps all


def test_empty_date_same_shape(env):
    _seed_board(env)
    body = _board(env, date="2026-12-24")
    assert set(body) == BOARD_KEYS
    assert body["run_at"] is None and body["lines_as_of"] is None
    assert body["counts"] == {"qualified": 0, "near_miss": 0}
    assert body["picks"] == [] and body["games"] == []


def test_lines_as_of_uses_last_seen_before_run(env):
    env.pick()
    for last, mkt in (
        (datetime(2026, 11, 30, 11, 42), "points"),
        (datetime(2026, 11, 30, 13, 0), "points"),  # after run_at
        (datetime(2026, 11, 30, 11, 55), "moneyline_x"),  # not a prop market
    ):
        env.db.add(
            OddsLineSnapshot(
                sport="basketball_nba", event_id="e1", game_date=TODAY, market=mkt, book="fanduel",
                first_seen_at=datetime(2026, 11, 30, 10, 0), last_seen_at=last,
            )
        )  # fmt: skip
    env.db.commit()
    assert _board(env)["lines_as_of"] == "2026-11-30T11:42:00Z"


def test_past_date_graded_shape(env):
    d = date(2026, 11, 20)
    env.pick(
        game_date=d,
        run_at=datetime(2026, 11, 20, 12, 0, tzinfo=UTC),
        result="hit",
        actual_value=27.0,
    )
    env.pick(
        game_date=d,
        run_at=datetime(2026, 11, 20, 12, 0, tzinfo=UTC),
        player_id=2,
        result="miss",
        actual_value=18.5,
    )
    body = _board(env, date="2026-11-20")
    assert [(p["result"], p["actual_value"]) for p in body["picks"]] == [
        ("hit", 27),
        ("miss", 18.5),
    ]
    assert all(set(p) == PICK_KEYS for p in body["picks"])


def test_past_date_board_keeps_picks_whose_game_started_before_the_last_run(env):
    # the run stops re-scoring a prop once its game tips, so a late run lacks the early games;
    # a past date must still show every published pick, at its newest row, with the result
    d = date(2026, 11, 20)
    early, late = (datetime(2026, 11, 20, h, 0, tzinfo=UTC) for h in (17, 22))
    env.pick(game_date=d, run_at=early, player_id=1, result="hit", actual_value=27.0)
    env.pick(game_date=d, run_at=early, player_id=2, result="miss", actual_value=10.0)
    env.pick(
        game_date=d,
        run_at=late,
        player_id=2,
        result="miss",
        actual_value=10.0,
        line=21.5,
    )
    env.pick(game_date=d, run_at=late, player_id=3, result="hit", actual_value=30.0)
    body = _board(env, date="2026-11-20")
    assert sorted(p["player_id"] for p in body["picks"]) == [1, 2, 3]
    assert [p["line"] for p in body["picks"] if p["player_id"] == 2] == [21.5]
    assert body["counts"]["qualified"] == 3 and body["run_at"].startswith(
        "2026-11-20T22"
    )


# ---------- card ----------


def _seed_card(env):
    ids = {}

    def game(key, d, pts, minutes, opp, home, rest=2, pid=1, api_id=None):
        r = RecentGames(
            player_id=pid, game_date=d, opponent_team_id=opp, points=pts, minutes=minutes,
            home_game=home, days_rest=rest, api_game_id=api_id,
        )  # fmt: skip
        env.db.add(r)
        env.db.commit()
        ids[key] = r.id
        return r

    game("old", date(2026, 4, 1), 28, 36.0, PHI, True)  # last season, used by l10
    game("unused_old", date(2026, 3, 1), 12, 30.0, PHI, True)  # last season, not used
    game("pre", date(2026, 10, 10), 40, 30.0, PHI, True)  # preseason, before opener
    spec = [
        ("g1", date(2026, 10, 22), 27, 35.1, NYK, True, None),
        ("g2", date(2026, 10, 24), 29, 37.4, NYK, False, 2),
        ("g3", date(2026, 10, 26), 18, 30.0, MIA, False, 2),
        ("g4", date(2026, 10, 28), 5, 6.0, MIA, True, 2),  # under the minutes cutoff
        ("g5", date(2026, 10, 30), 22.5, 33.0, MIA, True, 2),  # push
    ]
    for key, d, pts, mn, opp, home, rest in spec:
        game(key, d, pts, mn, opp, home, rest, api_id=9000 + len(ids))
    game("later", date(2026, 11, 30), 99, 30.0, NYK, True)  # same day, must not appear
    # opposing starter rows in the same games as g1/g2
    for key in ("g1", "g2"):
        r = env.db.get(RecentGames, ids[key])
        game(
            "opp_" + key,
            r.game_date,
            10,
            33.0 if key == "g1" else 30.5,
            BOS,
            False,
            pid=77,
            api_id=r.api_game_id,
        )
    env.db.add(
        TeamRoster(
            team_id=NYK, player_id=77, player_name="Jalen Brunson", last_updated=R1
        )
    )
    # quotes: fanduel at 22.5; draftkings at 21.5/22.5; one that appears after the run
    first = datetime(2026, 11, 30, 10, 0)
    for book, line, over, under, seen in (
        ("fanduel", 22.5, -150, 120, first),
        ("draftkings", 22.5, -138, 110, first),
        ("draftkings", 21.5, -200, 160, first),
        ("draftkings", 24.5, 110, -140, datetime(2026, 11, 30, 13, 0)),
    ):
        env.db.add(
            OddsLineSnapshot(
                sport="basketball_nba", event_id="e1", game_date=TODAY, market="points",
                player_name="Jayson Tatum", player_key=player_key("Jayson Tatum"), book=book,
                line=line, over_price=over, under_price=under, first_seen_at=seen, last_seen_at=seen,
            )
        )  # fmt: skip
    env.db.commit()
    filters = [
        f("l10", "L10", 4, 5, mn=10, status="fail", ids=[ids[k] for k in ("old", "g1", "g2", "g3", "g5")]),
        f("position", "Pos", 2, 2, mn=3, status="low_sample", note="vs J. Brunson", ids=[ids["g1"], ids["g2"]]),
        f("season", "Szn", 2, 3, mn=10, status="low_sample", ids=[ids[k] for k in ("g1", "g2", "g3", "g5")]),
        f("venue", "Away", 1, 2, mn=5, status="low_sample", ids=[ids["g2"], ids["g3"]]),
        f("rest", "Rested", 2, 3, mn=5, status="low_sample", ids=[ids["g2"], ids["g3"], ids["g5"]]),
        f("position_all", "vs PG", 2, 2, status="info", mn=0, ids=[ids["g1"]]),
    ]  # fmt: skip
    pick = env.pick(
        player_name="Jayson Tatum", filters=filters, matchup_player_id=77, matchup_source="projected",
    )  # fmt: skip
    return pick, ids


def test_card_shape_and_contents(env):
    pick, ids = _seed_card(env)
    r = env.get(f"/{pick.id}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == CARD_KEYS
    assert body["pick"] == _board(env)["picks"][0]
    log = body["game_log"]
    assert all(set(x) == LOG_KEYS and set(x["in"]) == IN_KEYS for x in log)
    got = [x["game_id"] for x in log]
    # oldest -> newest; preseason, unused last-season game and same-day game are absent
    assert got == [ids[k] for k in ("old", "g1", "g2", "g3", "g4", "g5")]
    by = {x["game_id"]: x for x in log}
    assert (
        by[ids["old"]]["season"] == "2025-26" and by[ids["g1"]]["season"] == "2026-27"
    )
    assert (
        by[ids["g4"]]["counted"] is False
        and by[ids["g4"]]["excluded_reason"] == "under_minutes"
    )
    assert by[ids["g4"]]["result"] == "miss"  # result also for greyed rows
    assert by[ids["g1"]]["counted"] is True and by[ids["g1"]]["excluded_reason"] is None
    assert by[ids["g1"]]["value"] == 27 and by[ids["g1"]]["minutes"] == 35.1
    assert [by[ids[k]]["result"] for k in ("old", "g1", "g3", "g5")] == [
        "hit",
        "hit",
        "miss",
        "push",
    ]
    assert by[ids["g1"]]["in"] == {
        "l10": True,
        "position": True,
        "season": True,
        "venue": False,
        "rest": False,
    }
    assert (
        by[ids["old"]]["in"]["season"] is False and by[ids["old"]]["in"]["l10"] is True
    )
    assert by[ids["g4"]]["in"] == {k: False for k in IN_KEYS}


def test_card_ladder_with_quotes(env):
    pick, ids = _seed_card(env)
    ladder = env.get(f"/{pick.id}").json()["ladder"]
    assert [x["offset"] for x in ladder] == [-3, -2, -1, 0, 1, 2, 3]
    assert all(set(x) == LADDER_KEYS for x in ladder)
    by = {x["offset"]: x for x in ladder}
    # counted this-season games before the date: 27, 29, 18, 22.5 (g4 greyed out)
    assert (by[0]["hits"], by[0]["games"], by[0]["rate"]) == (
        2,
        3,
        0.667,
    )  # push dropped
    assert (by[-3]["line"], by[-3]["hits"], by[-3]["games"], by[-3]["rate"]) == (
        19.5,
        3,
        4,
        0.75,
    )
    assert (by[0]["price"], by[0]["book"]) == (-150, "fanduel")  # the pick's own book
    assert (by[-1]["price"], by[-1]["book"]) == (
        -200,
        "draftkings",
    )  # best offerable at 21.5
    assert (by[-3]["price"], by[-3]["book"]) == (None, None)
    assert by[2]["price"] is None  # the 24.5 quote appeared after run_at


def test_card_matchup_games(env):
    pick, ids = _seed_card(env)
    mg = env.get(f"/{pick.id}").json()["matchup_games"]
    assert [set(x) for x in mg] == [MATCHUP_GAME_KEYS] * 2
    assert [
        (
            x["date"],
            x["opponent_abbr"],
            x["value"],
            x["opponent_player_minutes"],
            x["result"],
        )
        for x in mg
    ] == [
        ("2026-10-22", "NYK", 27, 33.0, "hit"),
        ("2026-10-24", "NYK", 29, 30.5, "hit"),
    ]
    # fallback filter -> no matchup games
    row = env.db.get(StreakPick, pick.id)
    row.filters = [
        {**x, "status": "fallback"} if x["key"] == "position" else x
        for x in row.filters
    ]
    env.db.commit()
    assert env.get(f"/{pick.id}").json()["matchup_games"] == []


def test_card_404_and_record_not_captured(env):
    assert env.get("/99999").status_code == 404
    env.pick()
    r = env.get("/record")  # would 422 if /{pick_id} captured it
    assert r.status_code == 200 and set(r.json()) == RECORD_KEYS


# ---------- record ----------


def _seed_record(env):
    def p(d, run, result, **kw):
        t = datetime(2026, 11, d, run, 0, tzinfo=UTC)
        return env.pick(game_date=date(2026, 11, d), run_at=t, result=result, **kw)

    # A: published 12:00 at 24.5, withdrawn 17:00 -> counts once at the 12:00 line/price
    p(20, 12, "hit", player_id=10, line=24.5, price=-110, line_clv=0.5)
    p(20, 17, "hit", player_id=10, line=26.5, price=-130, withdrawn_reason="line_moved")
    # B: tier none at 12:00 (never counts), first shown at 17:00 as near_miss at +100
    p(21, 12, "hit", player_id=11, tier="none", line=20.5)
    p(
        21,
        17,
        "miss",
        player_id=11,
        tier="near_miss",
        line=21.5,
        price=100,
        near_miss_reason="rate_short",
    )
    p(22, 12, "push", player_id=12, price=-150)  # push counts as a pick, 0 units
    p(23, 12, "void", player_id=13)  # excluded
    p(24, 12, None, player_id=14)  # ungraded, excluded
    p(25, 12, "hit", player_id=15, market="rebounds", price=-110, line_clv=1.0)
    p(26, 12, "miss", player_id=16, market="assists", price=-120, line_clv=-0.5)
    p(30, 12, "hit", player_id=17)  # today: outside the window
    env.pick(
        game_date=date(2026, 10, 30), result="hit", player_id=18
    )  # before the window


def test_record_first_published_rule_and_math(env):
    _seed_record(env)
    r = env.get("/record")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == RECORD_KEYS
    assert (body["days"], body["from"], body["to"]) == (30, "2026-10-31", "2026-11-29")
    q, nm = body["tiers"]["qualified"], body["tiers"]["near_miss"]
    assert set(q) == TALLY_KEYS | {"avg_line_clv"} and set(nm) == set(q)
    # A hit @-110 (+0.909), C push, F hit @-110 (+0.909), G miss -> 4 picks
    assert (q["picks"], q["hits"], q["misses"], q["pushes"]) == (4, 2, 1, 1)
    assert q["hit_rate"] == 0.667
    assert q["units"] == 0.82 and q["roi"] == 0.205
    assert q["avg_line_clv"] == 0.333  # mean of 0.5, 1.0, -0.5 (push has none)
    assert (nm["picks"], nm["hits"], nm["misses"], nm["pushes"]) == (1, 0, 1, 0)
    assert nm["hit_rate"] == 0.0 and nm["units"] == -1.0 and nm["roi"] == -1.0
    assert nm["avg_line_clv"] is None
    bm = body["by_market"]
    assert all(set(x) == BY_MARKET_KEYS for x in bm)
    assert [(x["tier"], x["market"], x["picks"]) for x in bm] == [
        ("qualified", "points", 2), ("qualified", "rebounds", 1), ("qualified", "assists", 1),
        ("near_miss", "points", 1),
    ]  # fmt: skip
    assert bm[0]["market_label"] == "PTS" and bm[0]["units"] == 0.91


def test_record_empty_and_days_validation(env):
    body = env.get("/record", days=7).json()
    assert body["days"] == 7 and body["from"] == "2026-11-23"
    assert (
        body["tiers"]["qualified"]["picks"] == 0
        and body["tiers"]["qualified"]["hit_rate"] is None
    )
    assert (
        body["tiers"]["qualified"]["roi"] is None
        and body["tiers"]["qualified"]["avg_line_clv"] is None
    )
    assert body["by_market"] == []
    assert env.get("/record", days=0).status_code == 422
    assert env.get("/record", days=366).status_code == 422
    assert env.get("/record", days=365).status_code == 200


def test_board_record_matches_record_endpoint(env):
    _seed_record(env)
    env.pick(game_date=TODAY)
    rec = env.get("/record").json()["tiers"]
    board = _board(env)["record"]
    for t in ("qualified", "near_miss"):
        assert board[t] == {k: v for k, v in rec[t].items() if k != "avg_line_clv"}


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
    monkeypatch.setenv("NBA_STREAK_FINDER_ENABLED", flag)
    env.user = user
    if path == "/1":
        env.pick()  # card with id 1 exists
    r = env.get(path)
    assert r.status_code == status, r.text
    if status == 404:
        assert r.json() == {"detail": "streak_finder_disabled"}


# ---------- cache ----------


def test_new_run_changes_cache_key_and_cache_is_used(env):
    env.pick()
    cache = api.cache_service
    first = _board(env)
    _board(env)
    assert len(cache.store) == 1  # second identical call is a hit
    env.pick(player_id=2, run_at=R2)
    second = _board(env)
    assert (
        len(cache.store) == 2 and len(set(cache.keys)) == 2
    )  # latest run_at is in the key
    assert (
        second["run_at"] == "2026-11-30T17:00:00Z"
        and first["run_at"] == "2026-11-30T12:00:00Z"
    )
    k = [k for k in cache.store if "board" in k]
    assert any("17:00:00Z" in x for x in k) and any("12:00:00Z" in x for x in k)
    # filters are part of the key
    _board(env, side="over")
    assert len(cache.store) == 3


def test_cache_failure_does_not_break_response(env, monkeypatch):
    env.pick()

    class Broken:
        async def get(self, key):
            raise RuntimeError("redis down")

        async def set(self, *a, **k):
            raise RuntimeError("redis down")

    monkeypatch.setattr(api, "cache_service", Broken())
    assert env.get("").status_code == 200
    assert env.get("/record").status_code == 200


# ---------- contract / fixtures ----------


def test_router_registered_in_main_and_route_order():
    # app.main connects to a database on import, so check the source instead.
    main = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text()
    assert "app.include_router(nba_streaks_router)" in main
    paths = [r.path for r in api.router.routes]
    assert paths.index("/api/v1/nba/streaks/record") < paths.index(
        "/api/v1/nba/streaks/{pick_id}"
    )


@pytest.mark.skipif(not FIXTURES.exists(), reason="api-fixtures.json not available")
def test_fixture_key_sets_match_endpoints(env):
    fx = json.loads(FIXTURES.read_text())
    assert set(fx["board"]) == BOARD_KEYS
    assert set(fx["board"]["games"][0]) == GAME_KEYS
    assert set(fx["board"]["record"]["qualified"]) == TALLY_KEYS
    for p in fx["board"]["picks"]:
        assert set(p) == PICK_KEYS
        assert all(set(x) == FILTER_KEYS for x in p["filters"] + p["info_filters"])
        if p["matchup_player"]:
            assert set(p["matchup_player"]) == MATCHUP_PLAYER_KEYS
    for c in fx["cards"]:
        assert set(c) == CARD_KEYS and set(c["pick"]) == PICK_KEYS
        assert all(
            set(x) == LOG_KEYS and set(x["in"]) == IN_KEYS for x in c["game_log"]
        )
        assert all(set(x) == LADDER_KEYS for x in c["ladder"])
        assert all(set(x) == MATCHUP_GAME_KEYS for x in c["matchup_games"])
    rec = fx["record"]
    assert set(rec) == RECORD_KEYS
    assert set(rec["tiers"]["qualified"]) == TALLY_KEYS | {"avg_line_clv"}
    assert all(set(x) == BY_MARKET_KEYS for x in rec["by_market"])
    # and the live endpoints return those same key sets (checked against the constants above)
    _seed_board(env)
    assert set(_board(env)) == set(fx["board"])
    assert set(_board(env)["picks"][0]) == set(fx["board"]["picks"][0])
    env2 = Env()  # the board seed already used (player 1, points, R1)
    pick, _ = _seed_card(env2)
    card = env2.get(f"/{pick.id}").json()
    assert set(card) == set(fx["cards"][0])
    assert set(card["game_log"][0]) == set(fx["cards"][0]["game_log"][0])
    assert set(card["ladder"][0]) == set(fx["cards"][0]["ladder"][0])
    assert set(env2.get("/record").json()) == set(rec)


def test_today_board_keeps_a_pick_whose_game_tipped_before_the_latest_run(env):
    """The run neither re-scores nor carries a prop once its game starts, so the 12:00 row of
    an early game must still show after a 17:00 run; a later run's row replaces an earlier one;
    counts ignore the tier filter so each tab carries both badges."""
    early = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    late = datetime(2026, 11, 30, 17, 0, tzinfo=UTC)
    env.pick(
        player_id=1, market="points", run_at=early
    )  # early game, not in the late run
    env.pick(player_id=2, market="points", run_at=early, line=20.5)
    env.pick(player_id=2, market="points", run_at=late, line=21.5, tier="near_miss")
    body = _board(env)
    assert body["run_at"] == "2026-11-30T17:00:00Z"
    by_player = {p["player_id"]: p for p in body["picks"]}
    assert set(by_player) == {1, 2}
    assert by_player[2]["line"] == 21.5 and by_player[2]["tier"] == "near_miss"
    q = _board(env, tier="qualified")
    assert [p["player_id"] for p in q["picks"]] == [1]
    assert q["counts"] == {"qualified": 1, "near_miss": 1}


def test_record_units_and_roi_skip_picks_without_a_posted_price(env):
    """An unpriced pick still counts as a hit/miss but is never booked at an assumed -110."""
    t = lambda d: datetime(2026, 11, d, 12, 0, tzinfo=UTC)  # noqa: E731
    env.pick(
        game_date=date(2026, 11, 20),
        run_at=t(20),
        result="hit",
        player_id=1,
        price=-110,
    )
    env.pick(
        game_date=date(2026, 11, 21),
        run_at=t(21),
        result="hit",
        player_id=2,
        price=None,
    )
    env.pick(
        game_date=date(2026, 11, 22),
        run_at=t(22),
        result="miss",
        player_id=3,
        price=None,
    )
    q = env.get("/record").json()["tiers"]["qualified"]
    assert (q["picks"], q["hits"], q["misses"]) == (3, 2, 1)
    assert q["units"] == 0.91  # only the priced hit @-110
    assert q["roi"] == 0.909  # 0.909 units / 1 priced pick
