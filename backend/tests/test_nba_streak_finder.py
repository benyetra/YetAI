"""Streak Finder run: line of record, best price, drops, flag, idempotence, withdrawals,
matchup game ids, rest/venue, runtime. sqlite in-memory, only the tables the run reads."""

import importlib.util
import sys
import time
import types
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.database_models import PipelineSchedule
from app.models.predictions_models import (
    OddsLineSnapshot,
    PlayerExpectedMinutes,
    PlayerInjuryStatus,
    RecentGames,
    StreakPick,
    TeamRoster,
    TodayActivePlayers,
)
from app.services import odds_snapshots as snaps
from app.services.etl.nba import streak_finder as sf
from app.services.etl.nba import streak_scoring as sc
from app.services.etl.nba._fanduel_lines import PROP_MARKETS
from app.services.etl.nba.streak_config import load_config

NOW = datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc)  # 12:00 ET, game date 11-30
TODAY = date(2026, 11, 30)
TIP = datetime(2026, 12, 1, 0, 30)  # naive UTC
SEEN = datetime(2026, 11, 30, 15, 0)
TABLES = (
    PipelineSchedule,
    StreakPick,
    OddsLineSnapshot,
    RecentGames,
    TodayActivePlayers,
    PlayerInjuryStatus,
    PlayerExpectedMinutes,
    TeamRoster,
)
_SLOT_TABLE = {
    "PG": ("PG",),
    "SG": ("SG",),
    "SF": ("SF",),
    "PF": ("PF",),
    "C": ("C",),
    "G": ("PG", "SG"),
    "G-F": ("SG", "SF"),
    "F": ("SF", "PF"),
    "F-C": ("PF", "C"),
}


def _stub_positions() -> types.ModuleType:
    """Minimal STREAK-COMMON contract: exact positions first, then coarse in fixed order."""
    m = types.ModuleType("app.services.etl.nba._positions")
    m.SLOTS = ("PG", "SG", "SF", "PF", "C")
    m.position_slots = lambda t: _SLOT_TABLE.get((t or "").upper(), ())

    def assign(players, overrides=None):
        out = {}
        for p in players:
            s = m.position_slots(p.get("position"))
            if len(s) == 1 and s[0] not in out.values():
                out[p["player_id"]] = s[0]
        for p in players:
            if p["player_id"] in out:
                continue
            free = [s for s in m.SLOTS if s not in out.values()]
            pick = [s for s in m.position_slots(p.get("position")) if s in free] or free
            if pick:
                out[p["player_id"]] = pick[0]
        return out

    m.assign_lineup_slots = assign
    return m


def _stub_context() -> types.ModuleType:
    m = types.ModuleType("app.services.etl.nba._game_context")
    m.fill_game_context = lambda db, since=None, dry_run=False: {}
    return m


class World:
    """One in-memory league day: players, history, lines."""

    def __init__(self, monkeypatch, position_filter=False):
        self.mp = monkeypatch
        monkeypatch.setenv("NBA_STREAK_FINDER_ENABLED", "1")
        for name, stub in (
            ("_positions", _stub_positions),
            ("_game_context", _stub_context),
        ):
            full = f"app.services.etl.nba.{name}"
            if full not in sys.modules and importlib.util.find_spec(full) is None:
                monkeypatch.setitem(sys.modules, full, stub())
        cfg = replace(load_config(), position_filter_enabled=position_filter)
        monkeypatch.setattr(sf, "load_config", lambda: cfg)
        engine = create_engine("sqlite://")
        for t in TABLES:
            t.__table__.create(engine)
        self.db = sessionmaker(bind=engine)()
        self.keys = {}
        monkeypatch.setattr(sf, "_load_player_keys", lambda db: dict(self.keys))

    # -- data
    def player(
        self,
        pid,
        name,
        team=10,
        opp=20,
        home=True,
        pos="PG",
        n=12,
        stats=None,
        em=30.0,
        first=date(2026, 10, 21),
        season_rows=True,
        mapped=True,
    ):
        self.db.add(
            TodayActivePlayers(
                player_id=pid,
                player_name=name,
                position=pos,
                team_id=team,
                team_name=f"T{team}",
                opponent_team_id=opp,
                opponent_team_name=f"T{opp}",
                game_date=TODAY,
                is_home_game=home,
            )
        )
        self.db.add(
            PlayerExpectedMinutes(
                player_id=pid,
                player_name=name,
                expected_minutes_today=em,
                is_starter=True,
                avg_minutes_5=em,
            )
        )
        if mapped:
            self.keys[snaps.player_key(name)] = pid
        if season_rows:
            self.games(pid, team, opp, n, stats or {}, first)
        self.db.commit()

    def games(self, pid, team, opp, n, stats=None, first=date(2026, 10, 21), **over):
        """n games two days apart from ``first``; every stat defaults to 30."""
        base = {c: 30.0 for c in sf.STAT_COLS}
        base.update(stats or {})
        for i in range(n):
            row = dict(
                player_id=pid,
                game_date=first + timedelta(days=2 * i),
                opponent_team_id=opp,
                team_id=team,
                home_game=i % 2 == 0,
                days_rest=None if i == 0 else 2,
                minutes=32.0,
                started=True,
                **base,
            )
            row.update(over)
            self.db.add(RecentGames(**row))
        self.db.commit()

    def line(
        self,
        name,
        line=20.5,
        over=-120,
        under=100,
        book="fanduel",
        market="player_points",
        seen=SEEN,
        tip=TIP,
        event="e1",
    ):
        """One quote, written the way production writes it: Odds API payload -> record_rows."""
        outcomes = [
            {"name": "Over", "description": name, "price": over, "point": line},
            {"name": "Under", "description": name, "price": under, "point": line},
        ]
        payload = {
            "id": event,
            "commence_time": tip.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "home_team": "T10",
            "away_team": "T20",
            "bookmakers": [
                {"key": book, "markets": [{"key": market, "outcomes": outcomes}]}
            ],
        }
        snaps.record_rows(
            self.db, snaps.parse_payload("basketball_nba", payload), now=seen
        )

    def injury(self, pid, status, kind=None):
        self.db.add(
            PlayerInjuryStatus(
                player_id=pid,
                player_name=str(pid),
                status=status,
                injury_type=kind,
                date_updated=datetime(2026, 11, 30),
            )
        )
        self.db.commit()

    # -- run
    def run(self, now=NOW, **kw):
        return sf.run(now, db=self.db, **kw)

    def picks(self, run_at=None):
        q = self.db.query(StreakPick).order_by(StreakPick.run_at, StreakPick.id)
        if run_at is not None:
            q = q.filter(StreakPick.run_at == run_at)
        return q.all()

    def pick(self, pid=1, market="points", run_at=None):
        rows = [
            p for p in self.picks(run_at) if (p.player_id, p.market) == (pid, market)
        ]
        return rows[-1]


@pytest.fixture
def w(monkeypatch):
    return World(monkeypatch)


def _basic(w, **line_kw):
    w.player(1, "Ann Alpha")
    w.line("Ann Alpha", **line_kw)


# ----------------------------------------------------------------------------- flag / errors


def test_flag_off_is_disabled_and_writes_nothing(w, monkeypatch):
    _basic(w)
    monkeypatch.delenv("NBA_STREAK_FINDER_ENABLED")
    assert w.run() == {"status": "disabled"}
    assert w.picks() == []


def test_error_returns_error_dict_and_never_raises(w, monkeypatch):
    _basic(w)

    def boom(*a, **k):
        raise RuntimeError("kaput")

    monkeypatch.setattr(sf, "_build", boom)
    r = w.run()
    assert r["status"] == "error" and "kaput" in r["error"]
    assert w.picks() == []


def test_grade_failure_does_not_stop_the_board(w, monkeypatch):
    _basic(w)
    monkeypatch.setattr(sf, "_grade", lambda *a: 1 / 0)
    r = w.run()
    assert r["status"] == "ok" and "grade_error" in r and r["scored"] == 1


def test_no_active_players_builds_nothing(w):
    w.line("Ann Alpha")
    w.keys["ann alpha"] = 1
    r = w.run()
    assert r["status"] == "ok" and r["note"] == "no_active_players" and w.picks() == []


# ----------------------------------------------------------------------------- the basics


def test_basic_pick_and_result_counts(w):
    _basic(w)
    r = w.run(grade=False)
    assert (r["candidates"], r["scored"], r["qualified"], r["near_miss"]) == (
        1,
        1,
        1,
        0,
    )
    assert r["lines_as_of"] == "2026-11-30T15:00:00Z" and r["runtime_s"] >= 0
    p = w.pick()
    assert (p.tier, p.side, p.line, p.price, p.book) == (
        "qualified",
        "over",
        20.5,
        -120,
        "fanduel",
    )
    assert (p.current_line, p.config_version, p.player_name) == (
        20.5,
        "streak-v1",
        "Ann Alpha",
    )
    assert (p.team_id, p.opponent_team_id, p.is_home, p.event_id) == (
        10,
        20,
        True,
        "e1",
    )
    assert p.commence_time == TIP and p.run_at.replace(tzinfo=None) == datetime(
        2026, 11, 30, 17, 0
    )
    assert [f["key"] for f in p.filters] == [
        "l10",
        "position",
        "season",
        "venue",
        "rest",
        "position_all",
    ]
    assert p.filters[0]["game_ids"] and p.withdrawn_reason is None and p.result is None
    assert p.edge == pytest.approx(1.0 - 0.5455, abs=1e-3) and p.total_games > 0


def test_all_tiers_are_saved(w):
    _basic(w)
    w.player(
        2, "Bob Beta", stats={"points": 10.0}
    )  # under hits, over never: both sides scored
    w.line("Bob Beta", line=20.5)
    w.player(
        3, "Cy Gamma", stats={"points": 10.0}, n=3, first=date(2026, 11, 6)
    )  # too little history
    w.line("Cy Gamma", line=20.5)
    r = w.run(grade=False)
    tiers = {p.player_id: p.tier for p in w.picks()}
    assert r["scored"] == 3 and tiers[1] == "qualified" and tiers[2] == "qualified"
    assert tiers[3] == "none"
    assert w.pick(2).side == "under"


# ----------------------------------------------------------------------------- line of record


def test_fanduel_several_lines_takes_the_one_closest_to_even(w):
    _basic(w, line=20.5, over=-150, under=120)
    w.line("Ann Alpha", line=21.5, over=-110, under=-110)
    w.run(grade=False)
    p = w.pick()
    assert (p.line, p.price, p.book) == (21.5, -110, "fanduel")


def test_fanduel_even_tie_takes_the_lower_line(w):
    _basic(w, line=21.5, over=-110, under=-110)
    w.line("Ann Alpha", line=20.5, over=-110, under=-110)
    w.run(grade=False)
    assert w.pick().line == 20.5


def test_no_fanduel_uses_modal_line_and_highest_priced_offerable_book(w):
    w.player(1, "Ann Alpha")
    w.line("Ann Alpha", line=20.5, over=-120, book="draftkings")
    w.line("Ann Alpha", line=20.5, over=-110, book="betmgm")
    w.line("Ann Alpha", line=22.5, over=-105, book="caesars")
    w.line("Ann Alpha", line=20.5, over=+100, book="pinnacle")  # reference only
    w.line("Ann Alpha", line=20.5, over=+110, book="novig")  # consensus only
    w.run(grade=False)
    p = w.pick()
    assert (p.line, p.book, p.price) == (20.5, "betmgm", -110)
    assert (p.best_book, p.best_price) == ("betmgm", -110)


def test_modal_line_tie_goes_to_the_line_closest_to_the_median():
    def r(book, line):
        return SimpleNamespace(book=book, line=line, over_price=-110, under_price=-110)

    # lines 20.5, 20.5, 22.5, 25.5: no mode tie -> 20.5
    assert (
        sf.line_of_record([r("a", 20.5), r("b", 20.5), r("c", 22.5)], "fanduel")[0]
        == 20.5
    )
    # 20.5 vs 22.5 one book each, median 21.5 equidistant -> lower
    assert sf.line_of_record([r("a", 22.5), r("b", 20.5)], "fanduel")[0] == 20.5
    # three lines one book each, median 22.5 -> 22.5
    got = sf.line_of_record([r("a", 20.5), r("b", 22.5), r("c", 30.5)], "fanduel")[0]
    assert got == 22.5
    assert sf.line_of_record([r("pinnacle", 20.5)], "fanduel") == (None, None)


def test_best_price_is_at_the_same_line_and_never_reference_or_consensus(w):
    _basic(w, line=20.5, over=-130, under=110)
    w.line(
        "Ann Alpha", line=21.5, over=+100, under=-120, book="draftkings"
    )  # other line
    w.line("Ann Alpha", line=20.5, over=-125, under=105, book="betmgm")
    w.line("Ann Alpha", line=20.5, over=+105, under=-130, book="pinnacle")
    w.line("Ann Alpha", line=20.5, over=+110, under=-140, book="novig")
    w.run(grade=False)
    p = w.pick()
    assert (p.price, p.book, p.line) == (-130, "fanduel", 20.5)
    assert (p.best_price, p.best_book) == (-125, "betmgm")


def test_unpriced_kept_side_gives_none_price(w):
    _basic(w, over=None, under=100)
    w.run(grade=False)
    p = w.pick()
    assert (
        p.side == "over" and p.price is None and p.edge is None and p.book == "fanduel"
    )


def test_latest_observation_per_book_and_started_games_excluded(w):
    _basic(w, line=19.5, seen=SEEN - timedelta(hours=2))
    w.line("Ann Alpha", line=20.5, seen=SEEN)  # newer FanDuel observation wins
    w.line(
        "Ann Alpha", line=25.5, seen=NOW.replace(tzinfo=None) + timedelta(hours=1)
    )  # future
    w.run(grade=False)
    assert w.pick().line == 20.5
    w.line("Dan Delta", tip=datetime(2026, 11, 30, 16, 0))  # already tipped
    w.keys["dan delta"] = 4
    assert w.run(NOW + timedelta(minutes=1), grade=False)["candidates"] == 1


# ----------------------------------------------------------------------------- drops


def test_inactive_out_and_unmatched_are_dropped_and_counted(w):
    _basic(w)
    w.player(2, "Out Player")
    w.injury(2, "out")
    w.player(3, "Ir Player")
    w.injury(3, "ir")
    w.player(4, "Healthy Hal")
    w.injury(4, "healthy")
    w.line("Out Player")
    w.line("Ir Player")
    w.line("Healthy Hal")
    w.keys["not active"] = 99  # mapped, but not on today's active list
    w.line("Not Active")
    w.line("Mystery Man")  # not in the name map at all
    r = w.run(grade=False)
    assert r["candidates"] == 6
    assert (r["unmatched_names"], r["dropped_inactive"], r["scored"]) == (1, 3, 2)
    assert {p.player_id for p in w.picks()} == {1, 4}


def test_warnings_never_remove_a_pick(w):
    _basic(w)
    w.injury(1, "questionable", "Knee - minutes restriction")
    w.player(2, "Bob Beta")
    w.line("Bob Beta")
    w.injury(2, "doubtful", "ankle")
    w.player(3, "Cy Gamma", n=8)
    w.line("Cy Gamma")
    w.run(grade=False)
    p = w.pick(1)
    assert p.tier == "qualified" and p.warnings == [
        "questionable",
        "minutes_restriction",
    ]
    q = w.pick(2)
    assert q.tier == "qualified" and q.warnings == ["doubtful"]
    assert w.pick(3).warnings == ["early_season"]


# ----------------------------------------------------------------------------- idempotence


def test_same_minute_rerun_leaves_one_set(w):
    _basic(w)
    w.player(2, "Bob Beta")
    w.line("Bob Beta")
    w.run(grade=False)
    first = sorted((p.player_id, p.run_at) for p in w.picks())
    assert w.run(NOW + timedelta(seconds=40), grade=False) == {"status": "skipped"}
    assert sorted((p.player_id, p.run_at) for p in w.picks()) == first
    w.run(NOW + timedelta(minutes=5), grade=False)
    assert len(w.picks()) == 4  # a new minute is a new run


# ----------------------------------------------------------------------------- withdrawals

LATER = NOW + timedelta(minutes=30)


def _withdrawn(w, now=LATER):
    w.run(now, grade=False)
    return _carried(w, now)


def _carried(w, now):
    """The withdrawn row of player 1 at that run (the run's own scored row sits beside it)."""
    at = now.replace(second=0, microsecond=0)
    (row,) = [
        p
        for p in w.picks(at)
        if p.player_id == 1 and p.market == "points" and p.withdrawn_reason
    ]
    return row


def test_withdrawn_ruled_out_when_injured_or_missing(w):
    _basic(w)
    w.player(2, "Bob Beta")  # keeps the active list non-empty
    w.run(grade=False)
    w.injury(1, "out")
    p = _withdrawn(w)
    assert (p.withdrawn_reason, p.tier, p.line, p.price, p.current_line) == (
        "ruled_out",
        "qualified",
        20.5,
        -120,
        20.5,
    )
    # missing from the active list altogether
    w.db.query(PlayerInjuryStatus).delete()
    w.db.query(TodayActivePlayers).filter_by(player_id=1).delete()
    w.db.commit()
    assert _withdrawn(w, LATER + timedelta(minutes=5)).withdrawn_reason == "ruled_out"


def test_withdrawn_no_line_beats_everything_but_ruled_out(w):
    _basic(w)
    w.run(grade=False)
    w.db.query(OddsLineSnapshot).delete()
    w.db.commit()
    p = _withdrawn(w)
    assert (p.withdrawn_reason, p.current_line, p.tier, p.line) == (
        "no_line",
        None,
        "qualified",
        20.5,
    )


def test_withdrawn_line_moved_when_it_no_longer_qualifies_at_the_new_line(w):
    _basic(w)
    w.run(grade=False)
    w.db.query(OddsLineSnapshot).delete()
    w.db.commit()
    w.line(
        "Ann Alpha", line=30.0, over=-110, under=-110, seen=SEEN + timedelta(minutes=10)
    )
    p = _withdrawn(w)
    assert (p.withdrawn_reason, p.line, p.current_line, p.tier, p.price) == (
        "line_moved",
        20.5,
        30.0,
        "qualified",
        -120,
    )
    assert p.current_price == -110


def _shown(w, at):
    """The one shown row (qualified/near_miss, live or withdrawn) of player 1 at that run."""
    (row,) = [
        p
        for p in w.picks(at.replace(second=0))
        if p.player_id == 1 and p.market == "points" and p.tier != "none"
    ]
    return row


def test_line_moved_but_still_qualifies_stays_live_at_the_published_line(w):  # A1
    _basic(w)
    w.run(grade=False)
    w.line(
        "Ann Alpha", line=21.5, over=-130, under=110, seen=SEEN + timedelta(minutes=10)
    )
    r = w.run(LATER, grade=False)
    at = LATER.replace(second=0)
    p = _shown(w, LATER)
    assert (p.withdrawn_reason, p.line, p.price, p.tier) == (
        None,
        20.5,
        -120,
        "qualified",
    )
    assert (p.current_line, p.current_price) == (21.5, -130)
    assert r["withdrawn"] == 0 and r["qualified"] == 1
    # the run's own re-score at 21.5 is kept for backtesting as tier none, never shown
    assert sorted((x.line, x.tier) for x in w.picks(at)) == [
        (20.5, "qualified"),
        (21.5, "none"),
    ]


def test_unchanged_line_stays_as_published_and_only_the_quote_updates(w):
    _basic(w)
    w.run(grade=False)
    w.line(
        "Ann Alpha", line=20.5, over=-140, under=120, seen=SEEN + timedelta(minutes=10)
    )
    w.run(LATER, grade=False)
    rows = w.picks(LATER.replace(second=0))
    (p,) = rows
    assert (p.line, p.price, p.current_line, p.current_price, p.tier) == (
        20.5,
        -120,
        20.5,
        -140,
        "qualified",
    )


def test_a_withdrawn_prop_that_qualifies_again_is_live_at_the_published_line(w):
    _basic(w)
    w.run(grade=False)
    w.db.query(OddsLineSnapshot).delete()
    w.db.commit()
    w.line(
        "Ann Alpha", line=30.0, over=-110, under=-110, seen=SEEN + timedelta(minutes=10)
    )
    w.run(LATER, grade=False)
    assert _shown(w, LATER).withdrawn_reason == "line_moved"
    w.line(
        "Ann Alpha", line=22.5, over=-125, under=105, seen=SEEN + timedelta(minutes=20)
    )
    w.run(LATER + timedelta(minutes=10), grade=False)
    p = _shown(w, LATER + timedelta(minutes=10))
    assert (p.withdrawn_reason, p.line, p.current_line, p.current_price) == (
        None,
        20.5,
        22.5,
        -125,
    )


def test_unpriced_pick_is_scored_but_never_published(w):  # A5
    _basic(w, over=0)  # nothing to bet on the Over at the book of record
    r = w.run(grade=False)
    p = w.pick(1)
    assert (p.tier, p.price, p.near_miss_reason) == ("none", None, None)
    assert r["scored"] == 1 and r["qualified"] == 0 and r["near_miss"] == 0


def test_withdrawn_no_longer_qualifies_at_an_unchanged_line(w):
    _basic(w)
    w.run(grade=False)
    w.games(1, 10, 20, 3, {"points": 5.0}, first=date(2026, 11, 20))  # three bad games
    p = _withdrawn(w)
    assert (p.withdrawn_reason, p.line, p.current_line, p.tier) == (
        "no_longer_qualifies",
        20.5,
        20.5,
        "qualified",
    )
    assert (
        w.run(LATER + timedelta(minutes=5), grade=False)["withdrawn"] == 1
    )  # carried again
    assert _carried(w, LATER + timedelta(minutes=5)).withdrawn_reason == (
        "no_longer_qualifies"
    )


def test_withdrawal_is_not_carried_once_the_game_started(w):
    _basic(w)
    w.run(grade=False)
    w.db.query(OddsLineSnapshot).delete()
    w.db.commit()
    after_tip = datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc)
    r = w.run(after_tip, grade=False)
    assert r["withdrawn"] == 0
    assert [
        p
        for p in w.picks()
        if p.run_at.replace(tzinfo=None) == datetime(2026, 12, 1, 1, 0)
    ] == []


def test_a_prop_never_shown_is_never_withdrawn(w):
    w.player(1, "Ann Alpha", n=3)  # tier none
    w.line("Ann Alpha")
    w.run(grade=False)
    w.db.query(OddsLineSnapshot).delete()
    w.db.commit()
    assert w.run(LATER, grade=False)["withdrawn"] == 0


# ----------------------------------------------------------------------------- matchup


def _g(**kw):
    base = dict(
        game_id=1, api_game_id=None, game_date=date(2026, 11, 1), season=2026,
        opponent_team_id=20, team_id=10, is_home=True, days_rest=2, minutes=30.0,
        stats={}, started=True, position=None,
    )  # fmt: skip
    base.update(kw)
    return sc.Game(**base)


def test_same_game_other_side_by_api_game_id():
    p = _g(api_game_id=77, opponent_team_id=20)
    assert sf.same_game_other_side(
        p, _g(api_game_id=77, opponent_team_id=10, team_id=20)
    )
    assert not sf.same_game_other_side(
        p, _g(api_game_id=77, opponent_team_id=20)
    )  # teammate
    assert not sf.same_game_other_side(
        p, _g(api_game_id=78, opponent_team_id=10)
    )  # other game


def test_same_game_other_side_by_date_when_api_game_id_missing():
    p = _g(api_game_id=None, team_id=10)
    m = _g(api_game_id=None, opponent_team_id=10, team_id=20)
    assert sf.same_game_other_side(p, m)
    assert sf.same_game_other_side(_g(api_game_id=5), m)  # missing on either side
    assert not sf.same_game_other_side(
        p, _g(opponent_team_id=99)
    )  # not against our team
    assert not sf.same_game_other_side(p, replace(m, game_date=date(2026, 11, 2)))
    assert not sf.same_game_other_side(_g(team_id=None), m)  # no team id


def _matchup_world(monkeypatch, position_rows=True):
    w = World(monkeypatch, position_filter=True)
    w.player(1, "Ann Alpha", pos="PG", season_rows=False)
    for pid, nm, pos in (
        (2, "Sg Two", "SG"),
        (3, "Sf Three", "SF"),
        (4, "Pf Four", "PF"),
        (5, "C Five", "C"),
    ):
        w.player(pid, nm, pos=pos, n=0, season_rows=False)
    for pid, nm, pos in (
        (21, "Jalen Brunson", "PG"), (22, "Opp Sg", "SG"), (23, "Opp Sf", "SF"), (24, "Opp Pf", "PF"), (25, "Opp C", "C"),
    ):  # fmt: skip
        w.player(pid, nm, team=20, opp=10, pos=pos, home=False, n=0, season_rows=False)
    w.games(1, 10, 20, 14)  # this season: every game vs team 20
    w.line("Ann Alpha")
    return w


def _pos_filter(w):
    return next(f for f in w.pick(1).filters if f["key"] == "position")


def _game_ids(w, pid, dates):
    return {
        r.id
        for r in w.db.query(RecentGames).filter(
            RecentGames.player_id == pid, RecentGames.game_date.in_(dates)
        )
    }


def test_matchup_game_ids_use_the_same_game_other_side_rule(monkeypatch):
    w = _matchup_world(monkeypatch)
    d = lambda i: date(2026, 10, 21) + timedelta(days=2 * i)
    # Brunson played against Ann on games 0,1,2 (date match, api ids missing) ...
    for i in (0, 1, 2):
        w.games(21, 20, 10, 1, first=d(i))
    # ... game 3 on the same date but for team 10 (a teammate then), game 4 vs a third team
    w.games(21, 10, 20, 1, first=d(3))
    w.games(21, 20, 99, 1, first=d(4))
    # api_game_id branch: same game id and opposite sides -> counts; same id, same side -> not
    w.db.query(RecentGames).filter(
        RecentGames.player_id == 1, RecentGames.game_date == d(5)
    ).update({"api_game_id": 500})
    w.db.query(RecentGames).filter(
        RecentGames.player_id == 1, RecentGames.game_date == d(6)
    ).update({"api_game_id": 600})
    w.games(21, 20, 10, 1, first=d(5), api_game_id=500)
    w.games(21, 10, 20, 1, first=d(6), api_game_id=600)
    w.db.commit()
    r = w.run(grade=False)
    f = _pos_filter(w)
    assert f["game_ids"] == sorted(_game_ids(w, 1, [d(0), d(1), d(2), d(5)]))
    assert (f["games"], f["note"], f["status"]) == (4, "vs J. Brunson", "pass")
    p = w.pick(1)
    assert (p.matchup_player_id, p.matchup_source) == (21, "projected")
    assert r["scored"] == 1


def test_matchup_unknown_slot_or_no_opponent_falls_back_to_team(monkeypatch):
    w = _matchup_world(monkeypatch)
    w.db.query(TodayActivePlayers).filter_by(player_id=21).delete()  # no opposing PG
    w.db.commit()
    w.run(grade=False)
    # the opposing five is now SG/SF/PF/C + nobody: assign puts no PG -> no matchup
    f = _pos_filter(w)
    assert f["note"] == "vs team" and f["status"] == "fallback"
    assert w.pick(1).matchup_player_id is None


def test_changed_slot_keeps_only_games_in_the_new_slot(monkeypatch):
    w = _matchup_world(monkeypatch)
    d = lambda i: date(2026, 10, 21) + timedelta(days=2 * i)
    w.db.query(RecentGames).filter_by(player_id=1).update({"position": "PG"})
    for i in (0, 1, 2):
        w.games(21, 20, 10, 1, first=d(i))
    # last season: two games as an SG vs Brunson (dropped), one as a PG (kept)
    old = date(2025, 11, 1)
    w.games(1, 10, 20, 3, first=old, position="SG", home_game=True)
    w.db.query(RecentGames).filter(
        RecentGames.player_id == 1, RecentGames.game_date == old + timedelta(days=4)
    ).update({"position": "PG"})
    w.games(21, 20, 10, 3, first=old)
    w.run(grade=False)
    f = _pos_filter(w)
    kept = _game_ids(w, 1, [d(0), d(1), d(2), old + timedelta(days=4)])
    assert set(f["game_ids"]) == kept and f["note"] == "vs J. Brunson"


def _two_seasons(w, this_pos, old_pos):
    """Ann vs Brunson: 3 matchup games this season, 3 last season; slots as given (None = NULL)."""
    d = lambda i: date(2026, 10, 21) + timedelta(days=2 * i)
    for i in (0, 1, 2):
        w.games(21, 20, 10, 1, first=d(i))
    old = date(2025, 11, 1)
    w.games(1, 10, 20, 3, first=old, position=old_pos)
    w.games(21, 20, 10, 3, first=old)
    w.db.query(RecentGames).filter(
        RecentGames.player_id == 1, RecentGames.game_date >= date(2026, 1, 1)
    ).update({"position": this_pos})
    w.run(grade=False)
    return _game_ids(
        w, 1, [d(0), d(1), d(2)] + [old + timedelta(days=2 * i) for i in range(3)]
    )


@pytest.mark.parametrize(
    "this_pos,old_pos",
    [
        (None, None),  # no slot data: assume unchanged
        ("PG", "PG"),  # both seasons, same slot
        ("PG", None),  # data in this season only
        (None, "SG"),  # data in the earlier season only
    ],
)
def test_no_positive_change_evidence_uses_all_seasons_and_a_plain_note(
    monkeypatch, this_pos, old_pos
):
    w = _matchup_world(monkeypatch)
    everything = _two_seasons(w, this_pos, old_pos)
    f = _pos_filter(w)
    assert set(f["game_ids"]) == everything and len(everything) == 6
    assert f["note"] == "vs J. Brunson"


def test_position_all_counts_games_with_a_known_opposing_five(monkeypatch):
    w = _matchup_world(monkeypatch)
    for i in (0, 1):  # five opposing starters on two of Ann's dates
        for pid in (21, 22, 23, 24, 25):
            w.games(pid, 20, 10, 1, first=date(2026, 10, 21) + timedelta(days=2 * i))
    w.run(grade=False)
    allf = next(f for f in w.pick(1).filters if f["key"] == "position_all")
    assert allf["status"] == "info" and allf["label"] == "vs PG" and allf["games"] == 2


def test_rest_and_venue_context(monkeypatch):
    w = World(monkeypatch)
    w.player(
        1, "Ann Alpha", home=False, n=12, first=date(2026, 11, 7)
    )  # last game 11-29
    w.line("Ann Alpha")
    w.run(grade=False)
    f = {x["key"]: x for x in w.pick().filters}
    assert w.pick().is_home is False
    assert f["venue"]["label"] == "Away" and f["rest"]["label"] == "B2B"
    # home flag falls back to the snapshot teams when the active row has none
    w.db.query(TodayActivePlayers).update({"is_home_game": None, "team_name": "t10"})
    w.db.commit()
    w.run(LATER, grade=False)
    assert w.pick(run_at=LATER.replace(second=0)).is_home is True


# ----------------------------------------------------------------------------- runtime


def test_250_player_slate_runs_well_under_the_bound(monkeypatch):
    w = World(monkeypatch, position_filter=True)
    rows, quotes = [], []
    for i in range(250):
        pid, team = 1000 + i, 1 + i // 8
        opp = team + 1 if team % 2 else team - 1
        pos = ("PG", "SG", "SF", "PF", "C")[i % 5]
        w.db.add(
            TodayActivePlayers(
                player_id=pid, player_name=f"Player {i:03d}", position=pos, team_id=team,
                team_name=f"T{team}", opponent_team_id=opp, opponent_team_name=f"T{opp}",
                game_date=TODAY, is_home_game=team % 2 == 1,
            )
        )  # fmt: skip
        w.db.add(
            PlayerExpectedMinutes(
                player_id=pid,
                player_name=f"P{i}",
                expected_minutes_today=40 - (i % 8),
                is_starter=(i % 8) < 5,
            )
        )
        w.keys[snaps.player_key(f"Player {i:03d}")] = pid
        for season_first, n in (
            (date(2024, 10, 23), 80),
            (date(2025, 10, 22), 80),
            (date(2026, 10, 21), 20),
        ):
            for k in range(n):
                v = 15.0 + (i + k) % 20
                rows.append(
                    dict(
                        player_id=pid, game_date=season_first + timedelta(days=2 * k),
                        opponent_team_id=opp, team_id=team, home_game=k % 2 == 0,
                        days_rest=2, minutes=30.0, started=(i % 8) < 5, position=pos,
                        **{c: v for c in sf.STAT_COLS},
                    )
                )  # fmt: skip
        for m in PROP_MARKETS.values():
            quotes.append(
                {
                    "sport": "basketball_nba", "event_id": f"e{team}", "commence_time": TIP,
                    "game_date": TODAY, "home_team": "T1", "away_team": "T2", "market": m,
                    "book": "fanduel", "book_updated_at": None, "player_name": f"Player {i:03d}",
                    "player_key": snaps.player_key(f"Player {i:03d}"), "line": 20.5,
                    "over_price": -110, "under_price": -110,
                }
            )  # fmt: skip
    snaps.record_rows(w.db, quotes, now=SEEN)
    w.db.bulk_insert_mappings(RecentGames, rows)
    w.db.commit()
    t0 = time.monotonic()
    r = w.run(grade=False)
    elapsed = time.monotonic() - t0
    print(f"250-player slate: {elapsed:.1f}s, {r}")
    assert r["status"] == "ok" and r["candidates"] == 250 * 7 and r["scored"] == 250 * 7
    assert elapsed < 30


def _pg(gid, pid, d, team, minutes, started=True, **stats):
    return sc.Game(
        game_id=gid, api_game_id=None, game_date=d, season=2026, opponent_team_id=99,
        team_id=team, is_home=True, days_rest=None, minutes=minutes, stats=stats,
        started=started, position=None,
    )  # fmt: skip


def _five_inputs():
    day = lambda i: date(2026, 11, 1) + timedelta(days=i)
    gs = {
        1: [_pg(1, 1, day(0), 10, 30.0), _pg(2, 1, day(2), 10, 34.0)],
        2: [
            _pg(3, 2, day(0), 10, 34.0, started=False),
            _pg(4, 2, day(2), 10, 30.0),
        ],  # ties pid 1
        3: [_pg(5, 3, day(0), 10, 20.0), _pg(6, 3, day(2), 10, 40.0)],
        4: [_pg(7, 4, day(0), 10, 25.0), _pg(8, 4, day(2), 10, 25.0)],
        5: [_pg(9, 5, day(0), 10, 10.0)],
        6: [_pg(10, 6, day(0), 10, 11.0)],
        7: [_pg(11, 7, day(0), 10, 12.0)],
        # traded: newest row is for team 20, so he is not team 10's, but is team 20's
        8: [_pg(12, 8, day(0), 10, 48.0), _pg(13, 8, day(2), 20, 20.0)],
    }
    return gs, day


def test_projected_five_ranks_by_trailing_minutes_then_started_rate_then_id():
    gs, day = _five_inputs()
    five = sf.projected_five_from_history(gs, 10, day(4), {1: "PG", 3: "C"})
    # avg minutes: p3 30, p1 32, p2 32, p4 25, p7 12, p6 11 ; p1/p2 tie -> started rate -> p1
    assert [p["player_id"] for p in five] == [1, 2, 3, 4, 7]
    assert five[0]["position"] == "PG" and five[0]["minutes"] == 64.0
    assert sf.projected_five_from_history(gs, 20, day(4), {})[0]["player_id"] == 8
    assert 8 not in [p["player_id"] for p in five]  # traded: newest team only


def test_projected_five_ignores_rows_on_and_after_the_date():
    gs, day = _five_inputs()
    base = sf.projected_five_from_history(gs, 10, day(2), {})
    gs[5].append(_pg(90, 5, day(2), 10, 48.0))  # on the date
    gs[6] += [_pg(91, 6, day(3), 10, 48.0), _pg(92, 6, day(9), 20, 48.0)]  # after
    gs[3][-1] = _pg(6, 3, day(2), 10, 1.0)  # mutate a row on the date
    assert sf.projected_five_from_history(gs, 10, day(2), {}) == base
    assert [p["player_id"] for p in base] == [8, 2, 1, 4, 3]


def test_run_fallback_ranks_missing_expected_minutes_by_trailing_minutes(monkeypatch):
    w = _matchup_world(monkeypatch)
    d = lambda i: date(2026, 10, 21) + timedelta(days=2 * i)
    w.player(
        10, "Bench Pg", team=20, opp=10, pos="PG", home=False, n=0, season_rows=False
    )
    w.games(
        10, 20, 10, 3, first=d(0), minutes=4.0
    )  # lower id than Brunson, barely plays
    for i in (0, 1, 2):
        w.games(21, 20, 10, 1, first=d(i))
    w.db.query(PlayerExpectedMinutes).filter(
        PlayerExpectedMinutes.player_id.in_((10, 21))
    ).delete()  # both missing from the table -> trailing minutes decide
    w.db.commit()
    w.run(grade=False)
    assert w.pick(1).matchup_player_id == 21


def test_projected_five_skips_a_player_who_missed_the_teams_last_three_games():
    gs, day = _five_inputs()
    # team 10 plays days 4, 6, 8 without player 1 (hurt): he drops out of the projected five
    for i, pid in enumerate((2, 3, 4)):
        for k, d in enumerate((4, 6, 8)):
            gs[pid].append(_pg(200 + 10 * i + k, pid, day(d), 10, 30.0))
    five = [p["player_id"] for p in sf.projected_five_from_history(gs, 10, day(9), {})]
    assert 1 not in five
    # two games missed is still within the window
    five = [p["player_id"] for p in sf.projected_five_from_history(gs, 10, day(7), {})]
    assert 1 in five


# ----------------------------------------------------------------------------- stale history


def _stale_inputs(missed):
    mine = [
        _g(game_id=i, game_date=date(2026, 11, 1 + i)) for i in range(3)
    ]  # last: Nov 3
    team = [date(2026, 11, d) for d in (1, 2, 3)] + [
        date(2026, 11, 4 + k) for k in range(missed)
    ]
    return mine, team


@pytest.mark.parametrize("missed,want", [(4, False), (5, True), (6, True)])
def test_stale_history_boundary(missed, want):
    mine, team = _stale_inputs(missed)
    assert sf.stale_history(mine, team, date(2026, 12, 1), 5) is want


def test_stale_history_ignores_dates_and_rows_on_or_after_before():
    mine, team = _stale_inputs(5)
    before = date(2026, 11, 8)  # team dates Nov 4..8: only Nov 4..7 (4) count
    assert sf.stale_history(mine, team, before, 5) is False
    late = mine + [_g(game_id=9, game_date=date(2026, 11, 20))]  # row after: ignored
    assert sf.stale_history(late, team, date(2026, 11, 9), 5) is True
    assert sf.stale_history([], team, before, 5) is False


def test_run_skips_and_counts_stale_history(w, caplog):
    _basic(w)  # Ann: rows to Nov 12, current
    w.player(2, "Stale Sam", n=4)  # rows stop Oct 27; teammate Ann played 8 more games
    w.line("Stale Sam")
    with caplog.at_level("WARNING"):
        r = w.run(grade=False)
    assert r["stale_history"] == 1 and r["scored"] == 1
    assert {p.player_id for p in w.picks()} == {1}
    assert "Stale Sam" in caplog.text


# ----------------------------------------------------------------------------- round 3


def _gm(i, d, pos, opp=20, team=10):
    from app.services.etl.nba._season import season_start_year

    return sc.Game(
        game_id=i, api_game_id=None, game_date=d, season=season_start_year(d),
        opponent_team_id=opp, team_id=team, is_home=True, days_rest=2, minutes=30.0,
        stats={"points": 20}, started=True, position=pos,
    )  # fmt: skip


def _slot_case(last_pos, this_pos, own_slot):
    from app.services.etl.nba import _positions

    last = [
        _gm(i, date(2025, 1, 1) + timedelta(days=i * 3), last_pos) for i in range(5)
    ]
    this = [
        _gm(100 + i, date(2025, 11, 1) + timedelta(days=i * 3), this_pos)
        for i in range(5)
    ]
    games = last + this
    opp = {
        g.game_date: [_gm(1000 + g.game_id, g.game_date, "G", opp=10, team=20)]
        for g in games
    }
    return sf.matchup_game_ids(
        games, opp, season=2025, history_seasons=3, own_slot=own_slot,
        position_slots=_positions.position_slots,
    )  # fmt: skip


def test_new_slot_sg_keeps_this_season_games_listed_as_coarse_G():  # S2 (reviewer)
    ids = _slot_case("F", "G", "SG")
    assert {100, 101, 102, 103, 104} <= ids and not ids & {0, 1, 2, 3, 4}


def test_coarse_and_exact_slots_of_one_role_are_not_a_change():  # S2
    # last season exact SG, this season coarse G (PG/SG): same role, so everything is kept
    assert _slot_case("SG", "G", "SG") == frozenset(range(5)) | frozenset(
        range(100, 105)
    )


def test_position_all_counts_opposing_starters_who_do_not_play_today(monkeypatch):  # S3
    w = _matchup_world(monkeypatch)
    for i in (0, 1, 2):  # opposing fives made of players absent from today's slate
        for pid in (31, 32, 33, 34, 35):
            w.games(pid, 20, 10, 1, first=date(2026, 10, 21) + timedelta(days=2 * i))
    w.db.query(RecentGames).filter(RecentGames.player_id >= 31).update(
        {"position": "PG"}
    )
    w.db.query(RecentGames).filter(RecentGames.player_id == 32).update(
        {"position": "SG"}
    )
    w.db.query(RecentGames).filter(RecentGames.player_id == 33).update(
        {"position": "SF"}
    )
    w.db.query(RecentGames).filter(RecentGames.player_id == 34).update(
        {"position": "PF"}
    )
    w.db.query(RecentGames).filter(RecentGames.player_id == 35).update(
        {"position": "C"}
    )
    w.db.commit()
    w.run(grade=False)
    allf = next(f for f in w.pick(1).filters if f["key"] == "position_all")
    assert allf["games"] == 3 and allf["label"] == "vs PG"


def _shown_and_none(w):
    p = {x.player_id: x for x in w.picks()}
    return p


def test_none_rows_store_no_game_ids_and_only_the_latest_run_keeps_them(w):  # S4
    w.player(1, "Ann Alpha")  # qualified
    w.line("Ann Alpha")
    w.player(2, "Bob Beta", n=3, first=date(2026, 11, 5))  # none (too few games)
    w.line("Bob Beta")
    w.run(grade=False)
    w.run(NOW + timedelta(minutes=5), grade=False)
    w.run(NOW + timedelta(minutes=10), grade=False)
    rows = w.picks()
    none = [p for p in rows if p.tier == "none"]
    assert [p.run_at.replace(tzinfo=None).minute for p in none] == [
        10
    ]  # latest run only
    assert all("game_ids" not in f for p in none for f in p.filters) and none[0].filters
    shown = [p for p in rows if p.tier == "qualified"]
    assert len(shown) == 3  # every run of a shown prop stays
    assert all("game_ids" in f for p in shown for f in p.filters)
    assert all(any(f["game_ids"] for f in p.filters) for p in shown)


def test_a_withdrawn_row_keeps_its_game_ids_and_a_none_row_never_gets_them(w):
    _basic(w)
    w.run(grade=False)
    w.games(1, 10, 20, 3, {"points": 5.0}, first=date(2026, 11, 20))
    p = _withdrawn(w)
    assert any(f["game_ids"] for f in p.filters)
    own = [x for x in w.picks(p.run_at) if x.withdrawn_reason is None]
    assert [(x.tier, x.side) for x in own] == [("none", p.side)]  # M4: both rows stored
    assert all("game_ids" not in f for f in own[0].filters)


def test_admin_disable_stops_the_run_from_any_caller_but_still_grades(w):  # S7
    _basic(w)
    w.db.add(
        StreakPick(
            game_date=date(2026, 11, 29), run_at=NOW - timedelta(days=1), player_id=1,
            market="points", side="over", line=20.5, price=-110, tier="qualified",
            team_id=10, opponent_team_id=20,
        )
    )  # fmt: skip
    w.db.add(
        RecentGames(
            player_id=1,
            game_date=date(2026, 11, 29),
            opponent_team_id=20,
            points=30,
            minutes=30.0,
        )
    )
    w.db.add(
        PipelineSchedule(
            beat_key="nba-streak-finder",
            task_name="t",
            hour=10,
            minute=30,
            enabled=False,
        )
    )
    w.db.commit()
    r = w.run()
    assert r == {"status": "disabled", "graded": 1, "reason": "admin"}
    assert [p.run_at.date() for p in w.picks()] == [date(2026, 11, 29)]  # no board
    w.db.query(PipelineSchedule).update({"enabled": True})
    w.db.commit()
    assert w.run(NOW + timedelta(minutes=1))["status"] == "ok"


def test_stale_guard_counts_only_the_current_seasons_team_games(w):  # M2
    w.player(1, "Ann Alpha", n=3)  # three games this season
    w.games(1, 10, 20, 6, first=date(2026, 3, 10))  # six team games late last season
    w.player(2, "Late Lee", n=0, season_rows=False)
    w.games(2, 10, 20, 3, first=date(2026, 3, 1))  # his last row precedes those six
    w.line("Late Lee")
    assert w.run(grade=False)["stale_history"] == 0


def test_a_flipped_side_withdraws_the_published_side(w):  # M3
    _basic(w)  # Over 20.5 qualifies on all-30 history
    w.run(grade=False)
    w.db.query(OddsLineSnapshot).delete()
    w.db.commit()
    w.db.expunge_all()  # sqlite reuses the deleted ids
    w.line(
        "Ann Alpha", line=40.5, over=120, under=-140, seen=SEEN + timedelta(minutes=10)
    )
    w.run(LATER, grade=False)
    at = LATER.replace(second=0)
    got = {
        (p.side, p.withdrawn_reason): p.tier for p in w.picks(at) if p.player_id == 1
    }
    # the published side is withdrawn; the flipped re-score is backtest-only (tier none)
    assert got == {
        ("over", "no_longer_qualifies"): "qualified",
        ("under", None): "none",
    }


def test_stale_history_is_its_own_withdrawal_reason(w):  # M4
    _basic(w)
    w.player(2, "Bob Beta")  # a teammate who keeps playing
    w.run(grade=False)
    w.db.query(RecentGames).filter(
        RecentGames.player_id == 1, RecentGames.game_date > date(2026, 10, 27)
    ).delete()
    w.db.commit()
    assert _withdrawn(w).withdrawn_reason == "stale_history"


def test_no_line_when_a_quote_is_not_in_the_newest_capture(
    w,
):  # M6, through record_rows
    _basic(w)
    w.player(2, "Bob Beta")
    w.line("Bob Beta")
    w.run(grade=False)
    # next capture of the event shows Bob only; Ann's quote is not touched, so it is gone
    w.line("Bob Beta", seen=SEEN + timedelta(minutes=20))
    assert (
        w.db.query(OddsLineSnapshot).count() == 2
    )  # unchanged quotes are touched, not re-inserted
    p = _withdrawn(w)
    assert (p.withdrawn_reason, p.current_line) == ("no_line", None)
    assert w.pick(2).withdrawn_reason is None


def test_snapshots_are_stored_under_odds_api_keys_and_read_back(w):
    _basic(w)
    assert {r.market for r in w.db.query(OddsLineSnapshot)} == {"player_points"}
    assert w.run(grade=False)["scored"] == 1


def test_grade_board_and_record_all_use_the_published_line(w, monkeypatch):  # A1
    from app.api.v1 import nba_streaks as api

    monkeypatch.setattr(api, "eastern_today", lambda: TODAY)
    api._CACHE.clear()
    for pid, name in ((1, "Ann Alpha"), (2, "Bob Beta"), (3, "Cy Gamma")):
        w.player(pid, name)
        w.line(name)
    w.run(grade=False)
    w.db.query(OddsLineSnapshot).delete()
    w.db.commit()
    w.db.expunge_all()  # sqlite reuses the deleted ids
    seen = SEEN + timedelta(minutes=10)
    w.line(
        "Ann Alpha", line=22.5, over=-130, under=110, seen=seen
    )  # moves, still qualifies
    w.line("Bob Beta", line=30.0, over=-110, under=-110, seen=seen)  # moves, drops out
    w.line("Cy Gamma", line=20.5, over=-120, under=100, seen=seen)  # unmoved
    w.run(LATER, grade=False)
    for pid, pts in ((1, 21.0), (2, 25.0), (3, 21.0)):  # 21 beats 20.5, misses 22.5
        w.games(pid, 10, 20, 1, {"points": pts}, first=TODAY)
    sf.grade(w.db, today=TODAY + timedelta(days=1))
    board = {
        r.player_id: r
        for r in api._newest(w.db.query(StreakPick), TODAY, LATER.replace(second=0))
    }
    rec = {r.player_id: r for r in api._record_entries(w.db, TODAY, TODAY)}
    assert set(board) == set(rec) == {1, 2, 3}
    assert (board[1].line, board[1].result) == (20.5, "hit")  # 22.5 would have missed
    assert board[2].withdrawn_reason == "line_moved" and board[2].line == 20.5
    for pid in board:
        b, r = board[pid], rec[pid]
        assert (b.tier, b.line, b.price, b.result) == (
            r.tier,
            r.line,
            r.price,
            r.result,
        )
    live = {
        t: sum(r.tier == t and r.withdrawn_reason is None for r in board.values())
        for t in api.TIERS
    }
    assert live["qualified"] == 2


def test_sticky_copy_refreshes_warnings_but_nothing_published(w):  # r5
    _basic(w)
    w.run(grade=False)
    first = w.pick(1)
    assert first.warnings == []
    w.injury(1, "questionable", "Knee - minutes restriction")
    w.run(LATER, grade=False)
    p = w.pick(1, run_at=LATER.replace(second=0))
    assert p.warnings == ["questionable", "minutes_restriction"]
    assert (p.tier, p.side, p.line, p.price, p.book, p.rank_score) == (
        first.tier,
        first.side,
        first.line,
        first.price,
        first.book,
        first.rank_score,
    )
