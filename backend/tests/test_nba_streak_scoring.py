import random
from datetime import date, timedelta

import pytest

from app.services.etl.nba import streak_scoring as ss
from app.services.etl.nba.streak_config import load_config

CFG = load_config()
TODAY = date(2026, 12, 1)
RANK = {"qualified": 2, "near_miss": 1, "none": 0}


def G(i, pts=20, *, season=2026, minutes=30.0, home=True, rest=2, opp=1, **stats):
    st = {"points": pts, "rebounds": 5, "assists": 5, **stats}
    return ss.Game(
        i, 1000 + i, TODAY - timedelta(days=400 - i) if season == 2026 else TODAY - timedelta(days=800 - i),
        season, opp, 7, home, rest, minutes, st, True, "PG",
    )  # fmt: skip


def T(**kw):
    d = dict(game_date=TODAY, season=2026, is_home=True, days_rest=2, opponent_team_id=1,
             matchup_game_ids=None, matchup_note=None, position_all_game_ids=None,
             position_all_slot=None)  # fmt: skip
    d.update(kw)
    return ss.Tonight(**d)


def season_games(n, hits, **kw):
    """n games this season, `hits` of them over 19.5 (pts 20), rest under (pts 10)."""
    return [G(i, 20 if i < hits else 10, **kw) for i in range(n)]


def filt(games, line=19.5, side="over", t=None, pos=True):
    return ss.score_filters(
        games, "points", line, side, t or T(), CFG, position_enabled=pos
    )


def by(fs):
    return {f["key"]: f for f in fs}


def tier_of(games, t=None, pos=False, line=19.5, side="over"):
    fs = filt(games, line, side, t, pos)
    return ss.assign_tier(fs, CFG)


# ---- primitives
def test_stat_pra_and_none():
    g = G(1, 10, rebounds=4, assists=6)
    assert ss.stat_value(g, "pra") == 20
    assert ss.stat_value(G(1, 10, assists=None), "pra") is None
    assert ss.stat_value(g, "steals") is None


def test_outcome_push_and_sides():
    assert ss.outcome(20, 20, "over") == "push" == ss.outcome(20, 20, "under")
    assert ss.outcome(21, 20, "over") == "hit" and ss.outcome(21, 20, "under") == "miss"
    assert ss.outcome(19, 20, "under") == "hit"


def test_minutes_cutoff():
    assert not ss.is_counted(G(1, minutes=9.9), CFG)
    assert ss.is_counted(G(1, minutes=10.0), CFG)
    assert not ss.is_counted(G(1, minutes=None), CFG)


def test_labels_and_rest():
    assert ss.season_label(2026) == "2026-27" and ss.season_label(1999) == "1999-00"
    assert (
        ss.rest_state(1) == "b2b"
        and ss.rest_state(2) == "rested"
        and ss.rest_state(None) == "rested"
    )


# ---- filters
def test_all_pass_qualified():
    fs = by(filt(season_games(20, 20)))
    assert all(fs[k]["status"] == "pass" for k in ("l10", "season", "venue", "rest"))
    assert (
        ss.assign_tier(list(fs.values()), CFG) == ("qualified", None)
        or fs["position"]["status"] != "pass"
    )
    assert tier_of(season_games(20, 20)) == ("qualified", None)


def test_pushes_dropped_from_hits_and_games_but_kept_in_ids():
    gs = (
        [G(i, 20) for i in range(5)]
        + [G(5 + i, 10) for i in range(5)]
        + [G(10 + i, 15) for i in range(3)]
    )
    f = by(filt(gs, line=20, pos=False))["season"]
    assert (f["hits"], f["games"]) == (0, 8) and len(f["game_ids"]) == 13


def test_89_9_does_not_pass_but_26_of_29_is_near():
    # 26/29 = 0.8966 -> rounds to .8966 (<.9) near; 9/10 pass
    f = by(filt(season_games(29, 26)))["season"]
    assert f["status"] == "near" and f["rate"] == 0.8966
    assert by(filt(season_games(10, 9)))["season"]["status"] == "pass"


def test_exact_comparison_not_rounded():
    # 8999/10000-style: 899 of 1000 would round to .899 but 4dp rounding of 0.89996 would be .9
    assert ss._status(8999, 10000, 5, CFG) == "near"
    assert (
        ss._status(44999, 50000, 5, CFG) == "near"
        and ss.rank_key(0.89996, None, 1)[0] == 0.9
    )


def test_exactly_80_near_and_79_fail():
    assert by(filt(season_games(10, 8)))["season"]["status"] == "near"
    assert by(filt(season_games(29, 23)))["season"]["status"] == "fail"  # 79.3%
    assert by(filt(season_games(5, 4)))["season"]["status"] == "low_sample"  # min 10


def test_l10_8of10_reason():
    assert tier_of(season_games(10, 8)) == (
        "none",
        None,
    )  # season 8/10 also near -> two problems
    gs = [G(i, 20 if i >= 2 else 10, season=2025) for i in range(2)] + season_games(
        10, 8
    )
    # make season pass: 10 games all hit except L10 window pushes? build explicitly
    g2 = [G(i, 10, season=2025) for i in range(3)] + [G(100 + i, 20) for i in range(30)]
    # L10 = last 10 of this season -> all hit; swap two misses into the last 10
    g2[-1] = G(129, 10)
    g2[-2] = G(128, 10)
    t, r = tier_of(g2)
    assert (t, r) == ("near_miss", "l10_8of10")
    fs = filt(g2, pos=False)
    assert ss.near_miss_detail(fs, r) == "L10 8/10 (80%)"


def test_l10_rate_short_when_not_8of10():
    g = [G(i, 20) for i in range(30)]
    g[-1] = G(29, 10)  # 9/10 passes
    assert tier_of(g)[0] == "qualified"
    g[-2] = G(28, 10)
    g[-3] = G(27, 10)  # 7/10 -> fail
    assert tier_of(g)[0] == "none"


@pytest.mark.parametrize(
    "key,n,ok",
    [("rest", 2, False), ("rest", 3, True)],
)
def test_b2b_min_games(key, n, ok):
    gs = [G(i, 20, rest=2) for i in range(20)] + [
        G(100 + i, 20, rest=1) for i in range(n)
    ]
    f = by(filt(gs, t=T(days_rest=1), pos=False))["rest"]
    assert f["label"] == "B2B" and (f["status"] == "pass") is ok
    if not ok:
        assert f["status"] == "low_sample"


@pytest.mark.parametrize("n,ok", [(4, False), (5, True)])
def test_rested_min_games(n, ok):
    gs = [G(i, 20, rest=3) for i in range(n)] + [
        G(100 + i, 20, rest=1) for i in range(20)
    ]
    f = by(filt(gs, pos=False))["rest"]
    assert f["label"] == "Rested" and (f["status"] == "pass") is ok


@pytest.mark.parametrize("n,ok", [(4, False), (5, True)])
def test_venue_min_games(n, ok):
    gs = [G(i, 20, home=True) for i in range(n)] + [
        G(100 + i, 20, home=False) for i in range(20)
    ]
    f = by(filt(gs, pos=False))["venue"]
    assert f["label"] == "Home" and (f["status"] == "pass") is ok
    assert by(filt(gs, t=T(is_home=False), pos=False))["venue"]["label"] == "Away"


@pytest.mark.parametrize("n,ok", [(9, False), (10, True)])
def test_season_min_games(n, ok):
    assert (by(filt(season_games(n, n), pos=False))["season"]["status"] == "pass") is ok


def test_venue_none_excluded():
    gs = season_games(10, 10, home=None)
    assert by(filt(gs, pos=False))["venue"]["games"] == 0


def test_position_direct_and_fallback_edges():
    gs = season_games(20, 20)
    ids3 = frozenset(g.game_id for g in gs[:3])
    p = by(filt(gs, t=T(matchup_game_ids=ids3, matchup_note="vs J. Brunson")))[
        "position"
    ]
    assert p["status"] == "pass" and p["games"] == 3 and p["note"] == "vs J. Brunson"
    ids2 = frozenset(g.game_id for g in gs[:2])
    p = by(filt(gs, t=T(matchup_game_ids=ids2)))["position"]
    assert p["status"] == "fallback" and p["note"] == "vs team" and p["games"] == 20


def test_position_fallback_unknown_starter_and_no_data():
    gs = season_games(12, 12)
    p = by(filt(gs, t=T(matchup_game_ids=None)))["position"]
    assert p["status"] == "fallback"
    p = by(filt(gs, t=T(opponent_team_id=99)))["position"]
    assert p["status"] == "off" and p["min_games"] == 3


def test_position_fallback_spans_three_seasons():
    gs = [G(i, 20, season=2024) for i in range(2)] + [G(10 + i, 20) for i in range(15)]
    gs[0] = G(0, 20, season=2023)  # outside window
    p = by(filt(gs, t=T()))["position"]
    assert p["games"] == 16


def test_vs_team_window_follows_history_seasons_config():
    from dataclasses import replace

    gs = [G(0, 20, season=2023)] + [G(10 + i, 20) for i in range(15)]
    two = replace(CFG, history_seasons=2)
    four = replace(CFG, history_seasons=4)
    run = lambda c: by(
        ss.score_filters(gs, "points", 19.5, "over", T(), c, position_enabled=True)
    )["position"]["games"]
    assert run(two) == 15 and run(CFG) == 15 and run(four) == 16


def test_fallback_qualifies_only_as_near_miss():
    gs = season_games(20, 20)
    t, r = tier_of(gs, pos=True)
    assert (t, r) == ("near_miss", "team_fallback")
    assert ss.near_miss_detail(filt(gs), r) == "Pos vs team 20/20 (100%)"


def test_fallback_below_bar_is_none():
    gs = season_games(20, 20)
    gs = [G(i, 10 if i % 4 == 0 else 20, opp=1) for i in range(20)] + []
    # 75% vs team overall -> position fallback fails; other filters fail too
    assert tier_of(gs, pos=True)[0] == "none"


def test_fallback_plus_other_shortfall_none():
    gs = season_games(20, 20)
    gs[0] = G(0, 10)
    gs[5] = G(5, 10)  # season 18/20 = 90% pass...
    gs += [
        G(100 + i, 20, home=False) for i in range(4)
    ]  # away count 4 -> irrelevant to tonight home
    gs2 = [G(i, 20, rest=1) for i in range(2)] + season_games(18, 18)  # rested ok
    fs = filt(
        gs2, t=T(days_rest=1)
    )  # b2b 2 games -> low_sample but rate 100% -> problem
    assert ss.assign_tier(fs, CFG)[0] == "none"  # fallback + low_sample


def test_low_sample_above_bar_is_near_miss_and_below_bar_none():
    gs = [G(i, 20, rest=2) for i in range(20)] + [
        G(100 + i, 20, rest=1) for i in range(2)
    ]
    t, r = tier_of(gs, t=T(days_rest=1))
    assert (t, r) == ("near_miss", "low_sample")
    assert (
        ss.near_miss_detail(filt(gs, t=T(days_rest=1), pos=False), r)
        == "B2B 2/2 (100%)"
    )
    gs = [G(i, 20, rest=2) for i in range(20)] + [
        G(100, 20, rest=1),
        G(101, 10, rest=1),
    ]
    assert tier_of(gs, t=T(days_rest=1))[0] == "none"


def test_two_shortfalls_none():
    gs = season_games(10, 8)
    assert tier_of(gs)[0] == "none"


def test_early_season_near_miss_at_best():
    gs = [G(i, 20, season=2025) for i in range(10)] + season_games(6, 6)
    fs = by(filt(gs, pos=False))
    assert fs["season"]["status"] == "low_sample"
    assert fs["l10"]["min_games"] == 8 and fs["l10"]["note"] == "incl. last season"
    assert fs["l10"]["games"] == 10
    assert ss.assign_tier(list(fs.values()), CFG) == ("near_miss", "low_sample")


def test_late_season_l10_note_absent():
    f = by(filt(season_games(20, 20), pos=False))["l10"]
    assert f["note"] is None and f["min_games"] == 10


def test_position_disabled_four_filters():
    gs = season_games(20, 20)
    fs = filt(gs, pos=False)
    p = by(fs)["position"]
    assert (
        p["status"] == "off"
        and p["games"] == 0
        and p["rate"] is None
        and p["note"] is None
    )
    assert ss.assign_tier(fs, CFG) == ("qualified", None)
    gs = season_games(10, 8)  # near on season + l10
    assert ss.assign_tier(filt(gs, pos=False), CFG)[0] == "none"
    gs = [G(i, 20) for i in range(30)]
    gs[-1] = G(29, 10)
    gs[-12] = G(18, 10)  # season 28/30 pass; l10 9/10 pass
    gs[-2] = G(28, 10)  # l10 8/10 near -> single problem
    assert ss.assign_tier(filt(gs, pos=False), CFG) == ("near_miss", "l10_8of10")


def test_minutes_filter_excludes_games():
    gs = season_games(10, 10) + [G(50 + i, 0, minutes=9.9) for i in range(5)]
    assert by(filt(gs, pos=False))["season"]["games"] == 10


def test_future_games_ignored():
    gs = season_games(10, 10)
    gs.append(
        ss.Game(
            999,
            None,
            TODAY + timedelta(days=1),
            2026,
            1,
            7,
            True,
            2,
            30,
            {"points": 0},
            True,
            "PG",
        )
    )
    assert by(filt(gs, pos=False))["season"]["games"] == 10


def test_position_all_info():
    gs = season_games(12, 12)
    ids = frozenset(g.game_id for g in gs[:4])
    f = by(filt(gs, t=T(position_all_game_ids=ids, position_all_slot="PG")))[
        "position_all"
    ]
    assert (
        f["status"] == "info"
        and f["label"] == "vs PG"
        and f["games"] == 4
        and f["min_games"] == 0
    )
    assert f["note"] == "all opposing starting PGs this season"
    assert by(filt(gs, t=T(position_all_slot="PG")))["position_all"]["status"] == "off"


def test_filter_order_and_shape():
    fs = filt(season_games(12, 12))
    assert [f["key"] for f in fs] == [
        "l10",
        "position",
        "season",
        "venue",
        "rest",
        "position_all",
    ]
    assert set(fs[0]) == {
        "key",
        "label",
        "hits",
        "games",
        "rate",
        "min_games",
        "status",
        "note",
        "game_ids",
    }


# ---- score_prop
def test_score_prop_over_under_pick_and_tie():
    gs = season_games(20, 20)
    r = ss.score_prop(gs, "points", 19.5, -110, T(), CFG)
    assert r["side"] == "over" and r["tier"] in ("qualified", "near_miss")
    gs = season_games(20, 0)
    r = ss.score_prop(gs, "points", 19.5, -110, T(), CFG)
    assert r["side"] == "under"
    r = ss.score_prop([], "points", 19.5, None, T(), CFG)  # tie everywhere -> over
    assert r["side"] == "over" and r["edge"] is None and r["implied_prob"] is None
    assert r["tier"] == "none" and r["warnings"] == ["early_season"]


def test_score_prop_numbers():
    gs = season_games(20, 20)
    r = ss.score_prop(gs, "points", 19.5, -110, T(), CFG)
    assert r["implied_prob"] == 0.5238 and r["min_rate"] == 1.0
    assert r["edge"] == pytest.approx(1.0 - 0.5238)
    assert r["total_games"] == sum(
        f["games"] for f in r["filters"] if f["key"] != "position_all"
    )
    assert r["rank_score"] == ss.rank_score(r["min_rate"], r["edge"], r["total_games"])
    assert (
        r["warnings"] == [] and r["near_miss_detail"] is not None
    )  # fallback near_miss


def test_score_prop_pra_and_none_stat():
    gs = [G(i, 10, rebounds=5, assists=6) for i in range(20)]
    assert ss.score_prop(gs, "pra", 20.5, -110, T(), CFG)["min_rate"] == 1.0
    gs = [G(i, 10, assists=None) for i in range(20)]
    assert ss.score_prop(gs, "pra", 20.5, -110, T(), CFG)["tier"] == "none"


def test_ladder():
    gs = season_games(10, 6)
    lad = ss.ladder(gs, "points", "over", 19.5, CFG, 2026)
    assert [r["offset"] for r in lad] == [-3, -2, -1, 0, 1, 2, 3]
    r0 = lad[3]
    assert (r0["line"], r0["hits"], r0["games"], r0["rate"]) == (19.5, 6, 10, 0.6)
    assert lad[-1]["line"] == 22.5 and lad[-1]["hits"] == 0


# ---- property / ranking
def _derive(key, hits, games, kind):
    mn = {"l10": 10, "position": 3, "season": 10, "venue": 5, "rest": 5}[key]
    st = (
        "fallback"
        if (kind == "fallback" and key == "position")
        else ss._status(hits, games, mn, CFG)
    )
    return {"key": key, "label": key, "hits": hits, "games": games, "rate": ss._rate(hits, games),
            "min_games": mn, "status": st, "note": None, "game_ids": []}  # fmt: skip


def test_decreasing_hits_never_improves_tier():
    rng = random.Random(1234)
    keys = ["l10", "position", "season", "venue", "rest"]
    for _ in range(2000):
        spec = []
        for k in keys:
            n = rng.choice([0, 2, 3, 4, 5, 8, 9, 10, 11, 20, 30])
            spec.append(
                [k, rng.randint(0, n), n, "fallback" if rng.random() < 0.3 else "n"]
            )
        before = ss.assign_tier([_derive(*s) for s in spec], CFG)[0]
        i = rng.randrange(5)
        if spec[i][1] == 0:
            continue
        spec[i][1] -= 1
        after = ss.assign_tier([_derive(*s) for s in spec], CFG)[0]
        assert RANK[after] <= RANK[before], (spec, before, after)


def test_rank_score_matches_rank_key_order():
    rng = random.Random(99)
    triples = []
    for _ in range(2000):
        edge = (
            None
            if rng.random() < 0.2
            else rng.choice([rng.uniform(-1, 1), 0.1234, 0.12341])
        )
        triples.append(
            (
                rng.choice([rng.random(), 0.9, 0.8, 1.0, 0.89996]),
                edge,
                rng.randint(0, 200),
            )
        )
    by_key = sorted(triples, key=lambda t: ss.rank_key(*t), reverse=True)
    by_score = sorted(triples, key=lambda t: ss.rank_score(*t), reverse=True)
    assert [ss.rank_key(*t) for t in by_key] == [ss.rank_key(*t) for t in by_score]
    assert all(isinstance(ss.rank_score(*t), int) for t in triples[:50])


def test_near_miss_detail_rounding_and_none():
    f = lambda h, n: [{"key": "season", "label": "Szn", "hits": h, "games": n, "rate": h / n,  # noqa: E731
                       "min_games": 10, "status": "low_sample", "note": None, "game_ids": []}]  # fmt: skip
    assert ss.near_miss_detail(f(8, 9), "low_sample") == "Szn 8/9 (89%)"
    assert ss.near_miss_detail(f(7, 8), "low_sample") == "Szn 7/8 (88%)"
    assert ss.near_miss_detail(f(8, 9), None) is None


def test_contract_labels_and_unknown_rest_counts_as_rested():
    from datetime import date as _d

    from app.services.etl.nba.streak_config import load_config
    from app.services.etl.nba.streak_scoring import Game, Tonight, score_filters

    cfg = load_config()
    games = [
        Game(i, None, _d(2026, 11, i), 2026, 1, 2, True, None if i == 1 else 2,
             30.0, {"points": 30.0}, True, None)
        for i in range(1, 7)
    ]  # fmt: skip
    t = Tonight(_d(2026, 11, 20), 2026, True, 3, 1, None, None, None, None)
    fs = {
        f["key"]: f
        for f in score_filters(
            games, "points", 20.5, "over", t, cfg, position_enabled=True
        )
    }
    assert fs["season"]["label"] == "Szn"
    assert fs["rest"]["label"] == "Rested" and fs["rest"]["games"] == 6


def test_near_miss_detail_never_shows_a_passing_percentage():
    # 26/29 = 89.66% is a near miss; rounding to "90%" would read as a pass
    gs = [G(i, 10, home=False, rest=1) if i < 3 else G(i, 20) for i in range(29)]
    fs = filt(gs, pos=False)
    assert by(fs)["season"]["status"] == "near"
    assert ss.assign_tier(fs, CFG) == ("near_miss", "rate_short")
    assert ss.near_miss_detail(fs, "rate_short", CFG) == "Szn 26/29 (89%)"
    # a score_prop near miss carries the same text
    res = ss.score_prop(gs, "points", 19.5, -150, T(), CFG)
    assert "(90%)" not in (res["near_miss_detail"] or "")


def test_ladder_never_emits_a_line_below_half():
    lad = ss.ladder(season_games(10, 6), "points", "over", 2.5, CFG, 2026)
    assert [r["line"] for r in lad] == [0.5, 1.5, 2.5, 3.5, 4.5, 5.5]
