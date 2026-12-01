from datetime import date

import pytest

from app.services.etl.nfl import defense_tiers as dt
from app.services.etl.nfl.streak_config import load_config

CFG = load_config()
TEAMS = [f"T{i:02d}" for i in range(1, 33)]
_id = iter(range(1, 10**6))


def R(season, week, opp, pos="QB", team="OFF", **stats):
    base = dict(passing_yards=0, receiving_yards=0, rushing_tds=0, receiving_tds=0)
    return {"id": next(_id), "player_id": f"{pos}-{team}", "game_date": date(season, 9, 1),
            "season": season, "week": week, "season_type": "REG", "team": team, "opponent": opp,
            "is_home": True, "days_rest": 7, "offense_pct": 0.9, "position": pos, **base, **stats}  # fmt: skip


def pass_rows(season, weeks=(1, 2, 3, 4, 5, 6)):
    """T01 allows the least (101), T32 the most (132) passing yards, every week."""
    return [
        R(season, w, t, passing_yards=100 + i)
        for i, t in enumerate(TEAMS, 1)
        for w in weeks
    ]


def test_thirds_11_10_11_on_32_teams():
    t = dt.build_tiers(pass_rows(2025), CFG, ["passing_yards"])[
        (2025, None, "passing_yards", None)
    ]
    tiers = [t[x][2] for x in TEAMS]
    assert (
        tiers.count("tough") == 11
        and tiers.count("average") == 10
        and tiers.count("soft") == 11
    )
    assert (
        t["T01"] == (1, 101.0, "tough")
        and t["T11"][2] == "tough"
        and t["T12"][2] == "average"
    )
    assert t["T21"][2] == "average" and t["T22"][2] == "soft" and t["T32"][0] == 32


def test_ties_break_by_team_abbreviation_deterministically():
    rows = [R(2025, 1, t, passing_yards=200) for t in reversed(TEAMS)]
    t = dt.build_tiers(rows, CFG, ["passing_yards"])[
        (2025, None, "passing_yards", None)
    ]
    assert [t[x][0] for x in TEAMS] == list(range(1, 33))
    assert dt.build_tiers(
        list(reversed(rows)), CFG, ["passing_yards"]
    ) == dt.build_tiers(rows, CFG, ["passing_yards"])


def test_fewer_teams_scale_proportionally():
    rows = [R(2025, 1, t, passing_yards=i) for i, t in enumerate(TEAMS[:16], 1)]
    t = dt.build_tiers(rows, CFG, ["passing_yards"])[
        (2025, None, "passing_yards", None)
    ]
    tiers = [t[x][2] for x in TEAMS[:16]]
    assert (tiers.count("tough"), tiers.count("average"), tiers.count("soft")) == (
        6,
        5,
        5,
    )  # (16*11+16)//32 = 6


def test_value_is_per_game_defense_played():
    rows = [
        R(2025, 1, "A", passing_yards=300),
        R(2025, 2, "A", passing_yards=100),
        R(2025, 1, "B", passing_yards=250),
    ]
    t = dt.build_tiers(rows, CFG, ["passing_yards"])[
        (2025, None, "passing_yards", None)
    ]
    assert t["A"][1] == 200 and t["B"][1] == 250 and t["A"][0] == 1


def test_week5_rule_uses_last_season_before_week_5():
    tiers = dt.build_tiers(
        pass_rows(2025) + pass_rows(2026, weeks=(1, 2, 3, 4, 5)), CFG, ["passing_yards"]
    )
    r4 = dt.tier_for(tiers, 2026, 4, "passing_yards", None, "T01", CFG)
    assert r4[2] == "tough" and r4[3] == "2025 season"
    r5 = dt.tier_for(tiers, 2026, 5, "passing_yards", None, "T01", CFG)
    assert r5[3] == "2026 to date" and r5[0] == 1
    assert dt.tier_for(tiers, 2026, 5, "passing_yards", None, "ZZZ", CFG) is None
    assert dt.tier_for({}, 2026, 4, "passing_yards", None, "T01", CFG) is None


def test_to_date_excludes_the_week_itself():
    rows = pass_rows(2026, weeks=(1, 2, 3, 4)) + [R(2026, 5, "T01", passing_yards=900)]
    tiers = dt.build_tiers(
        rows + [R(2026, 5, t, passing_yards=100) for t in TEAMS[1:]],
        CFG,
        ["passing_yards"],
    )
    # going into week 5, T01's 900-yard week 5 is not in its to-date value
    assert dt.tier_for(tiers, 2026, 5, "passing_yards", None, "T01", CFG)[1] == 101


def test_point_in_time_later_game_never_changes_earlier_classification():
    base = pass_rows(2026, weeks=range(1, 10))
    t0 = dt.build_tiers(base, CFG, ["passing_yards"])
    late = [R(2026, 10, "T01", passing_yards=999)] + [
        R(2026, 10, t, passing_yards=50) for t in TEAMS[1:]
    ]
    t1 = dt.build_tiers(base + late, CFG, ["passing_yards"])
    for w in range(2, 11):
        for team in TEAMS:
            assert t0.get((2026, w, "passing_yards", None), {}).get(team) == t1[
                (2026, w, "passing_yards", None)
            ].get(team)
    # ...while the table after week 10 does see it
    assert t1[(2026, 11, "passing_yards", None)]["T01"][2] != "tough"


def test_receiving_split_by_group():
    rows = []
    for i, t in enumerate(TEAMS, 1):
        rows += [R(2025, 1, t, "WR", receiving_yards=100 + i), R(2025, 1, t, "TE", receiving_yards=200 - i),
                 R(2025, 1, t, "QB", receiving_yards=500)]  # fmt: skip
    tiers = dt.build_tiers(rows, CFG, ["receiving_yards"])
    wr = tiers[(2025, None, "receiving_yards", "WR")]
    te = tiers[(2025, None, "receiving_yards", "TE")]
    assert wr["T01"][0] == 1 and te["T32"][0] == 1  # opposite orders
    assert wr["T01"][1] == 101


def test_anytime_td_counts_rush_plus_receiving_only():
    rows = [R(2025, 1, "A", "RB", rushing_tds=1, receiving_tds=1), R(2025, 1, "B", "RB", rushing_tds=0),
            R(2025, 1, "A", "QB", rushing_tds=0)]  # fmt: skip
    t = dt.build_tiers(rows, CFG, ["anytime_td"])[(2025, None, "anytime_td", "RB")]
    assert t["A"][1] == 2 and t["B"][1] == 0 and t["B"][0] == 1


def test_traded_player_uses_group_of_each_game():
    """A TE in 2025 and a WR in 2026: each game is classified in its own group's table."""
    rows = []
    for s in (2025, 2026):
        for i, t in enumerate(TEAMS, 1):
            for w in range(1, 9):
                rows.append(
                    R(s, w, t, "TE", receiving_yards=200 - i)
                )  # TE: T32 toughest
                rows.append(
                    R(s, w, t, "WR", receiving_yards=100 + i)
                )  # WR: T01 toughest
    tiers = dt.build_tiers(rows, CFG, ["receiving_yards"])
    from app.services.etl.nfl.streak_scoring import Game

    g25 = Game.from_row(R(2025, 7, "T01", "TE"))
    g26 = Game.from_row(R(2026, 7, "T01", "WR"))
    group = lambda g: dt.position_group(g.position)
    tier25 = dt.tier_for(
        tiers, g25.season, g25.week, "receiving_yards", group(g25), g25.opponent, CFG
    )
    tier26 = dt.tier_for(
        tiers, g26.season, g26.week, "receiving_yards", group(g26), g26.opponent, CFG
    )
    assert (
        tier25[2] == "soft" and tier26[2] == "tough"
    )  # same opponent, different table


def test_passing_ignores_group_argument():
    tiers = dt.build_tiers(pass_rows(2025), CFG, ["passing_yards"])
    assert dt.tier_for(tiers, 2026, 1, "passing_yards", "QB", "T01", CFG)[2] == "tough"


@pytest.mark.parametrize(
    "market,group,expected",
    [
        ("passing_yards", None, "vs soft pass D (CAR 28th)"),
        ("receiving_yards", "WR", "vs soft D vs WRs (CAR 28th)"),
        ("anytime_td", "RB", "vs soft TD D vs RBs (CAR 28th)"),
    ],
)
def test_defense_note(market, group, expected):
    assert dt.defense_note(market, group, "CAR", "soft", 28) == expected
    assert (
        dt.defense_note(market, group, "CAR", "soft", 28, True)
        == expected + " · tier from last season"
    )


def test_ordinals():
    assert [dt._ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 32)] == [
        "1st",
        "2nd",
        "3rd",
        "4th",
        "11th",
        "12th",
        "13th",
        "21st",
        "22nd",
        "32nd",
    ]


def test_defense_object():
    d = dt.defense_object(
        "passing_yards", None, "PHI", "soft", 28, 32, 251.34, "2026 to date"
    )
    assert d == {"abbr": "PHI", "tier": "soft", "rank": 28, "of": 32, "stat_label": "pass yds allowed/g",
                 "value": 251.3, "basis": "2026 to date"}  # fmt: skip
    assert (
        dt.defense_object(
            "receiving_yards", "TE", "PHI", "tough", 3, 32, 40, "2025 season"
        )["stat_label"]
        == "rec yds allowed to TE/g"
    )


def test_week_beyond_newest_cut_falls_back_to_newest_cut_not_a_later_one():
    # history through week 6 only; asking for week 7 (cut 7 exists) and 9 (beyond) both
    # mean "season to date with every game loaded" = the newest cut, never None
    tiers = dt.build_tiers(pass_rows(2026, weeks=range(1, 7)), CFG, ["passing_yards"])
    newest = tiers[(2026, 7, "passing_yards", None)]["T01"]
    for wk in (7, 9, 12):
        r = dt.tier_for(tiers, 2026, wk, "passing_yards", None, "T01", CFG)
        assert r == (*newest, "2026 to date")
    # an earlier week still uses its own cut (never a newer one)
    assert dt.tier_for(tiers, 2026, 5, "passing_yards", None, "T01", CFG)[0] == 1
    # no current-season data at all -> still None
    assert dt.tier_for(tiers, 2027, 9, "passing_yards", None, "T01", CFG) is None


def _td_rank(pos, rows_by_team):
    rows = [R(2025, 1, t, pos, rushing_tds=0, **st) for t, st in rows_by_team.items()]
    return dt.build_tiers(rows, CFG, ["anytime_td"])[(2025, None, "anytime_td", pos)]


def test_anytime_td_ties_break_by_group_yards_then_abbreviation():
    # Every defense allowed 0 TDs; the tie-break is yards allowed to that group.
    wr = _td_rank("WR", {"AAA": dict(receiving_yards=300), "ZZZ": dict(receiving_yards=100),
                         "MMM": dict(receiving_yards=100)})  # fmt: skip
    assert [wr[t][0] for t in ("MMM", "ZZZ", "AAA")] == [1, 2, 3]  # yards, then abbr
    rb = _td_rank("RB", {"AAA": dict(rushing_yards=50, receiving_yards=50),
                         "BBB": dict(rushing_yards=10, receiving_yards=20)})  # fmt: skip
    assert rb["BBB"][0] == 1  # RB counts rushing + receiving
    qb = _td_rank("QB", {"AAA": dict(rushing_yards=30, receiving_yards=0),
                         "BBB": dict(rushing_yards=5, receiving_yards=999)})  # fmt: skip
    assert qb["BBB"][0] == 1  # QB counts rushing only


def test_td_tiebreak_never_overrides_fewer_tds():
    rows = [R(2025, 1, "AAA", "WR", receiving_tds=1, receiving_yards=0),
            R(2025, 1, "BBB", "WR", receiving_tds=0, receiving_yards=900)]  # fmt: skip
    t = dt.build_tiers(rows, CFG, ["anytime_td"])[(2025, None, "anytime_td", "WR")]
    assert t["BBB"][0] == 1 and t["BBB"][1] == 0
