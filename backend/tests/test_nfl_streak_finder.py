"""NFL Streak Finder run: flag, admin switch, candidates, names, availability, history, scoring,
withdrawals, kickoff stop, runtime. Snapshots go in through the real writer (odds_snapshots)
with the real Odds API market keys; history rows are seeded straight into pred_nfl_player_games.
"""

import time
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.models.database_models import PipelineSchedule
from app.models.predictions_models import (
    NFLPlayerGame,
    NFLSlate,
    NFLStreakPick,
    OddsLineSnapshot,
)
from app.services import odds_snapshots as snaps
from app.services.etl.nfl import slate_store, streak_finder as sf
from app.services.etl.nfl.streak_markets import NFL_SPORT
from app.services.etl.nfl.team_names import _CANONICAL_BY_ABBR

_REAL_LOAD_INJURIES = sf._load_injuries  # World patches the attribute
NOW = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)  # Wednesday, lines are up
KICK = datetime(2026, 12, 6, 18, 0)  # Sunday 1pm ET, naive UTC
GAME_DATE = date(2026, 12, 6)
SEASON, WEEK = 2026, 13
PHI, DAL = "Philadelphia Eagles", "Dallas Cowboys"
SCHEDULE = [
    {
        "week": 13, "game_type": "REG", "home_team": "PHI", "away_team": "DAL",
        "gameday": "2026-12-06", "gametime": "13:00", "home_rest": 7, "away_rest": 7,
    },
    {  # Monday night: the week stays open after the Sunday game kicks off
        "week": 13, "game_type": "REG", "home_team": "KC", "away_team": "LV",
        "gameday": "2026-12-07", "gametime": "20:15", "home_rest": 7, "away_rest": 7,
    },
]  # fmt: skip


class World:
    def __init__(self, monkeypatch):
        monkeypatch.setenv("NFL_STREAK_FINDER_ENABLED", "all")
        monkeypatch.setattr(sf, "_load_schedule", lambda season: SCHEDULE)
        self.injuries, self.reported = {}, True
        monkeypatch.setattr(
            sf, "_load_injuries", lambda s, w: (self.injuries, self.reported)
        )
        self.engine = create_engine("sqlite://")
        for t in (
            NFLPlayerGame, NFLSlate, NFLStreakPick, OddsLineSnapshot, PipelineSchedule,
        ):  # fmt: skip
            t.__table__.create(self.engine)
        self.db = sessionmaker(bind=self.engine)()

    # -- history: 13 games in 2025 (weeks 5-17) and weeks 5-12 of 2026, all against DAL so the
    # defense tier is the same for every game. Even weeks 320 yds, odd weeks 280.
    def history(self, pid, name, team="PHI", pos="QB", market="passing_yards", hit=True,
                weeks_2026=range(5, 13), td=False):  # fmt: skip
        rows = []
        for season, weeks in ((2025, range(5, 18)), (2026, weeks_2026)):
            for wk in weeks:
                base = dict(
                    player_id=pid, player_name=name, position=pos, season=season, week=wk,
                    season_type="REG", game_date=date(season, 9, 1) + timedelta(weeks=wk),
                    team=team, opponent="DAL", is_home=wk % 2 == 1, days_rest=7,
                    offense_pct=0.9, headshot_url=f"https://img/{pid}.png",
                )  # fmt: skip
                yds = (320 if wk % 2 == 0 else 280) if hit else 10
                if market == "passing_yards":
                    base.update(attempts=30, passing_yards=yds)
                elif market == "receiving_yards":
                    base.update(targets=8, receiving_yards=yds)
                if td:
                    base.update(carries=10, rushing_tds=1, receiving_tds=0, targets=3)
                rows.append(base)
        self.db.bulk_insert_mappings(NFLPlayerGame, rows)
        self.db.commit()

    def capture(
        self, quotes, at=None, commence=KICK, home=PHI, away=DAL, event_id="ev1"
    ):
        """quotes: [(book, market, player, point, over, under)] -> an Odds API event payload."""
        books = {}
        for book, market, player, point, over, under in quotes:
            mk = books.setdefault(book, {}).setdefault(market, [])
            yes = point is None
            mk.append({"name": "Yes" if yes else "Over", "description": player,
                       "price": over, "point": point})  # fmt: skip
            if under is not None:
                mk.append({"name": "No" if yes else "Under", "description": player,
                           "price": under, "point": point})  # fmt: skip
        ev = {
            "id": event_id, "commence_time": commence.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "home_team": home, "away_team": away,
            "bookmakers": [
                {"key": b, "markets": [{"key": k, "outcomes": o} for k, o in ms.items()]}
                for b, ms in books.items()
            ],
        }  # fmt: skip
        rows = snaps.parse_event(NFL_SPORT, ev)
        snaps.record_rows(
            self.db, rows, (at or NOW - timedelta(hours=2)).replace(tzinfo=None)
        )

    def picks(self, **kw):
        return self.db.query(NFLStreakPick).filter_by(**kw).all()

    def pick(self, pid, market="passing_yards", **kw):
        (p,) = self.picks(player_id=pid, market=market, **kw)
        return p


@pytest.fixture
def w(monkeypatch):
    return World(monkeypatch)


def qb_world(w, **kw):
    """Ann Alpha (PHI QB) with a clean history and FanDuel + DraftKings passing lines."""
    w.history("00-1", "Ann Alpha", **kw)
    w.capture(
        [
            ("fanduel", "player_pass_yds", "Ann Alpha", 250.5, -115, -105),
            ("draftkings", "player_pass_yds", "Ann Alpha", 249.5, -110, -110),
            ("betmgm", "player_pass_yds", "Ann Alpha", 249.5, -105, -115),
        ]
    )


def run(w, now=NOW, **kw):
    return sf.run(now, db=w.db, **kw)


# ---------------------------------------------------------------------------------- gates


def test_flag_off_does_nothing(w, monkeypatch):
    monkeypatch.delenv("NFL_STREAK_FINDER_ENABLED")
    qb_world(w)
    assert run(w) == {"status": "disabled"}
    assert w.picks() == []


def test_admin_switch_grades_but_builds_no_board(w):
    qb_world(w)
    w.db.add(
        PipelineSchedule(
            beat_key=sf.BEAT_KEY, task_name="t", minute=30, hour=11, enabled=False
        )
    )
    w.db.commit()
    r = run(w)
    assert r["status"] == "disabled" and r["reason"] == "admin" and "graded" in r
    assert w.picks() == []


def test_second_run_in_the_same_minute_is_skipped(w):
    qb_world(w)
    assert run(w)["status"] == "ok"
    n = len(w.picks())
    assert run(w) == {"status": "skipped"} and len(w.picks()) == n


def test_never_raises_into_the_pipeline(w, monkeypatch):
    qb_world(w)

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(sf, "_candidates", boom)
    r = run(w)
    assert r["status"] == "error" and "boom" in r["error"]
    assert w.picks() == []  # and the session is still usable
    monkeypatch.undo()


# ---------------------------------------------------------------------------------- candidates + line of record


def test_fanduel_line_of_record_and_full_row(w):
    qb_world(w)
    r = run(w)
    assert (r["status"], r["season"], r["week"], r["candidates"], r["scored"]) == (
        "ok",
        2026,
        13,
        1,
        1,
    )
    p = w.pick("00-1")
    assert (p.line, p.book, p.price, p.side, p.tier) == (
        250.5,
        "fanduel",
        -115,
        "over",
        "qualified",
    )
    assert (p.season, p.week, p.game_date, p.team, p.opponent, p.is_home) == (
        2026,
        13,
        GAME_DATE,
        "PHI",
        "DAL",
        True,
    )
    assert (p.position, p.headshot_url, p.config_version) == (
        "QB",
        "https://img/00-1.png",
        "nfl-streak-v1",
    )
    assert p.matchup_note.startswith("vs average pass D (DAL")
    assert p.defense["abbr"] == "DAL" and p.defense["basis"] == "2026 to date"
    assert (p.best_book, p.best_price) == ("fanduel", -115)  # only FanDuel quotes 250.5
    assert p.edge is not None and p.rank_score is not None


def test_modal_line_when_fanduel_absent(w):
    w.history("00-1", "Ann Alpha")
    w.capture(
        [
            ("draftkings", "player_pass_yds", "Ann Alpha", 249.5, -110, -110),
            ("betmgm", "player_pass_yds", "Ann Alpha", 249.5, -105, -115),
            ("caesars", "player_pass_yds", "Ann Alpha", 252.5, -110, -110),
        ]
    )
    run(w)
    p = w.pick("00-1")
    assert (p.line, p.book, p.price) == (
        249.5,
        "betmgm",
        -105,
    )  # best price at the modal line


def test_game_ids_are_saved_on_every_filter(w):
    qb_world(w)
    run(w)
    f = w.pick("00-1").filters
    assert [x["key"] for x in f] == ["l10", "position", "season", "venue", "rest"]
    assert all(x["game_ids"] for x in f) and len(f[0]["game_ids"]) == 10


def test_unpriced_prop_is_scored_but_never_published(w):
    w.history("00-1", "Ann Alpha")
    w.capture([("fanduel", "player_pass_yds", "Ann Alpha", 250.5, None, -105)])
    run(w)
    p = w.pick("00-1")
    assert (p.tier, p.price) == ("none", None) and p.filters


def test_under_side_scored_for_yardage(w):
    w.history("00-1", "Ann Alpha", hit=False)  # 10 yds every game
    w.capture([("fanduel", "player_pass_yds", "Ann Alpha", 250.5, -115, -105)])
    run(w)
    p = w.pick("00-1")
    assert (p.side, p.tier, p.price) == ("under", "qualified", -105)


# ---------------------------------------------------------------------------------- anytime TD


def td_world(w, quotes):
    w.history("00-2", "Rex Runner", pos="RB", market="rushing", td=True)
    w.capture(
        [(b, "player_anytime_td", "Rex Runner", None, yes, no) for b, yes, no in quotes]
    )


def test_anytime_td_uses_fanduel_yes_price(w):
    td_world(
        w, [("fanduel", -150, 120), ("draftkings", -135, 110), ("betmgm", 110, -140)]
    )
    run(w)
    p = w.pick("00-2", "anytime_td")
    assert (p.line, p.side, p.book, p.price, p.tier) == (
        0.5,
        "over",
        "fanduel",
        -150,
        "qualified",
    )
    assert (p.best_book, p.best_price) == ("betmgm", 110)
    assert p.current_line == 0.5 and p.defense["stat_label"].startswith(
        "TDs allowed to RB"
    )


def test_anytime_td_best_offerable_yes_when_fanduel_absent(w):
    td_world(
        w, [("draftkings", -135, 110), ("betmgm", -120, 100), ("pinnacle", 200, -250)]
    )
    run(w)
    p = w.pick("00-2", "anytime_td")
    assert (p.book, p.price) == (
        "betmgm",
        -120,
    )  # pinnacle is reference-only, never the price


# ---------------------------------------------------------------------------------- names


def test_unmatched_and_ambiguous_names_are_counted_not_guessed(w):
    w.history("00-1", "Ann Alpha")
    w.history("00-3", "Sam Same", team="PHI")
    w.history("00-4", "Sam Same", team="DAL")  # two same-named players on the two teams
    w.history("00-5", "Gone Elsewhere", team="KC")  # right name, wrong teams
    w.capture(
        [
            ("fanduel", "player_pass_yds", "Ann Alpha", 250.5, -115, -105),
            ("fanduel", "player_pass_yds", "Sam Same", 250.5, -115, -105),
            ("fanduel", "player_pass_yds", "Gone Elsewhere", 250.5, -115, -105),
            ("fanduel", "player_pass_yds", "Nobody Known", 250.5, -115, -105),
        ]
    )
    r = run(w)
    assert (
        r["candidates"],
        r["unmatched_names"],
        r["ambiguous_names"],
        r["scored"],
    ) == (4, 2, 1, 1)
    assert [p.player_id for p in w.picks()] == ["00-1"]


# ---------------------------------------------------------------------------------- availability


def test_out_is_dropped_questionable_is_a_warning(w):
    qb_world(w)
    w.history("00-6", "Quinn Question", pos="WR", market="receiving_yards")
    w.history("00-7", "Oscar Out", pos="WR", market="receiving_yards")
    w.capture(
        [
            ("fanduel", "player_reception_yds", "Quinn Question", 60.5, -115, -105),
            ("fanduel", "player_reception_yds", "Oscar Out", 60.5, -115, -105),
        ],
        event_id="ev1",
    )
    w.injuries.update({"00-6": "Questionable", "00-7": "Out"})
    r = run(w)
    assert r["dropped_inactive"] == 1 and "injuries_unavailable" not in r["warnings"]
    assert "questionable" in w.pick("00-6", "receiving_yards").warnings
    assert w.picks(player_id="00-7") == []


def test_injury_load_failure_warns_and_nothing_is_dropped(w, monkeypatch):
    qb_world(w)

    def down(season, week):
        raise TimeoutError("nflverse down")

    monkeypatch.setattr(sf, "_load_injuries", down)
    r = run(w)
    assert r["status"] == "ok" and "injuries_unavailable" in r["warnings"]
    assert r["availability"] is None and r["dropped_inactive"] == 0 and r["scored"] == 1


def test_report_pending_vs_reported(w):  # M2
    qb_world(w)
    w.reported = False  # the file loads but the open week has no record yet (Tuesday)
    r = run(w)
    assert (
        r["availability"] == "report_pending"
        and "injuries_unavailable" not in r["warnings"]
    )
    assert (
        slate_store.load_slate(w.db, SEASON, WEEK)["availability"] == "report_pending"
    )
    w.reported = True
    r = run(w, NOW + timedelta(minutes=5))
    assert r["availability"] == "reported"
    assert slate_store.load_slate(w.db, SEASON, WEEK)["availability"] == "reported"


def test_did_not_practice_is_a_warning_not_a_drop(w):  # M2
    qb_world(w)
    w.injuries["00-1"] = "did_not_practice"
    r = run(w)
    assert r["dropped_inactive"] == 0 and "did_not_practice" in w.pick("00-1").warnings


def test_real_injury_loader_rules(
    monkeypatch,
):  # M2: NaN game status, practice only, no carry-over
    from app.services.etl.nfl import anytime_td_availability as av

    nan = float("nan")
    recs = [
        {"gsis_id": "a", "week": 13, "report_status": nan, "practice_status": "Did Not Participate In Practice"},
        {"gsis_id": "b", "week": 13, "report_status": "Questionable", "practice_status": "Limited Participation in Practice"},
        {"gsis_id": "c", "week": 13, "report_status": "Doubtful", "practice_status": "Did Not Participate In Practice"},
        {"gsis_id": "d", "week": 13, "report_status": nan, "practice_status": "Full Participation in Practice"},
        {"gsis_id": "e", "week": 13, "report_status": "Out", "practice_status": nan},
        {"gsis_id": "f", "week": 12, "report_status": "Out", "practice_status": nan},  # last week
    ]  # fmt: skip
    monkeypatch.setattr(av, "load_injury_records", lambda season: recs)
    got, reported = _REAL_LOAD_INJURIES(SEASON, WEEK)
    assert got == {
        "a": "did_not_practice",
        "b": "Questionable",
        "c": "Doubtful",
        "e": "Out",
    }
    assert reported
    assert _REAL_LOAD_INJURIES(SEASON, 14) == (
        {},
        False,
    )  # loads, but no report for week 14 yet
    monkeypatch.setattr(av, "load_injury_records", lambda season: [])
    assert _REAL_LOAD_INJURIES(SEASON, WEEK) is None  # cannot load


def test_anytime_td_injury_reader_still_ignores_a_practice_only_record():
    """The streak finder reads practice status itself; the anytime-TD model's reader is left
    as it was (a midweek rest day must not zero a player's touchdown probability)."""
    from app.services.etl.nfl import anytime_td_availability as av

    recs = [{"gsis_id": "a", "week": 13, "report_status": float("nan"),
             "practice_status": "Did Not Participate In Practice"}]  # fmt: skip
    assert av.latest_injury_status_by_player(recs, week=13) == {}


def test_injury_timeout_does_not_hang_the_run(w, monkeypatch):
    qb_world(w)
    monkeypatch.setattr(sf, "INJURY_TIMEOUT_S", 0.1)
    monkeypatch.setattr(sf, "_load_injuries", lambda s, wk: time.sleep(1.5) or {})
    t0 = time.monotonic()
    r = run(w)
    assert time.monotonic() - t0 < 1.0
    assert "injuries_unavailable" in r["warnings"] and r["scored"] == 1


# ---------------------------------------------------------------------------------- history


def test_stale_history_skips_the_player(w):
    w.history("00-1", "Ann Alpha", weeks_2026=range(5, 9))  # last row week 8
    w.history(
        "00-8", "Team Mate", weeks_2026=range(5, 13)
    )  # PHI played weeks 9-12 without him
    w.capture([("fanduel", "player_pass_yds", "Ann Alpha", 250.5, -115, -105)])
    r = run(w)
    assert (r["stale_history"], r["scored"]) == (1, 0)


def test_neutral_game_gets_inactive_venue_filter_and_null_is_home(w, monkeypatch):
    qb_world(w)
    monkeypatch.setattr(
        sf, "_load_schedule", lambda season: [{**SCHEDULE[0], "location": "Neutral"}]
    )
    assert run(w)["scored"] == 1
    p = w.pick("00-1")
    assert p.is_home is None
    v = next(f for f in p.filters if f["key"] == "venue")
    assert (v["status"], v["label"]) == ("off", "Venue")


# ---------------------------------------------------------------------------------- withdrawals


def second_capture(w, quotes, at):
    w.capture(quotes, at=at)


LATER = NOW + timedelta(hours=3)


def test_line_moved_withdraws(w):
    qb_world(w)
    run(w)
    # new FanDuel line 295.5: even weeks hit, odd miss -> not shown at the new line
    w.capture(
        [("fanduel", "player_pass_yds", "Ann Alpha", 295.5, -110, -110)],
        at=LATER - timedelta(minutes=30),
    )
    run(w, LATER)
    rows = {p.run_at: p for p in w.picks(withdrawn_reason="line_moved")}
    assert len(rows) == 1
    p = next(iter(rows.values()))
    assert (p.line, p.current_line, p.tier) == (250.5, 295.5, "qualified")


def test_ruled_out_withdraws(w):
    qb_world(w)
    run(w)
    w.injuries["00-1"] = "Out"
    run(w, LATER)
    (p,) = w.picks(withdrawn_reason="ruled_out")
    assert p.player_id == "00-1" and p.current_price is None


def test_no_line_withdraws(w):
    qb_world(w)
    w.history("00-9", "Other Guy")
    run(w)
    w.capture(
        [("fanduel", "player_pass_yds", "Other Guy", 240.5, -110, -110)],
        at=LATER - timedelta(minutes=30),
    )
    run(w, LATER)
    (p,) = w.picks(player_id="00-1", withdrawn_reason="no_line")
    assert p.line == 250.5


def test_no_longer_qualifies_withdraws(w):
    qb_world(w)
    run(w)
    w.db.query(NFLPlayerGame).filter_by(player_id="00-1", season=2026).update(
        {"passing_yards": 0}
    )
    w.db.commit()
    run(w, LATER)
    (p,) = w.picks(withdrawn_reason="no_longer_qualifies")
    assert (p.player_id, p.tier) == ("00-1", "qualified")


def test_stale_history_withdraws(w):
    qb_world(w)
    w.history("00-8", "Team Mate")
    run(w)
    w.db.query(NFLPlayerGame).filter(
        NFLPlayerGame.player_id == "00-1",
        NFLPlayerGame.season == 2026,
        NFLPlayerGame.week > 8,
    ).delete()
    w.db.commit()
    run(w, LATER)
    (p,) = w.picks(withdrawn_reason="stale_history")
    assert p.player_id == "00-1"


def test_published_row_stays_live_when_still_qualifying(w):
    qb_world(w)
    run(w)
    w.capture(
        [("fanduel", "player_pass_yds", "Ann Alpha", 251.5, -120, 100)],
        at=LATER - timedelta(minutes=30),
    )
    run(w, LATER)
    live = [p for p in w.picks(run_at=LATER.replace(second=0)) if p.tier == "qualified"]
    assert [(p.line, p.withdrawn_reason) for p in live] == [
        (250.5, None)
    ]  # as published


def test_kicked_off_game_is_not_rescored_or_carried(w):
    qb_world(w)
    run(w)
    after = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)  # an hour after kickoff
    r = run(w, after)
    assert r["candidates"] == 0
    assert w.picks(run_at=after) == []  # nothing new written for the started game


def test_only_the_newest_run_keeps_none_rows(w):
    w.history("00-1", "Ann Alpha")
    w.capture(
        [("fanduel", "player_pass_yds", "Ann Alpha", 250.5, None, -105)]
    )  # no Over price
    run(w)
    assert [p.tier for p in w.picks(player_id="00-1")] == ["none"]
    run(w, LATER)
    assert {p.run_at for p in w.picks(player_id="00-1", tier="none")} == {
        LATER.replace(second=0, tzinfo=None)
    }


def test_unshown_row_of_a_kicked_off_game_survives_later_runs(w):  # review S1
    w.history("00-1", "Ann Alpha")
    w.capture(
        [("fanduel", "player_pass_yds", "Ann Alpha", 250.5, None, -105)]
    )  # unshown
    run(w)
    after = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)  # an hour after kickoff
    run(w, after)  # the game is not re-scored, so nothing replaces its row
    assert [p.tier for p in w.picks(player_id="00-1")] == ["none"]


# ---------------------------------------------------------------------------------- runtime


def test_400_prop_slate_is_fast_with_one_history_query(w, monkeypatch):
    abbrs = [a for a in _CANONICAL_BY_ABBR if a not in {"LA", "LAS", "WSH"}]
    assert len(abbrs) == 32
    games = [(abbrs[2 * i], abbrs[2 * i + 1]) for i in range(16)]
    monkeypatch.setattr(
        sf,
        "_load_schedule",
        lambda season: [
            {"week": 13, "game_type": "REG", "home_team": h, "away_team": a,
             "gameday": "2026-12-06", "gametime": "13:00", "home_rest": 7, "away_rest": 7}
            for h, a in games
        ],
    )  # fmt: skip
    hist, quotes = [], {}
    for gi, (h, a) in enumerate(games):
        for side, (team, opp) in enumerate(((h, a), (a, h))):
            for n in range(6):  # 16 games x 2 teams x 6 receivers = 192 players
                pid, name = f"00-{gi:02d}{side}{n}", f"Pl{gi}{side}{n} Rec"
                for season, weeks in ((2025, range(1, 18)), (2026, range(1, 13))):
                    for wk in weeks:
                        hist.append(dict(
                            player_id=pid, player_name=name, position="WR", season=season, week=wk,
                            season_type="REG", game_date=date(season, 9, 1) + timedelta(weeks=wk),
                            team=team, opponent=opp, is_home=side == 0, days_rest=7, offense_pct=0.8,
                            targets=6, receiving_yards=40 + (wk * 7 + n) % 50, receiving_tds=wk % 2,
                        ))  # fmt: skip
                quotes.setdefault(gi, []).extend(
                    [
                        ("fanduel", "player_reception_yds", name, 50.5, -115, -105),
                        ("fanduel", "player_anytime_td", name, None, 200, -260),
                    ]
                )
    w.db.bulk_insert_mappings(NFLPlayerGame, hist)
    w.db.commit()
    from app.services.etl.nfl.team_names import _CANONICAL_BY_ABBR as full

    for gi, (h, a) in enumerate(games):
        w.capture(quotes[gi], home=full[h], away=full[a], event_id=f"ev{gi}")
    seen = []
    event.listen(
        w.engine, "before_cursor_execute",
        lambda c, cur, stmt, *x: seen.append(stmt) if "FROM pred_nfl_player_games" in stmt else None,
    )  # fmt: skip
    t0 = time.monotonic()
    r = run(w, grade=False)
    assert r["status"] == "ok" and r["candidates"] == 384
    assert time.monotonic() - t0 < 10
    assert len(seen) == 1


# ---------------------------------------------------------------------------------- review R3


def test_defense_tier_with_history_a_week_behind(w):
    # Table only reaches week 10 but the slate is week 13: tier_for reuses the newest cut, and
    # the 'of' count must come from that same table (it used to KeyError -> status error).
    qb_world(w, weeks_2026=range(5, 11))
    r = run(w)
    assert r["status"] == "ok" and r["scored"] == 1
    d = w.pick("00-1").defense
    assert d["of"] == 1 and d["basis"] == "2026 to date"


def test_old_injury_report_does_not_keep_a_returned_player_out(w, monkeypatch):
    # nflverse lists a player only in the weeks he is on the report: a week-10 'Out' with no
    # later entry means he is healthy now, not still out.
    from app.services.etl.nfl import anytime_td_availability as av

    recs = [
        {"gsis_id": "00-1", "week": 10, "report_status": "Out"},
        {"gsis_id": "00-2", "week": 13, "report_status": "Doubtful"},
    ]
    monkeypatch.setattr(av, "load_injury_records", lambda season: recs)
    assert _REAL_LOAD_INJURIES(SEASON, WEEK) == ({"00-2": "Doubtful"}, True)


def test_line_moving_back_keeps_the_published_row_live(w):
    qb_world(w)
    run(w)
    w.capture(
        [("fanduel", "player_pass_yds", "Ann Alpha", 295.5, -110, -110)],
        at=LATER - timedelta(minutes=30),
    )
    run(w, LATER)
    back = LATER + timedelta(hours=3)
    w.capture(
        [("fanduel", "player_pass_yds", "Ann Alpha", 250.5, -115, -105)],
        at=back - timedelta(minutes=30),
    )
    run(w, back)
    live = [
        p
        for p in w.picks(run_at=back.replace(second=0, tzinfo=None))
        if p.tier == "qualified"
    ]
    assert [(p.line, p.withdrawn_reason) for p in live] == [(250.5, None)]


def test_thursday_kickoff_stops_only_thursday_props(w, monkeypatch):
    thu = datetime(
        2026, 12, 3, 1, 15
    )  # Thursday night kickoff, already past at NOW+... see below
    sched = SCHEDULE + [
        {"week": 13, "game_type": "REG", "home_team": "KC", "away_team": "LV",
         "gameday": "2026-12-03", "gametime": "20:15", "home_rest": 7, "away_rest": 7}
    ]  # fmt: skip
    monkeypatch.setattr(sf, "_load_schedule", lambda season: sched)
    qb_world(w)
    w.history("00-3", "Pat Thursday", team="KC")
    w.db.query(NFLPlayerGame).filter_by(player_id="00-3").update({"opponent": "LV"})
    w.db.commit()
    w.capture(
        [("fanduel", "player_pass_yds", "Pat Thursday", 250.5, -115, -105)],
        commence=thu, home="Kansas City Chiefs", away="Las Vegas Raiders", event_id="ev2",
    )  # fmt: skip
    first = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
    run(w, first)
    after = datetime(
        2026, 12, 3, 3, 0, tzinfo=timezone.utc
    )  # Thursday game is under way
    r = run(w, after)
    assert r["candidates"] == 1
    assert {p.player_id for p in w.picks(run_at=after.replace(tzinfo=None))} == {"00-1"}


def test_la_and_lar_spellings_match_across_table_and_snapshots(w, monkeypatch):
    sched = [dict(SCHEDULE[0], home_team="LA", away_team="DAL")]
    monkeypatch.setattr(sf, "_load_schedule", lambda season: sched)
    w.history("00-1", "Ann Alpha", team="LA")
    w.capture(
        [("fanduel", "player_pass_yds", "Ann Alpha", 250.5, -115, -105)],
        home="Los Angeles Rams", away=DAL,
    )  # fmt: skip
    r = run(w)
    assert r["scored"] == 1
    assert w.pick("00-1").team == "LAR"


# ---------------------------------------------------------------------------------- round 2: B1


def _later_week(weeks=(13, 14)):
    """Schedule rows: week 13 as SCHEDULE plus a week 14 (PHI-DAL again, a week later)."""
    rows = list(SCHEDULE)
    if 14 in weeks:
        rows.append({**SCHEDULE[0], "week": 14, "gameday": "2026-12-13"})
    return rows


def test_schedule_down_uses_the_last_saved_slate(w, monkeypatch):
    qb_world(w)
    assert run(w)["week"] == WEEK  # schedule up: slate saved
    saved = slate_store.load_slate(w.db)
    assert (saved["season"], saved["week"]) == (SEASON, WEEK)
    assert {frozenset((g["home"], g["away"])) for g in saved["games"]} == {
        frozenset(("PHI", "DAL")), frozenset(("KC", "LV"))
    }  # fmt: skip
    monkeypatch.setattr(sf, "_load_schedule", lambda season: None)
    later = NOW + timedelta(hours=3)
    r = run(w, later)
    assert r["status"] == "ok" and r["week"] == WEEK and r["scored"] == 1
    assert {p.week for p in w.picks()} == {WEEK}


def test_schedule_down_and_nothing_saved_writes_and_deletes_nothing(
    w, monkeypatch
):  # B1
    qb_world(w)
    run(w)
    before = sorted((p.id, p.tier) for p in w.picks())
    w.db.query(NFLSlate).delete()  # nothing saved
    w.db.commit()
    monkeypatch.setattr(sf, "_load_schedule", lambda season: None)
    r = run(w, NOW + timedelta(hours=3))
    assert r == {"status": "error", "reason": "schedule_unavailable"}
    assert sorted((p.id, p.tier) for p in w.picks()) == before
    assert w.db.query(NFLSlate).count() == 0


def test_schedule_down_and_saved_slate_all_kicked_off_is_an_error(w, monkeypatch):  # B1
    qb_world(w)
    run(w)
    monkeypatch.setattr(sf, "_load_schedule", lambda season: None)
    r = run(
        w, datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
    )  # Wednesday after the week
    assert r == {"status": "error", "reason": "schedule_unavailable"}


def test_week_never_comes_from_the_calendar(
    w, monkeypatch
):  # B1: the reviewer's Tuesday case
    # Tuesday 12-01: the calendar week still says 12 (Thursday rollover) but the open slate is 13.
    monkeypatch.setattr(sf, "_load_schedule", lambda season: [
        {**SCHEDULE[0], "week": 12, "gameday": "2026-11-29", "gametime": "13:00"},
        *SCHEDULE,
    ])  # fmt: skip
    w.history("00-1", "Ann Alpha")
    w.capture([("fanduel", "player_pass_yds", "Ann Alpha", 250.5, -115, -105)],
              at=datetime(2026, 12, 1, 14, 0))  # fmt: skip
    r = run(w, datetime(2026, 12, 1, 17, 0, tzinfo=timezone.utc))
    assert r["week"] == 13 and {p.week for p in w.picks()} == {13}


def test_each_event_is_stored_under_the_week_of_its_own_game(w, monkeypatch):  # B1
    qb_world(w)
    w.history("00-3", "Rex Rematch")
    # Next week's PHI-DAL rematch (same teams, a week later) must not be filed under week 13.
    w.capture([("fanduel", "player_pass_yds", "Rex Rematch", 250.5, -115, -105)],
              commence=datetime(2026, 12, 13, 18, 0), event_id="ev-next")  # fmt: skip
    monkeypatch.setattr(sf, "_load_schedule", lambda season: _later_week())
    r = run(w)
    assert r["week"] == 13 and r["candidates"] == 1
    assert {(p.player_id, p.week) for p in w.picks()} == {("00-1", 13)}


def test_slate_week_rolls_when_the_last_game_kicks_off(w, monkeypatch):  # B1
    qb_world(w)
    monkeypatch.setattr(sf, "_load_schedule", lambda season: _later_week())
    r = run(
        w, datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)
    )  # Tuesday after Monday night
    assert r["week"] == 14 and r["candidates"] == 0


def _pick(w, **kw):
    base = dict(
        season=SEASON, week=WEEK, game_date=GAME_DATE, run_at=NOW, player_id="00-1",
        player_name="Ann Alpha", team="PHI", opponent="DAL", market="passing_yards",
        side="over", line=250.5, price=-115, book="fanduel", tier="qualified",
    )  # fmt: skip
    w.db.add(NFLStreakPick(**{**base, **kw}))
    w.db.commit()


def _row(w, game_date, week=WEEK, yds=300):
    w.db.add(NFLPlayerGame(
        player_id="00-1", player_name="Ann Alpha", position="QB", season=SEASON, week=week,
        season_type="REG", game_date=game_date, team="PHI", opponent="DAL", passing_yards=yds,
        attempts=30, passing_tds=1, interceptions=0, completions=20,
    ))  # fmt: skip
    w.db.commit()


def test_grading_cannot_use_another_games_row(w):  # B1 belt and braces
    _pick(w)  # a week-13 pick for the 12-06 game
    _row(w, date(2026, 11, 29))  # but the only 'week 13' row is last Sunday's game
    r = sf._grade(w.db, date(2026, 12, 8))
    assert (
        r["graded"] == 0 and w.picks()[0].result is None
    )  # pending, never graded from it
    w.db.query(NFLPlayerGame).update(
        {"game_date": date(2026, 12, 6), "passing_yards": 320}
    )
    w.db.commit()  # the stats ETL now has the real game's row
    assert sf._grade(w.db, date(2026, 12, 8))["graded"] == 1
    assert (w.picks()[0].result, w.picks()[0].actual_value) == ("hit", 320)


def test_grading_matches_a_row_a_day_off(w):  # time zones: stored date within a day
    _pick(w)
    _row(w, date(2026, 12, 7))
    assert sf._grade(w.db, date(2026, 12, 8))["graded"] == 1


def test_mislabelled_pick_is_not_voided_by_another_games_rows(w):  # B1
    _pick(w)
    w.db.add(NFLPlayerGame(  # a teammate's row for the week-13 label, but of the earlier game
        player_id="00-9", player_name="Tim Mate", position="WR", season=SEASON, week=WEEK,
        season_type="REG", game_date=date(2026, 11, 29), team="PHI", opponent="DAL",
    ))  # fmt: skip
    w.db.commit()
    r = sf._grade(w.db, date(2026, 12, 8))
    assert (r["void"], r["pending"]) == (0, 1)


# ---------------------------------------------------------------------------------- round 2: M7, M4, M1, M5


def test_run_uses_now_for_the_season_and_week(w, monkeypatch):  # M7
    qb_world(w)
    seen = []
    monkeypatch.setattr(
        sf, "_load_schedule", lambda season: seen.append(season) or SCHEDULE
    )
    run(w, NOW)
    assert seen == [2026]
    run(
        w, datetime(2027, 2, 2, 12, 0, tzinfo=timezone.utc)
    )  # Super Bowl season: still 2026
    assert seen[-1] == 2026


def test_team_defense_props_are_skipped_not_unmatched(w):  # M4
    qb_world(w)
    w.capture([
        ("fanduel", "player_anytime_td", "Rams D/ST", None, 900, None),
        ("fanduel", "player_anytime_td", "Cowboys Defense", None, 900, None),
        ("fanduel", "player_anytime_td", "Nobody Known", None, 300, None),
    ])  # fmt: skip
    r = run(w)
    assert (r["skipped_defense"], r["unmatched_names"], r["scored"]) == (2, 1, 1)


def _td_world(w, hist_name, team="PHI", pid="00-2", prop_name="Irv Charles"):
    w.history("00-1", "Ann Alpha")
    w.history(pid, hist_name, team=team, pos="WR", market="receiving_yards", td=True)
    w.capture([("fanduel", "player_anytime_td", prop_name, None, 300, None)])


def test_nickname_matches_a_unique_prefix_on_the_same_team(w):  # M4 hit
    _td_world(w, "Irvin Charles")
    r = run(w)
    assert (r["unmatched_names"], r["ambiguous_names"], r["scored"]) == (0, 0, 2 - 1)
    assert w.pick("00-2", "anytime_td").player_name == "Irv Charles"


def test_nickname_with_two_candidates_stays_unmatched(w):  # M4 ambiguous
    _td_world(w, "Irvin Charles")
    w.history("00-3", "Irving Charles", pos="WR", market="receiving_yards", td=True)
    r = run(w)
    assert (r["unmatched_names"], r["scored"]) == (1, 0)


def test_nickname_on_the_wrong_team_stays_unmatched(w):  # M4 wrong team
    _td_world(w, "Irvin Charles", team="SEA")
    r = run(w)
    assert (r["unmatched_names"], r["scored"]) == (1, 0)


def test_short_first_names_never_prefix_match(w):  # M4: min 3 letters
    _td_world(w, "Irvin Charles", prop_name="Ir Charles")
    assert run(w)["unmatched_names"] == 1


def test_off_position_player_is_tiered_as_wr_when_he_has_targets(w):  # M1
    w.history("00-1", "Ann Alpha")
    w.history("00-5", "Corey Corner", pos="CB", market="receiving_yards")
    w.history(
        "00-6", "Wes Wideout", pos="WR", market="receiving_yards"
    )  # the WR defense pool
    w.capture([("fanduel", "player_reception_yds", "Corey Corner", 60.5, -115, -105)])
    assert run(w)["scored"] == 1
    p = w.pick("00-5", "receiving_yards")
    assert p.position == "CB" and p.matchup_note.startswith("listed CB, tiered as WR")
    assert p.defense is not None and "to WR" in p.defense["stat_label"]
    assert next(f for f in p.filters if f["key"] == "position")["status"] != "off"


def test_off_position_player_without_targets_stays_ungrouped(w):  # M1
    w.history("00-1", "Ann Alpha")
    w.history("00-5", "Kyle Kicker", pos="K", market="receiving_yards")
    w.db.query(NFLPlayerGame).filter_by(player_id="00-5").update({"targets": 0})
    w.db.commit()
    w.capture([("fanduel", "player_reception_yds", "Kyle Kicker", 60.5, -115, -105)])
    run(w)
    p = w.pick("00-5", "receiving_yards")
    assert p.defense is None and p.matchup_note is None


def test_tier_group_is_the_current_position_for_every_past_game(w):  # M5
    from app.services.etl.nfl import streak_scoring as sc

    class G:
        def __init__(self, pos, targets):
            self.stats = {"targets": targets}

    games = [G("RB", 5)]
    assert sc.tier_group("receiving_yards", "TE", games) == (
        "TE",
        None,
    )  # newest row wins
    assert sc.tier_group("receiving_yards", "FB", games) == ("RB", None)
    assert sc.tier_group("passing_yards", "CB", games) == (
        None,
        None,
    )  # QB market unaffected
    assert sc.tier_group("receiving_yards", "CB", games) == (
        "WR",
        "listed CB, tiered as WR",
    )
    assert sc.tier_group("receiving_yards", "CB", [G("CB", 0)]) == (None, None)


# ---------------------------------------------------------------------------------- round 2 review R6


def test_schedule_error_still_grades_earlier_picks(
    w, monkeypatch
):  # R6: grading needs no slate
    _pick(w)
    _row(w, GAME_DATE)
    monkeypatch.setattr(sf, "_load_schedule", lambda season: None)
    w.db.query(NFLSlate).delete()
    w.db.commit()
    r = run(w, datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc))
    assert r["status"] == "error" and r["reason"] == "schedule_unavailable"
    assert r["graded"] == 1 and w.picks()[0].result == "hit"
    assert (
        w.db.query(NFLStreakPick).count() == 1
    )  # nothing written or deleted besides the grade


def test_ruled_out_players_unshown_row_is_pruned(
    w,
):  # R6 S1: no stale All-props row for an Out player
    w.history("00-1", "Ann Alpha")
    w.capture(
        [("fanduel", "player_pass_yds", "Ann Alpha", 250.5, None, -105)]
    )  # unshown
    run(w)
    assert [p.tier for p in w.picks(player_id="00-1")] == ["none"]
    w.injuries["00-1"] = "Out"
    run(w, LATER)
    assert w.picks(player_id="00-1") == []


def test_january_postseason_week_stays_in_the_regular_season_year(
    w, monkeypatch
):  # R6 rollover
    monkeypatch.delenv("NFL_SEASON", raising=False)
    seen = []
    post = {**SCHEDULE[0], "week": 19, "game_type": "WC", "gameday": "2027-01-10"}
    monkeypatch.setattr(
        sf, "_load_schedule", lambda season: seen.append(season) or [post]
    )
    r = run(w, datetime(2027, 1, 6, 15, 0, tzinfo=timezone.utc))
    assert seen == [2026] and (r["season"], r["week"]) == (2026, 19)
    assert [(s.season, s.week) for s in w.db.query(NFLSlate)] == [(2026, 19)]
