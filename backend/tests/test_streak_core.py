"""Direct tests of the sport-neutral streak core (a neutral game type, no NBA/NFL code)."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from types import SimpleNamespace as NS

from app.services.streaks import api_common as ac
from app.services.streaks import core, lines, publish

CFG = NS(pass_bar=0.9, near_floor=0.8)


@dataclass(frozen=True)
class G:
    game_id: int
    game_date: date
    season: int
    stat: float


def games(vals):
    return [
        G(i, date(2025, 1, 1) + timedelta(days=i), 2025, v) for i, v in enumerate(vals)
    ]


def val(g):
    return g.stat


def test_outcome_status_and_filter():
    assert [core.outcome(v, 5, "over") for v in (6, 5, 4)] == ["hit", "push", "miss"]
    assert core.filter_status(9, 10, 5, CFG) == "pass"
    assert core.filter_status(8, 10, 5, CFG) == "near"
    assert core.filter_status(7, 10, 5, CFG) == "fail"
    assert core.filter_status(4, 4, 5, CFG) == "low_sample"
    f = core.build_filter("k", "K", games([6, 5, 6, 4]), val, 5, "over", 2, CFG)
    assert (f["hits"], f["games"], f["game_ids"]) == (
        2,
        3,
        [0, 1, 2, 3],
    )  # push counted out


def test_last_window_includes_pushes_in_range():
    gs = games([6, 6, 5, 6, 6])  # the push (id 2) sits inside a window of 3
    pool, picked = core.last_window_pool(gs, val, 5, "over", 3)
    assert [g.game_id for g in picked] == [4, 3, 1]
    assert [g.game_id for g in pool] == [1, 2, 3, 4]


def test_tier_and_detail():
    ok = lambda k: core.build_filter(k, k, games([6] * 10), val, 5, "over", 5, CFG)
    near = core.build_filter(
        "l10", "L10", games([6] * 8 + [4, 4]), val, 5, "over", 5, CFG
    )
    assert core.assign_tier([ok("a"), ok("b")], CFG) == ("qualified", None)
    tier, reason = core.assign_tier([near, ok("b")], CFG)
    assert (tier, reason) == ("near_miss", "l10_8of10")
    assert core.near_miss_detail([near, ok("b")], reason, CFG) == "L10 8/10 (80%)"
    assert core.assign_tier([near, near], CFG) == ("none", None)


def test_side_edge_rank_ladder():
    assert core.choose_side((0.9, 0.8), (0.9, 0.8)) == "over"  # tie -> over
    assert core.choose_side((0.9, 0.7), (0.9, 0.8)) == "under"
    assert core.price_edge(0.9, None) == (None, None)
    imp, edge = core.price_edge(0.9, -110)
    assert imp == 0.5238 and round(edge, 4) == 0.3762
    assert core.rank_score(0.9, 0.1, 30) > core.rank_score(0.9, 0.1, 20)
    rungs = core.ladder_rungs([3, 4, 5], [(-3, 2.5 - 3), (0, 3.5)], "over")
    assert [r["line"] for r in rungs] == [3.5] and rungs[0]["hits"] == 2
    assert "game_ids" not in core.slim([{"key": "a", "game_ids": [1]}])[0]


def q(book, line, over, under):
    return NS(book=book, line=line, over_price=over, under_price=under)


def test_lines():
    obs = [
        q("fanduel", 20.5, -110, -110),
        q("dk", 22.5, -110, -110),
        q("x", None, 1, 1),
    ]
    assert lines.line_of_record(obs, "fanduel")[0] == 20.5
    assert lines.line_of_record([q("dk", 22.5, -110, -110)], "fanduel") == (22.5, None)
    assert lines.line_of_record([q("x", None, 1, 1)], "fanduel") == (None, None)
    assert lines.current_price(obs, 20.5, "fanduel", "under") == -110
    assert lines.book_of_record(obs, 20.5, obs[0], "over") == ("fanduel", -110)


NOW = datetime(2026, 1, 1, 18)


def pick(**kw):
    d = dict(
        player_id=1,
        market="m",
        side="over",
        line=20.5,
        book="b",
        tier="qualified",
        commence_time=NOW + timedelta(hours=3),
        warnings=[],
        filters=[],
        withdrawn_reason=None,
    )
    return NS(**{**d, **kw})


def run(cur, line_now, *, gone=False, stale=(), p=None, offered=None):
    key = (1, "m")
    cols = [
        "player_id",
        "market",
        "side",
        "line",
        "book",
        "tier",
        "warnings",
        "filters",
        "withdrawn_reason",
        "commence_time",
    ]
    now_rows = {} if cur is None else {key: cur}
    out = publish.carry_published(
        {key: p or pick()},
        now_rows,
        cols=cols,
        now_naive=NOW,
        run_at=NOW,
        # offered=True: the prop is on the board with no line (anytime TD), so key present, value None
        lines_now={key: line_now} if (offered or line_now is not None) else {},
        current_price=lambda k, p: -105,
        gone=lambda p: gone,
        stale_ids=set(stale),
    )
    return out, now_rows


def now_row(**kw):
    return {
        **dict(side="over", line=20.5, tier="qualified", warnings=[], filters=[]),
        **kw,
    }


def reason(*a, **k):
    (carried, sticky, _), _ = run(*a, **k)
    assert not sticky
    return carried[0]["withdrawn_reason"]


def test_withdraw_reason_precedence():
    assert (
        reason(now_row(tier="none"), 20.5, gone=True, stale=[1]) == "ruled_out"
    )  # beats all
    assert reason(None, None, stale=[1]) == "no_line"
    assert reason(None, 20.5, stale=[1]) == "stale_history"
    assert (
        reason(now_row(side="under"), 21.5) == "no_longer_qualifies"
    )  # flipped beats moved
    assert reason(now_row(tier="none", line=21.5), 21.5) == "line_moved"
    assert reason(now_row(tier="none"), 20.5) == "no_longer_qualifies"


def test_sticky_and_final_rows():
    (carried, sticky, replaced), now = run(now_row(), 20.5)
    assert not carried and replaced == {(1, "m")} and sticky[0]["current_price"] == -105
    assert sticky[0]["withdrawn_reason"] is None
    assert len(publish.final_rows(carried, sticky, now, replaced)) == 1
    # a shown re-score at a new line keeps the published row AND the re-score (tier none)
    (carried, sticky, replaced), now = run(
        now_row(line=21.5, filters=[{"game_ids": [1]}]), 21.5
    )
    assert not replaced and now[(1, "m")]["tier"] == "none"
    assert "game_ids" not in now[(1, "m")]["filters"][0]
    # started games are dropped
    (carried, sticky, _), _ = run(now_row(), 20.5, p=pick(commence_time=NOW))
    assert not carried and not sticky


def test_api_common():
    rows = [
        NS(
            tier="qualified",
            withdrawn_reason=None,
            rank_score=s,
            player_id=i,
            market="m",
        )
        for i, s in enumerate((5, 9))
    ]
    rows.append(
        NS(
            tier="near_miss",
            withdrawn_reason="no_line",
            rank_score=1,
            player_id=7,
            market="m",
        )
    )
    ranked = [
        (r.player_id, k) for r, k in ac.order_and_rank(rows, ("qualified", "near_miss"))
    ]
    assert ranked == [(1, 1), (0, 2), (7, None)]
    es = [
        NS(result="hit", price=100, line_clv=1.0),
        NS(result="miss", price=100, line_clv=None),
        NS(result="push", price=None, line_clv=None),
    ]
    t = ac.tally(es, True)
    assert (t["hits"], t["misses"], t["pushes"], t["units"], t["avg_line_clv"]) == (
        1,
        1,
        1,
        0.0,
        1.0,
    )
    assert (
        ac.first_published(
            [NS(k=1, v="a"), NS(k=1, v="b"), NS(k=2, v="c")], lambda r: r.k
        )[0].v
        == "a"
    )
    assert ac.num(31.0) == 31 and ac.num(31.54) == 31.5 and ac.r3(None) is None


def test_cached_and_ladder_prices():
    import threading

    store, calls = {}, []
    for _ in range(2):
        ac.cached(store, threading.Lock(), "k", lambda: calls.append(1) or {}, 60, 4)
    assert calls == [1]
    rows = [q("b", 20.5, -120, 100), q("c", 20.5, -105, 100), q("c", 21.5, 110, -130)]
    got = ac.ladder_prices(rows, "b", "over")
    assert got[20.5] == (-120, "b") and got[21.5] == (110, "c")


def test_lineless_prop_is_not_no_line():
    """Anytime-TD style: line None on both sides. On the board -> not "no_line"; off it -> "no_line"."""
    p = pick(line=None)
    lineless = now_row(tier="none", line=None)
    (c, _, _), _ = run(lineless, None, p=p, offered=True)
    assert c[0]["withdrawn_reason"] == "no_longer_qualifies"
    (c, _, _), _ = run(None, None, p=p)
    assert c[0]["withdrawn_reason"] == "no_line"
    # still qualifying -> sticky, and the identical row is not duplicated
    (c, s, rep), _ = run(now_row(line=None), None, p=p, offered=True)
    assert not c and len(s) == 1 and rep == {(1, "m")}


def test_none_rows_order_by_passes_then_near_then_history_then_score():
    def r(pid, st, tg, score):
        return NS(
            filters=[{"status": x} for x in st],
            total_games=tg,
            rank_score=score,
            player_id=pid,
            market="m",
        )

    rows = [
        r(1, ["pass", "pass"], 2, 99),  # 2-for-2 rookie: all pass, tiny history
        r(2, ["pass", "pass", "pass"], 40, 10),  # most passes first
        r(3, ["pass", "pass"], 30, 5),  # same passes as 1, longer history
        r(4, ["pass", "near"], 30, 50),
        r(5, ["pass", "fail"], 30, 50),
        r(6, ["pass", "pass"], 30, 7),  # ties 3 on all but rank_score
    ]
    assert [x.player_id for x in sorted(rows, key=ac.none_sort_key)] == [
        2,
        6,
        3,
        1,
        4,
        5,
    ]


def test_newest_unshown_keeps_latest_row_and_skips_published():
    a, b, c = (NS(player_id=i, market="m") for i in (1, 1, 2))
    assert ac.newest_unshown([a, b, c], have=set()) == [b, c]
    assert ac.newest_unshown([a, b, c], have={(2, "m")}) == [b]


def test_prune_unshown_deletes_only_props_rescored_this_run():
    from datetime import datetime as dt
    from sqlalchemy import Column, DateTime, Integer, String, create_engine
    from sqlalchemy.orm import declarative_base, sessionmaker

    B = declarative_base()

    class P(B):
        __tablename__ = "p"
        id = Column(Integer, primary_key=True)
        d = Column(Integer)
        player_id = Column(Integer)
        market = Column(String)
        tier = Column(String)
        run_at = Column(DateTime)

    eng = create_engine("sqlite://")
    B.metadata.create_all(eng)
    db = sessionmaker(bind=eng)()
    old, new = dt(2026, 1, 1, 12), dt(2026, 1, 1, 18)
    db.add_all(
        [
            P(
                id=1, d=1, player_id=1, market="m", tier="none", run_at=old
            ),  # re-scored: go
            P(
                id=2, d=1, player_id=2, market="m", tier="none", run_at=old
            ),  # not re-scored: stay
            P(
                id=3, d=1, player_id=1, market="m", tier="qualified", run_at=old
            ),  # published: stay
            P(
                id=4, d=2, player_id=1, market="m", tier="none", run_at=old
            ),  # other scope: stay
        ]
    )
    db.commit()
    publish.prune_unshown(db, P, [P.d == 1], new, [{"player_id": 1, "market": "m"}])
    assert sorted(i for (i,) in db.query(P.id)) == [2, 3, 4]
