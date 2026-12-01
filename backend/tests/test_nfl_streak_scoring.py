from datetime import date, timedelta

import pytest

from app.services.etl.nfl import streak_scoring as ss
from app.services.etl.nfl.streak_config import load_config

CFG = load_config()
TODAY = date(2026, 12, 6)


def G(
    i,
    yds=300,
    *,
    season=2026,
    snap=0.8,
    home=True,
    rest=7,
    opp="DAL",
    pos="QB",
    **stats,
):
    st = {"passing_yards": yds, "rushing_tds": 0, "receiving_tds": 0, "passing_tds": 2,
          "attempts": 30, "targets": 0, "carries": 0, **stats}  # fmt: skip
    d = TODAY - timedelta(days=(400 - i) if season == 2026 else (800 - i))
    return ss.Game(
        i, "p1", d, season, i % 18 + 1, "REG", "PHI", opp, home, rest, snap, pos, st
    )


def W(**kw):
    d = dict(season=2026, week=13, game_date=TODAY, is_home=True, days_rest=7, opponent="DAL",
             position_group="QB", defense=None, defense_tier="soft", defense_note="vs soft pass D (DAL 28th)")  # fmt: skip
    d.update(kw)
    return ss.Week(**d)


ALL = lambda g: "soft"  # every past opponent was in the same tier
NONE_ = lambda g: None


def season_games(n, hits, **kw):
    """n games this season: `hits` are over 249.5 (300 yds), the rest under (100)."""
    return [G(i, 300 if i < hits else 100, **kw) for i in range(n)]


def filt(
    games, line=249.5, side="over", w=None, market="passing_yards", tier_of=ALL, cfg=CFG
):
    return ss.score_filters(games, market, line, side, w or W(), cfg, tier_of=tier_of)


def by(fs):
    return {f["key"]: f for f in fs}


# ---- primitives
def test_stat_value_markets():
    g = G(1, rushing_tds=1, receiving_tds=1, passing_tds=3)
    assert ss.stat_value(g, "passing_yards") == 300
    assert ss.stat_value(g, "anytime_td") == 2  # passing TDs never count
    assert ss.stat_value(G(1, receiving_tds=None), "anytime_td") is None


def test_outcome_push():
    assert ss.outcome(250, 250, "over") == "push" == ss.outcome(250, 250, "under")


def test_snap_cutoff_edges():
    assert ss.is_counted(G(1, snap=0.25), CFG)
    assert not ss.is_counted(G(1, snap=0.2499), CFG)
    # 0.0 is a real value, not "missing": the attempts fallback must not rescue it
    assert not ss.is_counted(G(1, snap=0.0, attempts=40), CFG)


def test_snap_missing_fallback():
    assert not ss.is_counted(G(1, snap=None, attempts=0), CFG)
    assert ss.is_counted(G(1, snap=None, attempts=1), CFG)
    wr = dict(pos="WR", attempts=0)
    assert not ss.is_counted(G(1, snap=None, targets=0, carries=0, **wr), CFG)
    assert ss.is_counted(G(1, snap=None, targets=1, **wr), CFG)
    assert ss.is_counted(G(1, snap=None, carries=1, **wr), CFG)
    # a QB with targets but no attempts does not count (decided by the row's position)
    assert not ss.is_counted(G(1, snap=None, attempts=0, targets=2), CFG)


@pytest.mark.parametrize(
    "days,state",
    [
        (5, "short"),
        (6, "normal"),
        (8, "normal"),
        (9, "long"),
        (None, "normal"),
        (4, "short"),
    ],
)
def test_rest_buckets(days, state):
    assert ss.rest_state(days, CFG) == state


def test_season_label():
    assert ss.season_label(2026) == "2026"


# ---- pass / near / fail boundaries
def test_all_pass_qualified():
    fs = filt(season_games(20, 20))
    assert [f["key"] for f in fs] == ["l10", "position", "season", "venue", "rest"]
    assert all(f["status"] == "pass" for f in fs)
    assert ss.assign_tier(fs, CFG) == ("qualified", None)


def test_9_of_10_pass_and_8_of_10_near():
    assert by(filt(season_games(10, 9)))["l10"]["status"] == "pass"
    f = by(filt(season_games(10, 8)))["l10"]
    assert f["status"] == "near" and f["rate"] == 0.8


def test_89_97_fails_pass_but_near_and_79_is_fail():
    f = by(filt(season_games(29, 26)))["season"]  # 26/29 = .8966
    assert f["status"] == "near" and f["rate"] == 0.8966
    assert by(filt(season_games(29, 23)))["season"]["status"] == "fail"  # .793


def test_exact_floor_and_just_below():
    assert ss._status(80, 100, 5, CFG) == "near"
    assert ss._status(7999, 10000, 5, CFG) == "fail"  # 0.7999
    assert ss._status(44999, 50000, 5, CFG) == "near"  # not rounded up to .9


def test_pushes_dropped():
    gs = (
        [G(i, 300) for i in range(5)]
        + [G(5 + i, 100) for i in range(5)]
        + [G(10 + i, 250) for i in range(3)]
    )
    f = by(filt(gs, line=250))["season"]
    assert (f["hits"], f["games"]) == (5, 10) and len(f["game_ids"]) == 13


def test_uncounted_snap_games_excluded():
    gs = season_games(10, 10) + [G(50 + i, 100, snap=0.2) for i in range(5)]
    f = by(filt(gs))["season"]
    assert (f["hits"], f["games"]) == (10, 10)


def test_only_games_before_this_week():
    gs = season_games(10, 10) + [G(60, 100)]
    late = ss.Game(
        99,
        "p1",
        TODAY + timedelta(days=1),
        2026,
        14,
        "REG",
        "PHI",
        "DAL",
        True,
        7,
        0.8,
        "QB",
        {"passing_yards": 0, "attempts": 30},
    )
    f = by(filt(gs + [late]))["season"]
    assert f["games"] == 11  # the future game is ignored; the G(60) one is in the past


# ---- early season, l10 scope
def test_early_season_l10_min_8():
    f = by(filt(season_games(4, 4)))["l10"]
    assert (
        f["min_games"] == CFG.min_games["l10_early"] == 8
        and f["status"] == "low_sample"
    )
    # 4 this season + 4 last: early, so 8 games are enough for L10
    gs = season_games(4, 4) + [G(i, 300, season=2025) for i in range(4)]
    assert by(filt(gs))["l10"]["status"] == "pass"


def test_not_early_uses_full_l10_min():
    assert by(filt(season_games(5, 5)))["l10"]["min_games"] == CFG.min_games["l10"]


def test_early_season_szn_below_5_best_is_near_miss():
    # 4 this season (early) + 6 last season: L10 has 10, Szn low_sample -> near miss
    gs = season_games(4, 4) + [G(i, 300, season=2025) for i in range(6)]
    fs = filt(gs)
    assert by(fs)["season"]["status"] == "low_sample"
    assert ss.assign_tier(fs, CFG)[0] == "near_miss"
    r = ss.score_prop(gs, "passing_yards", 249.5, -110, W(), CFG, tier_of=ALL)
    assert "early_season" in r["warnings"] and r["tier"] == "near_miss"


def test_l10_incl_last_season_note():
    gs = season_games(6, 6) + [G(i, 300, season=2025) for i in range(6)]
    f = by(filt(gs))["l10"]
    assert f["note"] == "incl. last season" and f["games"] == 10
    assert by(filt(season_games(12, 12)))["l10"]["note"] is None


def test_two_shortfalls_none():
    gs = season_games(10, 7)  # season/l10/venue/rest all fail at .7
    assert ss.assign_tier(filt(gs), CFG)[0] == "none"


# ---- defense tier filter
def test_defense_filter_pool_matches_tier():
    gs = season_games(10, 10)
    tiers = {g.game_id: ("soft" if g.game_id < 4 else "tough") for g in gs}
    f = by(filt(gs, tier_of=lambda g: tiers[g.game_id]))["position"]
    assert (f["games"], f["label"], f["note"]) == (
        4,
        "Def",
        "vs soft pass D (DAL 28th)",
    )
    assert f["min_games"] == CFG.min_games["position"] and f["status"] == "pass"


def test_defense_scope_this_and_last_two_seasons():
    gs = [G(i, 300, season=s) for s in (2024, 2025, 2026) for i in range(3)] + [
        G(i, 300, season=2023) for i in range(3)
    ]
    f = by(filt(gs))["position"]
    assert f["games"] == 9  # 2023 is out of scope


def test_defense_off_when_disabled():
    import dataclasses

    cfg = dataclasses.replace(CFG, position_filter_enabled=False)
    f = by(filt(season_games(10, 10), cfg=cfg))["position"]
    assert f["status"] == "off" and f["min_games"] == 0
    assert ss.assign_tier(filt(season_games(10, 10), cfg=cfg), cfg)[0] == "qualified"


def test_no_tier_data_blocks_tier():
    fs = filt(season_games(20, 20), w=W(defense_tier=None, defense_note=None))
    f = by(fs)["position"]
    assert (
        f["status"] == "off"
        and f["min_games"] == CFG.min_games["position"]
        and f["note"] == "no tier data"
    )
    assert ss.assign_tier(fs, CFG)[0] != "qualified"


def test_unknown_past_tiers_not_counted():
    f = by(filt(season_games(10, 10), tier_of=NONE_))["position"]
    assert f["games"] == 0 and f["status"] == "low_sample"


# ---- venue / rest scope
def test_venue_scope_this_and_last_season():
    gs = (
        season_games(3, 3)
        + [G(i, 300, season=2025) for i in range(3)]
        + [G(9, 300, season=2024)]
        + [G(10, 100, home=False)]
    )
    f = by(filt(gs))["venue"]
    assert f["label"] == "Home" and f["games"] == 6
    assert by(filt(gs, w=W(is_home=False)))["venue"]["label"] == "Away"
    assert by(filt(gs, w=W(is_home=False)))["venue"]["games"] == 1


def test_neutral_past_games_count_for_neither_venue():
    gs = season_games(3, 3) + [G(10, 300, home=None), G(11, 100, home=None)]
    assert by(filt(gs))["venue"]["games"] == 3  # home pool ignores neutral games
    assert by(filt(gs, w=W(is_home=False)))["venue"]["games"] == 0


def test_neutral_this_week_venue_is_off_and_others_decide():
    fs = by(filt(season_games(10, 10), w=W(is_home=None)))
    v = fs["venue"]
    assert (v["label"], v["status"], v["min_games"], v["note"]) == (
        "Venue",
        "off",
        0,
        "neutral site",
    )
    assert ss.assign_tier(list(fs.values()), CFG)[0] == "qualified"


def test_rest_filter_buckets_and_mins():
    gs = [G(i, 300, rest=r) for i, r in enumerate([4, 5, 5, 6, 7, 8, 8, 9, 12, 12, 12])]
    assert by(filt(gs, w=W(days_rest=5)))["rest"]["games"] == 3
    f = by(filt(gs, w=W(days_rest=5)))["rest"]
    assert (
        f["label"] == "Short"
        and f["min_games"] == CFG.min_games["rest_short"]
        and f["status"] == "pass"
    )
    f = by(filt(gs, w=W(days_rest=8)))["rest"]
    assert (f["label"], f["games"], f["min_games"]) == (
        "Normal",
        4,
        CFG.min_games["rest_normal"],
    )
    assert f["status"] == "low_sample"
    f = by(filt(gs, w=W(days_rest=9)))["rest"]
    assert (f["label"], f["games"]) == ("Long", 4) and f["min_games"] == CFG.min_games[
        "rest_long"
    ]
    # unknown rest this week -> Normal
    assert by(filt(gs, w=W(days_rest=None)))["rest"]["label"] == "Normal"


def test_rest_scope_includes_two_prior_seasons():
    gs = [G(i, 300, season=s, rest=7) for s in (2024, 2025, 2026) for i in range(2)] + [
        G(0, 300, season=2023)
    ]
    assert by(filt(gs))["rest"]["games"] == 6


# ---- score_prop
def test_anytime_td_over_only_and_passing_td_ignored():
    gs = [G(i, 0, rushing_tds=1 if i % 1 == 0 else 0, passing_tds=5) for i in range(10)]
    r = ss.score_prop(gs, "anytime_td", 99, -150, W(), CFG, tier_of=ALL)
    assert r["side"] == "over" and r["tier"] == "qualified"
    assert all(f["hits"] == f["games"] for f in r["filters"] if f["games"])
    # passing TDs alone do not score
    gs2 = [G(i, 0, passing_tds=5) for i in range(10)]
    r2 = ss.score_prop(gs2, "anytime_td", 0.5, -150, W(), CFG, tier_of=ALL)
    assert r2["side"] == "over" and r2["tier"] == "none" and r2["min_rate"] == 0


def test_anytime_td_rush_plus_rec():
    gs = [G(i, 0, rushing_tds=i % 2, receiving_tds=1 - i % 2) for i in range(10)]
    assert by(filt(gs, line=0.5, market="anytime_td"))["season"]["rate"] == 1.0


def test_side_choice_under_when_better_and_tie_is_over():
    gs = season_games(12, 0)  # always under
    assert (
        ss.score_prop(gs, "passing_yards", 249.5, None, W(), CFG, tier_of=ALL)["side"]
        == "under"
    )
    gs = season_games(12, 12)
    assert (
        ss.score_prop(gs, "passing_yards", 249.5, None, W(), CFG, tier_of=ALL)["side"]
        == "over"
    )
    # 5 over / 5 under over the same games, exactly tied for both sides -> over
    gs = [G(i, 300 if i % 2 else 100) for i in range(10)]
    assert (
        ss.score_prop(gs, "passing_yards", 249.5, None, W(), CFG, tier_of=ALL)["side"]
        == "over"
    )


def test_score_prop_shape_and_edge():
    r = ss.score_prop(
        season_games(20, 20), "passing_yards", 249.5, -150, W(), CFG, tier_of=ALL
    )
    assert set(r) == {"side", "filters", "tier", "near_miss_reason", "near_miss_detail", "min_rate",
                      "implied_prob", "edge", "total_games", "rank_score", "warnings"}  # fmt: skip
    assert (
        r["tier"] == "qualified"
        and r["edge"] == pytest.approx(1 - 0.6)
        and r["warnings"] == []
    )
    assert (
        ss.score_prop(
            season_games(20, 20), "passing_yards", 249.5, None, W(), CFG, tier_of=ALL
        )["edge"]
        is None
    )


# ---- ladder
def test_ladder_yardage_offsets_skip_below_half():
    r = ss.ladder(season_games(10, 10), "passing_yards", "over", 60, CFG, 2026)
    assert [x["line"] for x in r] == [
        10,
        35,
        60,
        85,
        110,
        135,
    ]  # -75/-50 skipped? 60-75<0.5, 60-50=10
    assert r[0]["offset"] == -50 and all(x["rate"] == 1.0 for x in r[:5])


def test_ladder_anytime_td_rungs():
    gs = [G(i, 0, rushing_tds=2 if i < 3 else 1 if i < 6 else 0) for i in range(10)]
    r = ss.ladder(gs, "anytime_td", "over", 0.5, CFG, 2026)
    assert [(x["line"], x["hits"], x["games"]) for x in r] == [
        (0.5, 6, 10),
        (1.5, 3, 10),
    ]


def test_ladder_this_season_counted_only():
    gs = (
        season_games(5, 5)
        + [G(i, 300, season=2025) for i in range(5)]
        + [G(70, 300, snap=0.1)]
    )
    assert ss.ladder(gs, "passing_yards", "over", 249.5, CFG, 2026)[3]["games"] == 5
