"""fill_game_context: team_id / started / days_rest from the table alone."""

from __future__ import annotations

from datetime import date, timedelta
from itertools import count

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.predictions_models import RecentGames
from app.services.etl.nba._game_context import compute_context, fill_game_context

A, B, C, D = 1610612738, 1610612743, 1610612747, 1610612752  # team ids
D0 = date(2026, 11, 3)
_pid = count(1000)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    RecentGames.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


_gid = count(50_000)


def add(db, player, day, opp, home, **kw):
    if kw.get("team_id") is not None:
        # A stored team comes from the payload, which always carries the game id.
        kw.setdefault("api_game_id", next(_gid))
    row = RecentGames(
        player_id=player,
        game_date=day,
        opponent_team_id=opp,
        home_game=home,
        minutes=kw.pop("minutes", 20.0),
        **kw,
    )
    db.add(row)
    db.flush()
    return row


def game(db, day, home_team, away_team, n=6, first=None, **kw):
    """n home players (opponent = away team) and n away players. Returns (home, away) rows."""
    first = first if first is not None else next(_pid)
    home = [
        add(db, first + i, day, away_team, True, minutes=30 - i, **kw) for i in range(n)
    ]
    away = [
        add(db, first + 500 + i, day, home_team, False, minutes=30 - i, **kw)
        for i in range(n)
    ]
    return home, away


def refresh(db, *rows):
    db.expire_all()
    return [db.get(RecentGames, r.id) for r in rows]


def test_api_game_id_pairing(db):
    home, away = game(db, D0, A, B, api_game_id=7)
    res = fill_game_context(db)
    assert res["team_id"] == 12
    assert {r.team_id for r in refresh(db, *home)} == {
        A
    }  # home side's team = away rows' opponent
    assert {r.team_id for r in refresh(db, *away)} == {B}


def test_single_game_date_pairing(db):
    home, away = game(db, D0, A, B)
    fill_game_context(db)
    assert refresh(db, home[0])[0].team_id == A
    assert refresh(db, away[0])[0].team_id == B


def test_multi_game_date_resolved_by_votes(db):
    # Two games on one date; players' earlier/later rows (payload team_id) tell which is which.
    h1, a1 = game(db, D0, A, B, first=1)
    h2, a2 = game(db, D0, C, D, first=100)
    for rows, team, opp in ((h1, A, B), (a1, B, A), (h2, C, D), (a2, D, C)):
        for r in rows:
            for off in (-3, 3):
                add(
                    db,
                    r.player_id,
                    D0 + timedelta(days=off),
                    opp,
                    off > 0,
                    team_id=team,
                )
    fill_game_context(db)
    got = {r.team_id for r in refresh(db, *h1)}
    assert got == {A}
    assert {r.team_id for r in refresh(db, *a2)} == {D}
    assert {r.team_id for r in refresh(db, *h2)} == {C}


def test_traded_player_gets_team_on_both_sides(db):
    # Player 1 plays for A before the trade and for C after; everyone else is single-game dates.
    rows = []
    for i, (day, opp_home, opp) in enumerate(
        [
            (D0, True, B),
            (D0 + timedelta(days=2), False, B),
            (D0 + timedelta(days=4), True, D),
            (D0 + timedelta(days=6), False, D),
        ]
    ):
        team = A if i < 2 else C
        other = opp
        # game: (team vs opp); the player is on `team`; 5 teammates + 6 opponents, all anchored-free
        mates = [
            add(db, 1 if k == 0 else next(_pid), day, opp, opp_home) for k in range(6)
        ]
        foes = [add(db, next(_pid), day, team, not opp_home) for _ in range(6)]
        rows.append((mates[0], team, other))
    fill_game_context(db)
    assert [r.team_id for r in refresh(db, *[x[0] for x in rows])] == [A, A, C, C]


def test_stray_filled_when_neighbours_agree_and_left_null_when_not(db):
    # Stray row: lone side (no opposite side that date) -> per-row fallback.
    anchors = [add(db, 1, D0 + timedelta(days=k), B, True, team_id=A) for k in (-4, 4)]
    stray = add(db, 1, D0, B, True)
    assert anchors
    split = [
        add(db, 2, D0 + timedelta(days=-4), B, True, team_id=A),
        add(db, 2, D0 + timedelta(days=4), D, True, team_id=C),
    ]
    stray2 = add(db, 2, D0, B, True)
    assert split
    fill_game_context(db)
    assert refresh(db, stray)[0].team_id == A
    assert refresh(db, stray2)[0].team_id is None


def test_stray_never_takes_its_own_opponent(db):
    add(db, 1, D0 - timedelta(days=3), B, True, team_id=A)
    stray = add(db, 1, D0, A, True)  # neighbours say A but the opponent is A
    fill_game_context(db)
    assert refresh(db, stray)[0].team_id is None


def test_payload_team_id_never_overwritten(db):
    home, away = game(db, D0, A, B, api_game_id=9)
    home[0].team_id = D  # deliberately inconsistent payload value
    db.flush()
    fill_game_context(db)
    assert refresh(db, home[0])[0].team_id == D


def test_started_from_position(db):
    home, _ = game(db, D0, A, B, api_game_id=1)
    for r in home[
        1:
    ]:  # five low-minute players hold the position, so the top scorer is not it
        r.position = "G"
    db.flush()
    fill_game_context(db)
    assert [r.started for r in refresh(db, *home)] == [
        False,
        True,
        True,
        True,
        True,
        True,
    ]


@pytest.mark.parametrize("n_pos", [3, 7])
def test_started_position_rule_out_of_range_falls_back_to_minutes(db, n_pos):
    home, _ = game(db, D0, A, B, n=8, api_game_id=1)
    for r in home[8 - n_pos :]:
        r.position = "F"
    db.flush()
    fill_game_context(db)
    assert [r.started for r in refresh(db, *home)] == [True] * 5 + [False] * 3


def test_started_top_five_minutes_with_tie_break(db):
    rows = [
        add(db, p, D0, B, True, minutes=m)
        for p, m in [
            (5, 30.0),
            (4, 30.0),
            (3, 20.0),
            (2, 20.0),
            (1, 20.0),
            (9, 20.0),
            (8, 1.0),
        ]
    ]
    started = {r.player_id: r.started for r in compute_rows(rows)}
    assert started == {5: True, 4: True, 1: True, 2: True, 3: True, 9: False, 8: False}


def compute_rows(rows):
    plain = [
        dict(
            id=r.id,
            player_id=r.player_id,
            game_date=r.game_date,
            opponent_team_id=r.opponent_team_id,
            home_game=r.home_game,
            api_game_id=r.api_game_id,
            team_id=r.team_id,
            minutes=r.minutes,
            position=r.position,
        )
        for r in rows
    ]
    out = compute_context(plain)
    return [type("R", (), {"player_id": r.player_id, **out[r.id]}) for r in rows]


def test_started_null_under_five_rows_and_over_fifteen(db):
    few = [add(db, p, D0, B, True) for p in range(1, 5)]
    big = [add(db, 100 + p, D0 + timedelta(days=1), C, True) for p in range(16)]
    fill_game_context(db)
    assert all(r.started is None for r in refresh(db, *few, *big))


def test_days_rest(db):
    r1 = add(db, 1, date(2026, 11, 3), B, True)
    r2 = add(db, 1, date(2026, 11, 4), B, True)  # back-to-back
    r3 = add(db, 1, date(2026, 11, 7), B, True)
    old = add(db, 2, date(2026, 4, 1), B, True)
    new = add(db, 2, date(2026, 11, 3), B, True)  # previous row is last season
    fill_game_context(db)
    assert [r.days_rest for r in refresh(db, r1, r2, r3, old, new)] == [
        None,
        1,
        3,
        None,
        None,
    ]


def test_since_limits_writes(db):
    early, _ = game(db, D0, A, B)
    late, _ = game(db, D0 + timedelta(days=10), A, B)
    res = fill_game_context(db, since=D0 + timedelta(days=5))
    assert all(r.team_id is None for r in refresh(db, *early))
    assert all(r.team_id == A for r in refresh(db, *late))
    assert res["rows"] == 24  # the whole season is loaded for context


def test_dry_run_counts_but_writes_nothing(db):
    game(db, D0, A, B)
    res = fill_game_context(db, dry_run=True)
    assert res["team_id"] == 12
    assert db.query(RecentGames).filter(RecentGames.team_id.isnot(None)).count() == 0


def test_idempotent(db):
    game(db, D0, A, B)
    game(db, D0 + timedelta(days=1), A, C)
    first = fill_game_context(db)
    snapshot = [
        (r.id, r.team_id, r.started, r.days_rest)
        for r in db.query(RecentGames).order_by(RecentGames.id)
    ]
    second = fill_game_context(db)
    assert first["team_id"] and first["started"]
    assert (second["team_id"], second["started"], second["days_rest"]) == (0, 0, 0)
    assert snapshot == [
        (r.id, r.team_id, r.started, r.days_rest)
        for r in db.query(RecentGames).order_by(RecentGames.id)
    ]


def test_opening_night_two_games_use_last_season_rows_for_votes(db):
    # Two games on opening night, no payload teams yet: last season's rows give the votes.
    h1, a1 = game(db, date(2026, 10, 20), A, B, first=1)
    h2, a2 = game(db, date(2026, 10, 20), C, D, first=100)
    for rows, team, opp in ((h1, A, B), (a1, B, A), (h2, C, D), (a2, D, C)):
        for r in rows:
            add(db, r.player_id, date(2026, 4, 1), opp, True, team_id=team)
    fill_game_context(db)
    assert {r.team_id for r in refresh(db, *h1)} == {A}
    assert {r.team_id for r in refresh(db, *a2)} == {D}
    second = fill_game_context(db)
    assert second["team_id"] == 0


def test_started_splits_a_side_holding_a_shifted_second_game(db):
    # Side (D0, opp C, home) holds six team-A rows and six team-B rows (B's game against C
    # the night before, filed a day late). Each player's payload rows elsewhere give his team,
    # and each team gets its own five starters.
    a = [add(db, 9100 + i, D0, C, True, minutes=40 - i) for i in range(6)]
    b = [add(db, 9200 + i, D0, C, True, minutes=35 - i) for i in range(6)]
    for rows, team in ((a, A), (b, B)):
        for r in rows:
            add(db, r.player_id, D0 - timedelta(days=5), D, True, team_id=team)
    db.commit()
    fill_game_context(db)
    a, b = refresh(db, *a), refresh(db, *b)
    assert {r.team_id for r in a} == {A} and {r.team_id for r in b} == {B}
    assert [r.started for r in a] == [True] * 5 + [False]
    assert [r.started for r in b] == [True] * 5 + [False]


def test_stored_values_stay_unless_recompute(db):
    home, away = game(db, D0, A, B)  # single game that date: sides pair
    fill_game_context(db)
    home[0].team_id = D  # a wrong team stored by an earlier derivation (no api_game_id)
    home[0].started = False  # and a stale started (he is the top minutes player)
    db.commit()
    res = fill_game_context(db)
    r = refresh(db, home[0])[0]
    assert (r.team_id, r.started) == (D, False) and res["team_id"] == 0
    res = fill_game_context(db, recompute=True)
    r = refresh(db, home[0])[0]
    assert (r.team_id, r.started) == (A, True) and res["recompute"]
    assert fill_game_context(db, recompute=True)["started"] == 0


def test_payload_team_kept_even_on_recompute(db):
    home, _ = game(db, D0, A, B, team_id=D)
    fill_game_context(db, recompute=True)
    assert {r.team_id for r in refresh(db, *home)} == {D}


def _snapshot(db):
    db.expire_all()
    return [
        (r.id, r.team_id, r.started, r.days_rest)
        for r in db.query(RecentGames).order_by(RecentGames.id)
    ]


def test_alternating_windows_do_not_flip_rows(db):
    # Last season's rows only exist in the wide window; rows without an api_game_id carry
    # a stored team that the narrow window could not re-derive (the S8 oscillation).
    old = date(2026, 4, 1)
    game(db, old, A, B, first=1)
    home, away = game(db, D0, A, B, first=1)
    game(db, D0 + timedelta(days=9), A, C, first=1)
    for r in home + away:
        r.team_id = None
    db.commit()
    wide, narrow = date(2026, 4, 1), D0 + timedelta(days=5)
    fill_game_context(db, since=wide)
    first = _snapshot(db)
    for since in (narrow, wide, narrow, wide):
        res = fill_game_context(db, since=since)
        assert (res["team_id"], res["started"], res["days_rest"]) == (0, 0, 0)
        assert _snapshot(db) == first


def test_dates_scope_loads_and_writes_only_touched_range(db):
    old, _ = game(db, D0 - timedelta(days=30), A, B, first=1)
    day1, _ = game(db, D0, A, B, first=1)
    later, _ = game(db, D0 + timedelta(days=20), A, B, first=500)
    res = fill_game_context(db, dates=[D0])
    assert res["rows"] == 12 + 12  # touched date plus each player's previous row
    assert all(r.team_id is None for r in refresh(db, *old, *later))
    assert all(r.team_id == A for r in refresh(db, *day1))
    assert refresh(db, *day1)[0].days_rest == 30  # previous row fetched, bounded
    assert fill_game_context(db, dates=[])["rows"] == 0


def test_unmapped_opponent_zero_is_not_a_team(db):
    r1 = add(db, 1, D0, 0, True, api_game_id=7)
    r2 = add(db, 2, D0, A, False, api_game_id=7)
    fill_game_context(db)
    assert refresh(db, r2)[0].team_id is None
    assert refresh(db, r1)[0].team_id == A


def _mixed_game(db):
    """Team A's game where the 36-minute starter's row lacks an api_game_id but his
    teammates' rows carry one (the Brunson / Robinson case)."""
    mins = [36, 34, 32, 30, 28, 19, 12, 8]
    rows = [
        add(db, 7000 + i, D0, B, True, minutes=m, api_game_id=None if i == 0 else 777)
        for i, m in enumerate(mins)
    ]
    add(db, 7900, D0, A, False, minutes=30, api_game_id=777)
    db.commit()
    return rows


def test_mixed_null_api_game_id_rows_form_one_team_game(db):
    rows = _mixed_game(db)
    fill_game_context(db)
    got = [r.started for r in refresh(db, *rows)]
    assert got == [True] * 5 + [False] * 3  # starter true, 19-minute bench false


def test_mixed_game_idempotent_across_windows(db):
    rows = _mixed_game(db)
    fill_game_context(db)
    first = _snapshot(db)
    for since in (None, D0, D0 - timedelta(days=60), D0):
        res = fill_game_context(db, since=since)
        assert (res["team_id"], res["started"], res["days_rest"]) == (0, 0, 0)
        assert _snapshot(db) == first


def test_recompute_repairs_wrongly_filled_mixed_game(db):
    rows = _mixed_game(db)
    fill_game_context(db)
    rows[0].started = None  # what the old split-group logic left behind
    rows[5].started = True
    db.commit()
    res = fill_game_context(db, recompute=True)
    assert res["started"] == 2
    got = refresh(db, *rows)
    assert got[0].started is True and got[5].started is False
    assert fill_game_context(db, recompute=True)["started"] == 0


def test_double_header_ids_keep_games_apart_and_null_rows_stay_null(db, caplog):
    g1 = [
        add(db, 8000 + i, D0, B, True, minutes=30 - i, api_game_id=1) for i in range(6)
    ]
    g2 = [
        add(db, 8100 + i, D0, B, True, minutes=30 - i, api_game_id=2) for i in range(6)
    ]
    loose = add(db, 8200, D0, B, True, minutes=40)
    for r in g1 + g2 + [loose]:
        r.team_id = A
    db.commit()
    with caplog.at_level("WARNING"):
        fill_game_context(db)
    assert [r.started for r in refresh(db, *g1)] == [True] * 5 + [False]
    assert [r.started for r in refresh(db, *g2)] == [True] * 5 + [False]
    assert refresh(db, loose)[0].started is None
    assert "kept apart" in caplog.text
