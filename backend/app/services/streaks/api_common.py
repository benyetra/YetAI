"""Sport-neutral pieces of the streak read APIs: time/number formatting, board ordering, record
tally, first-published pick, a small TTL cache, ladder price picking."""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

from app.services import odds_snapshots
from app.services.odds_math import Quote, best_quote, units_for_result


def utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return (
        dt.replace(tzinfo=timezone.utc)
        if dt.tzinfo is None
        else dt.astimezone(timezone.utc)
    )


def iso(dt: Optional[datetime]) -> Optional[str]:
    dt = utc(dt)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def naive_utc(dt: datetime) -> datetime:
    return utc(dt).replace(tzinfo=None)


def r3(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(float(v), 3)


def num(v: Optional[float]) -> Optional[float | int]:
    """Stat values: 31.0 -> 31, 31.5 stays."""
    if v is None:
        return None
    v = float(v)
    return int(v) if v.is_integer() else round(v, 1)


def filter_out(f: dict) -> dict:
    return {
        "key": f.get("key"),
        "label": f.get("label"),
        "hits": f.get("hits"),
        "games": f.get("games"),
        "rate": r3(f.get("rate")),
        "min_games": f.get("min_games"),
        "status": f.get("status"),
        "note": f.get("note"),
    }


def sort_key(r):
    return (-(r.rank_score or 0), r.player_id, r.market)


def none_sort_key(r):
    """Unshown rows (tier=all, below the published ones): most filters passed, then most near,
    then the longest history, then rank_score, then the plain tiebreak. A 2-for-2 rookie has a
    high rate but no history, so it must not lead."""
    st = [f.get("status") for f in (r.filters or [])]
    return (
        -st.count("pass"),
        -st.count("near"),
        -(r.total_games or 0),
        *sort_key(r),
    )


def newest_unshown(rows, have) -> list:
    """Newest ``none`` row per (player, market) from ``rows`` (in run order), skipping props that
    already have a published row (``have`` = {(player_id, market)})."""
    newest = {}
    for r in rows:
        newest[(r.player_id, r.market)] = r
    return [r for k, r in newest.items() if k not in have]


def order_and_rank(rows, tiers) -> list:
    """Live rows (qualified first, rank 1..n per tier), then withdrawn (rank None)."""
    out = []
    for tier in tiers:
        live = sorted(
            (r for r in rows if r.tier == tier and r.withdrawn_reason is None),
            key=sort_key,
        )
        out += [(r, i) for i, r in enumerate(live, 1)]
    for tier in tiers:
        gone = sorted(
            (r for r in rows if r.tier == tier and r.withdrawn_reason is not None),
            key=sort_key,
        )
        out += [(r, None) for r in gone]
    return out


def tally(entries, with_clv: bool) -> dict:
    hits = sum(r.result == "hit" for r in entries)
    misses = sum(r.result == "miss" for r in entries)
    pushes = sum(r.result == "push" for r in entries)
    decided = hits + misses
    # Units/ROI only over picks with a posted price: units_for_result would book a missing
    # price at an assumed -110, which is not the record of a posted price.
    priced = [r for r in entries if r.price]
    raw_units = sum(units_for_result(r.result, r.price) for r in priced)
    out = {
        "picks": len(entries),
        "hits": hits,
        "misses": misses,
        "pushes": pushes,
        "hit_rate": round(hits / decided, 3) if decided else None,
        "units": round(raw_units, 2),
        "roi": round(raw_units / len(priced), 3) if priced else None,
    }
    if with_clv:
        clv = [float(r.line_clv) for r in entries if r.line_clv is not None]
        out["avg_line_clv"] = round(sum(clv) / len(clv), 3) if clv else None
    return out


def first_published(rows, key_fn) -> list:
    """The first row per ``key_fn(row)``; ``rows`` must already be in run order."""
    first = {}
    for r in rows:
        first.setdefault(key_fn(r), r)
    return list(first.values())


def cached(store: dict, lock, key: str, build, ttl: float, max_size: int):
    """Process-level TTL read-through (routes are sync; each worker keeps its own copy). The
    caller owns ``store``/``lock`` so a module can expose and clear its own cache."""
    now = time.monotonic()
    with lock:
        hit = store.get(key)
        if hit and hit[0] > now:
            return hit[1]
    data = build()
    with lock:
        if len(store) >= max_size:
            for k in [k for k, (exp, _) in store.items() if exp <= now] or [
                next(iter(store))
            ]:
                store.pop(k, None)
        store[key] = (now + ttl, data)
    return data


def ladder_prices(rows, book, side: str) -> dict[float, tuple[int, str]]:
    """{line: (price, book)} for ``side`` from snapshot rows: the pick's own book when it quotes
    that line, else the best book at it."""
    sd = "o" if side == "over" else "u"
    by_line: dict[float, list] = defaultdict(list)
    for r in rows:
        if r.line is not None:
            by_line[float(r.line)].append(r)
    out = {}
    for line, rs in by_line.items():
        own = next(
            (
                r
                for r in rs
                if r.book == book
                and Quote(r.book, r.line, r.over_price, r.under_price).price(sd)
            ),
            None,
        )
        if own:
            out[line] = (
                Quote(own.book, own.line, own.over_price, own.under_price).price(sd),
                own.book,
            )
            continue
        best = best_quote(odds_snapshots.to_quotes(rs), sd)
        if best:
            out[line] = (best.price, best.book)
    return out
