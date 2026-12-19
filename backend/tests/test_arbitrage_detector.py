from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services.arbitrage.detector import Quote, find_arbs, quotes_from_snapshots
from app.services.odds_math import american_to_decimal

NOW = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)


def q(outcome, book, price, market="h2h", line=None, **kw):
    base = dict(
        sport_key="basketball_nba",
        event_id="e1",
        home_team="Boston Celtics",
        away_team="New York Knicks",
        commence_time=NOW + timedelta(hours=3),
        market=market,
        line=line,
        outcome=outcome,
        book=book,
        price_american=price,
        book_updated_at=NOW - timedelta(seconds=30),
        last_seen_at=NOW - timedelta(seconds=30),
    )
    base.update(kw)
    return Quote(**base)


def test_two_way_arb():
    # 1/2.10 + 1/2.05 = 0.476190 + 0.487805 = 0.963995; edge = (1/0.963995 - 1)*100 = 3.73
    (a,) = find_arbs([q("home", "a", 110), q("away", "b", 105)], NOW)
    assert a["edge_pct"] == 3.73
    assert [(x["outcome"], x["book"], x["price_decimal"]) for x in a["legs"]] == [
        ("home", "a", 2.1),
        ("away", "b", 2.05),
    ]
    assert [x["label"] for x in a["legs"]] == ["Boston Celtics", "New York Knicks"]
    assert a["line"] is None and a["market"] == "h2h"
    assert a["commence_time"].tzinfo is not None
    # stake_i = (1/d_i)/S: 0.476190/0.963995 = 49.398%, 0.487805/0.963995 = 50.602%
    assert [x["stake_pct"] for x in a["legs"]] == [49.398, 50.602]
    assert a["legs"][0]["book_updated_at"] == (NOW - timedelta(seconds=30)).isoformat()


def test_three_way_h2h_arb():
    # +230 -> 3.3 each; S = 3/3.3 = 0.909091; edge = (1/0.909091 - 1)*100 = 10.0
    quotes = [q("home", "a", 230), q("away", "b", 230), q("draw", "c", 230)]
    (a,) = find_arbs(quotes, NOW)
    assert a["edge_pct"] == 10.0
    assert [x["outcome"] for x in a["legs"]] == ["home", "away", "draw"]
    assert a["legs"][2]["label"] == "Draw"
    assert [x["stake_pct"] for x in a["legs"]] == [33.333] * 3


def test_draw_quote_blocks_two_way_arb():
    # home+away alone: S = 0.963995 (arb). With draw +200 (3.0): S = 0.963995 + 0.333333 = 1.297 -> none
    quotes = [q("home", "a", 110), q("away", "b", 105), q("draw", "c", 200)]
    assert find_arbs(quotes, NOW) == []
    # draw missing from every other quote still means 3 outcomes are required; away absent -> none
    assert find_arbs([q("home", "a", 110), q("draw", "c", 200)], NOW) == []


def test_no_arb():
    # 1/1.909 * 2 = 1.0477
    assert find_arbs([q("home", "a", -110), q("away", "b", -110)], NOW) == []


def test_mismatched_spread_lines():
    quotes = [
        q("home", "a", 110, "spreads", -3.5),
        q("away", "b", 105, "spreads", -4.0),  # away side of a -4.0 row
    ]
    assert find_arbs(quotes, NOW) == []


def test_spread_labels_and_key():
    quotes = [
        q("home", "a", 110, "spreads", -3.5),
        q("away", "b", 105, "spreads", -3.5),
    ]
    (a,) = find_arbs(quotes, NOW)
    assert [x["label"] for x in a["legs"]] == [
        "Boston Celtics -3.5",
        "New York Knicks +3.5",
    ]
    assert a["line"] == -3.5
    assert a["dedupe_key"] == "e1|spreads|-3.5|away@b,home@a"


def test_totals_arb_and_mismatch():
    quotes = [
        q("over", "a", 110, "totals", 221.5),
        q("under", "b", 105, "totals", 221.5),
    ]
    (a,) = find_arbs(quotes, NOW)
    assert [x["label"] for x in a["legs"]] == ["Over 221.5", "Under 221.5"]
    assert a["dedupe_key"] == "e1|totals|221.5|over@a,under@b"
    quotes = [
        q("over", "a", 110, "totals", 221.5),
        q("under", "b", 105, "totals", 222.5),
    ]
    assert find_arbs(quotes, NOW) == []


def test_h2h_dedupe_key():
    (a,) = find_arbs([q("home", "a", 110), q("away", "b", 105)], NOW)
    assert a["dedupe_key"] == "e1|h2h||away@b,home@a"


def test_stale_quote_dropped():
    old = NOW - timedelta(seconds=601)
    assert (
        find_arbs([q("home", "a", 110, last_seen_at=old), q("away", "b", 105)], NOW)
        == []
    )
    assert find_arbs(
        [q("home", "a", 110, last_seen_at=old), q("away", "b", 105)], NOW, max_age_s=700
    )


def test_reference_book_dropped():
    assert find_arbs([q("home", "pinnacle", 110), q("away", "b", 105)], NOW) == []


def test_excluded_books_dropped(monkeypatch):
    monkeypatch.delenv("ARB_EXCLUDED_BOOKS", raising=False)
    for book in ("betrivers", "novig"):
        assert find_arbs([q("home", book, 110), q("away", "b", 105)], NOW) == []
    # the best remaining price is used instead of the excluded one
    quotes = [q("home", "novig", 150), q("home", "a", 110), q("away", "b", 105)]
    (a,) = find_arbs(quotes, NOW)
    assert {x["book"] for x in a["legs"]} == {"a", "b"}
    monkeypatch.setenv("ARB_EXCLUDED_BOOKS", "")
    assert len(find_arbs([q("home", "novig", 110), q("away", "b", 105)], NOW)) == 1


def test_same_book_dropped():
    assert find_arbs([q("home", "a", 110), q("away", "a", 105)], NOW) == []


def test_started_event_dropped():
    started = NOW - timedelta(minutes=1)
    quotes = [
        q("home", "a", 110, commence_time=started),
        q("away", "b", 105, commence_time=started),
    ]
    assert find_arbs(quotes, NOW) == []


def test_edge_cap():
    # +200 / +200: S = 2/3, edge = 50 > 15
    quotes = [q("home", "a", 200), q("away", "b", 200)]
    assert find_arbs(quotes, NOW) == []
    assert find_arbs(quotes, NOW, max_edge_pct=60)[0]["edge_pct"] == 50.0


def test_env_defaults(monkeypatch):
    monkeypatch.setenv("ARB_MAX_EDGE_PCT", "60")
    assert find_arbs([q("home", "a", 200), q("away", "b", 200)], NOW)


def test_stakes_equalise_payout():
    quotes = [q("home", "a", 230), q("away", "b", 245), q("draw", "c", 250)]
    (a,) = find_arbs(quotes, NOW)
    assert abs(sum(x["stake_pct"] for x in a["legs"]) - 100) < 0.01
    payouts = [
        x["stake_pct"] * american_to_decimal(x["price_american"]) for x in a["legs"]
    ]
    assert max(payouts) - min(payouts) < 0.01
    assert payouts[0] > 100


def test_best_price_and_tie_break():
    # best home is +110 at both b and a -> alphabetical "a"; result independent of input order
    base = [
        q("home", "b", 110),
        q("home", "a", 110),
        q("home", "c", 100),
        q("away", "d", 105),
    ]
    for quotes in (base, base[::-1]):
        (a,) = find_arbs(quotes, NOW)
        assert [x["book"] for x in a["legs"]] == ["a", "d"]


def test_sorted_by_edge_desc():
    other = dict(event_id="e2")
    quotes = [
        q("home", "a", 110),
        q("away", "b", 105),
        q("home", "a", 120, **other),
        q("away", "b", 115, **other),
    ]
    edges = [o["edge_pct"] for o in find_arbs(quotes, NOW)]
    assert edges == sorted(edges, reverse=True) and len(edges) == 2


def row(**kw):
    base = dict(
        sport="basketball_nba",
        event_id="e1",
        home_team="Boston Celtics",
        away_team="New York Knicks",
        commence_time=datetime(2026, 12, 10, 21, 0),
        market="spreads",
        player_key="",
        book="a",
        line=-3.5,
        over_price=None,
        under_price=None,
        home_price=-110,
        away_price=-110,
        book_updated_at=datetime(2026, 12, 10, 17, 59),
        first_seen_at=datetime(2026, 12, 10, 17, 0),
        last_seen_at=datetime(2026, 12, 10, 17, 59),
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_quotes_from_snapshots():
    rows = [
        row(
            first_seen_at=datetime(2026, 12, 10, 16, 0), line=-3.0, home_price=-120
        ),  # superseded
        row(home_price=-105, away_price=None),  # null away price skipped
        row(
            market="totals",
            line=221.5,
            over_price=-108,
            under_price=-112,
            home_price=None,
            away_price=None,
        ),
        row(market="h2h", line=None, home_price=-150, away_price=130),
        row(market="player_points", player_key="jayson_tatum"),  # prop
        row(market="player_points", player_key=""),  # unsupported market
    ]
    got = quotes_from_snapshots(rows)
    summary = sorted((x.market, x.outcome, x.line, x.price_american) for x in got)
    assert summary == [
        ("h2h", "away", None, 130),
        ("h2h", "home", None, -150),
        ("spreads", "home", -3.5, -105),
        ("totals", "over", 221.5, -108),
        ("totals", "under", 221.5, -112),
    ]
    assert all(x.commence_time.tzinfo and x.last_seen_at.tzinfo for x in got)
    assert got[0].commence_time == datetime(2026, 12, 10, 21, 0, tzinfo=timezone.utc)


def test_snapshots_roundtrip_to_arb():
    rows = [
        row(book="a", home_price=110, away_price=-300, line=-3.5),
        row(book="b", home_price=-300, away_price=105, line=-3.5),
    ]
    (a,) = find_arbs(quotes_from_snapshots(rows), NOW)
    assert a["edge_pct"] == 3.73
    assert a["legs"][1]["label"] == "New York Knicks +3.5"


def test_exchange_fee_shrinks_edge():
    # kalshi +110: p = 1/2.10 = 0.476190; cost = p + 0.07*p*(1-p) = 0.476190 + 0.017460 = 0.493651
    # fanduel +105: 0.487805. S = 0.981456; edge = (1/0.981456 - 1)*100 = 1.89 (3.73 before fees)
    (a,) = find_arbs([q("home", "kalshi", 110), q("away", "fanduel", 105)], NOW)
    assert a["edge_pct"] == 1.89
    home, away = a["legs"]
    assert home["price_american"] == 110 and home["price_decimal"] == 2.0257
    assert home["fee_rate"] == 0.07 and away["fee_rate"] == 0.0
    # equal payout after fees: stake_pct * net decimal is the same on both legs
    assert home["stake_pct"] * home["price_decimal"] == pytest.approx(
        away["stake_pct"] * away["price_decimal"], abs=0.01
    )


def test_exchange_fee_can_remove_the_arb():
    # kalshi +102 / fanduel +100 is a 0.5% arb before fees; cost 0.512548 + 0.5 > 1 after
    assert find_arbs([q("home", "kalshi", 102), q("away", "fanduel", 100)], NOW) == []


def test_best_price_is_chosen_after_fees(monkeypatch):
    quotes = [
        q("home", "kalshi", 110),
        q("home", "draftkings", 108),
        q("away", "fanduel", 105),
    ]
    (a,) = find_arbs(quotes, NOW)
    assert a["legs"][0]["book"] == "draftkings"  # 2.08 beats kalshi's 2.0257 net
    monkeypatch.setenv("ARB_BOOK_FEES", "")
    (a,) = find_arbs(quotes, NOW)
    assert a["legs"][0]["book"] == "kalshi"
