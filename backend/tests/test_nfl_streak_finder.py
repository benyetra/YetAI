"""NFL Streak Finder run: flag, admin switch, candidates, names, availability, history, scoring,
withdrawals, kickoff stop, runtime. Snapshots go in through the real writer (odds_snapshots)
with the real Odds API market keys; history rows are seeded straight into pred_nfl_player_games.
"""

import time
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.models.database_models import PipelineSchedule, SleeperPlayer
from app.models.predictions_models import (
    NFLPlayerGame,
    NFLStreakPick,
    OddsLineSnapshot,
)
from app.services import odds_snapshots as snaps
from app.services.etl.nfl import streak_finder as sf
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
    }
]  # fmt: skip


class World:
    def __init__(self, monkeypatch):
        monkeypatch.setenv("NFL_STREAK_FINDER_ENABLED", "all")
        monkeypatch.setattr(sf, "get_nfl_season", lambda: SEASON)
        monkeypatch.setattr(sf, "get_current_nfl_week", lambda season=None: 12)
        monkeypatch.setattr(sf, "_load_schedule", lambda season: SCHEDULE)
        self.injuries = {}
        monkeypatch.setattr(sf, "_load_injuries", lambda s, w: self.injuries)
        self.engine = create_engine("sqlite://")
        for t in (
            NFLPlayerGame, NFLStreakPick, OddsLineSnapshot, PipelineSchedule, SleeperPlayer,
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


def test_injury_load_failure_warns_and_falls_back_to_sleeper(w, monkeypatch):
    qb_world(w)

    def down(season, week):
        raise TimeoutError("nflverse down")

    monkeypatch.setattr(sf, "_load_injuries", down)
    w.db.add(
        SleeperPlayer(
            sleeper_player_id="s1",
            full_name="Ann Alpha",
            team="PHI",
            injury_status="Out",
        )
    )
    w.db.commit()
    r = run(w)
    assert r["status"] == "ok" and "injuries_unavailable" in r["warnings"]
    assert r["dropped_inactive"] == 1 and w.picks() == []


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


def test_schedule_unavailable_falls_back_to_snapshots(w, monkeypatch):
    qb_world(w)
    monkeypatch.setattr(sf, "_load_schedule", lambda season: None)
    r = run(w)
    assert "schedule_unavailable" in r["warnings"] and r["scored"] == 1
    p = w.pick("00-1")
    assert (p.team, p.opponent, p.is_home, p.week) == (
        "PHI",
        "DAL",
        True,
        12,
    )  # calendar week
    assert (
        p.filters[4]["label"] == "Long"
    )  # 12 days since the team's newest row (2026-11-24)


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
    w.capture([("fanduel", "player_pass_yds", "Ann Alpha", 250.5, None, -105)])  # unshown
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
    assert _REAL_LOAD_INJURIES(SEASON, WEEK) == {"00-2": "Doubtful"}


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
