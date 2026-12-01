import random

import pytest

from app.services.etl.nba._positions import SLOTS, assign_lineup_slots, position_slots


@pytest.mark.parametrize(
    "text,expected",
    [
        ("PG", ("PG",)),
        (" c ", ("C",)),
        ("G", ("PG", "SG")),
        ("F", ("SF", "PF")),
        ("G-F", ("SG", "SF")),
        ("F-G", ("SG", "SF")),
        ("F-C", ("PF", "C")),
        ("C-F", ("C", "PF")),
        ("SG-SF", ("SG", "SF")),
        ("pg-sg", ("PG", "SG")),
        ("Guard", ("PG", "SG")),
        ("Forward", ("SF", "PF")),
        ("Center", ("C",)),
        ("Point Guard", ("PG",)),
        ("Shooting  Guard", ("SG",)),
        ("Small Forward", ("SF",)),
        ("Power Forward", ("PF",)),
        ("X", ()),
        ("PG-PG", ()),
        ("", ()),
        (None, ()),
    ],
)
def test_position_slots(text, expected):
    assert position_slots(text) == expected


def P(pid, pos, minutes=30, ast=3, reb=5):
    return {
        "player_id": pid,
        "position": pos,
        "minutes": minutes,
        "assists": ast,
        "rebounds": reb,
    }


def test_all_exact():
    team = [P(1, "C"), P(2, "PG"), P(3, "SF"), P(4, "SG"), P(5, "PF")]
    assert assign_lineup_slots(team) == {1: "C", 2: "PG", 3: "SF", 4: "SG", 5: "PF"}


def test_all_coarse_rates_decide():
    team = [
        P(1, "G", ast=9),
        P(2, "G", ast=2),
        P(3, "F", reb=4),
        P(4, "F", reb=9),
        P(5, "C", reb=10),
    ]
    got = assign_lineup_slots(team)
    assert got == {1: "PG", 2: "SG", 3: "SF", 4: "PF", 5: "C"}


def test_mixed_exact_first():
    team = [P(1, "G", ast=9), P(2, "SG"), P(3, "F"), P(4, "PF"), P(5, "C")]
    got = assign_lineup_slots(team)
    assert got[2] == "SG" and got[1] == "PG" and got[4] == "PF" and got[3] == "SF"


def test_unknown_positions_take_leftovers():
    team = [P(1, "PG"), P(2, "SG"), P(3, "SF"), P(4, None, reb=2), P(5, "", reb=9)]
    got = assign_lineup_slots(team)
    assert got[5] == "C" and got[4] == "PF"


def test_override_wins():
    team = [P(1, "PG"), P(2, "SG"), P(3, "SF"), P(4, "PF"), P(5, "C")]
    got = assign_lineup_slots(team, {1: "C", 5: "PG", 2: "BAD"})
    assert got[1] == "C" and got[5] == "PG"
    assert len(set(got.values())) == 5


def test_duplicate_exact_more_minutes_keeps_slot():
    team = [
        P(1, "PG", minutes=20),
        P(2, "PG", minutes=35),
        P(3, "SF"),
        P(4, "PF"),
        P(5, "C"),
    ]
    got = assign_lineup_slots(team)
    assert got[2] == "PG" and got[1] == "SG"


def test_fewer_and_more_than_five():
    assert assign_lineup_slots([P(1, "C"), P(2, "PG")]) == {1: "C", 2: "PG"}
    assert assign_lineup_slots([]) == {}
    six = [P(i, "G", minutes=40 - i) for i in range(1, 7)]
    got = assign_lineup_slots(six)
    assert set(got) == {1, 2, 3, 4, 5} and set(got.values()) <= set(SLOTS)
    assert len(set(got.values())) == 5


def test_zero_minutes_and_determinism():
    team = [
        P(1, "G", minutes=0, ast=5),
        P(2, "G", minutes=None),
        P(3, "F"),
        P(4, "F"),
        P(5, "C"),
    ]
    base = assign_lineup_slots(team)
    assert len(set(base.values())) == 5
    for seed in range(10):
        shuffled = team[:]
        random.Random(seed).shuffle(shuffled)
        assert assign_lineup_slots(shuffled) == base
