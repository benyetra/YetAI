"""Sport-neutral Streak Finder rules: pure, no DB, no I/O. Rules-based filters, not a proven edge.

A "game" here needs only ``.game_id`` and ``.game_date``; the caller passes ``value(g)`` to read the
stat. ``cfg`` needs only ``pass_bar`` and ``near_floor``. NBA and NFL both call these.
"""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Optional

from app.services.odds_math import american_to_prob


def outcome(value: float, line: float, side: str) -> str:
    if value == line:
        return "push"
    return "hit" if (value > line) == (side == "over") else "miss"


def rate(hits: int, games: int) -> Optional[float]:
    return round(hits / games, 4) if games else None


def filter_status(hits: int, games: int, mn: int, cfg) -> str:
    if games < mn or games == 0:
        return "low_sample"
    exact = Fraction(hits, games)  # exact, never the rounded rate
    if exact >= Fraction(str(cfg.pass_bar)):
        return "pass"
    return "near" if exact >= Fraction(str(cfg.near_floor)) else "fail"


def build_filter(
    key, label, pool, value, line, side, mn, cfg, note=None, status=None
) -> dict:
    """pool: games in scope (pushes included); value(g) is the stat for a game."""
    pool = sorted(pool, key=lambda g: (g.game_date, g.game_id))
    hits = games = 0
    for g in pool:
        o = outcome(value(g), line, side)
        if o != "push":
            games += 1
            hits += o == "hit"
    return {
        "key": key,
        "label": label,
        "hits": hits,
        "games": games,
        "rate": rate(hits, games),
        "min_games": mn,
        "status": status or filter_status(hits, games, mn, cfg),
        "note": note,
        "game_ids": [g.game_id for g in pool],
    }


def off_filter(key, label, mn, note=None) -> dict:
    return {
        "key": key, "label": label, "hits": 0, "games": 0, "rate": None,
        "min_games": mn, "status": "off", "note": note, "game_ids": [],
    }  # fmt: skip


def last_window_pool(games, value, line, side, window: int):
    """The L10 selection: the last ``window`` non-push games, plus any pushes in that range.
    -> (pool, picked); ``picked`` are the counted (non-push) games."""
    two = sorted(games, key=lambda g: (g.game_date, g.game_id))
    picked = []
    for g in reversed(two):
        if outcome(value(g), line, side) != "push":
            picked.append(g)
            if len(picked) == window:
                break
    start = min(((p.game_date, p.game_id) for p in picked), default=None)
    pool = [g for g in two if picked and (g.game_date, g.game_id) >= start]
    return pool, picked


def active(filters):
    # min_games 0 + status off marks "disabled", not "no data"
    return [f for f in filters if not (f["status"] == "off" and f["min_games"] == 0)]


def _exact(f) -> Optional[Fraction]:
    return Fraction(f["hits"], f["games"]) if f["games"] else None


def problems(filters, cfg):
    """-> (list of (filter, reason), fatal)"""
    out, fatal = [], False
    bar = Fraction(str(cfg.pass_bar))
    for f in active(filters):
        st, r = f["status"], _exact(f)
        if st == "pass":
            continue
        if st == "near":
            reason = (
                "l10_8of10"
                if f["key"] == "l10" and f["hits"] == 8 and f["games"] == 10
                else "rate_short"
            )
            out.append((f, reason))
        elif st == "low_sample" and r is not None and r >= bar:
            out.append((f, "low_sample"))
        elif (
            st == "fallback"
            and r is not None
            and r >= bar
            and f["games"] >= f["min_games"]
        ):
            out.append((f, "team_fallback"))
        else:
            fatal = True
    return out, fatal


def assign_tier(filters, cfg) -> tuple[str, Optional[str]]:
    probs, fatal = problems(filters, cfg)
    if fatal or len(probs) > 1:
        return "none", None
    if not probs:
        return "qualified", None
    return "near_miss", probs[0][1]


def _reason_of(f):
    if f["status"] == "near":
        return (
            "l10_8of10"
            if f["key"] == "l10" and f["hits"] == 8 and f["games"] == 10
            else "rate_short"
        )
    if f["status"] == "fallback":
        return "team_fallback"
    return "low_sample" if f["status"] == "low_sample" else None


def near_miss_detail(filters, reason, cfg=None) -> Optional[str]:
    """Human text for the one filter that fell short. With ``cfg`` a below-bar rate is never shown
    as the bar itself (26/29 = 89.66% reads 89%, not a passing 90%)."""
    if reason is None:
        return None
    # Only meaningful for a near_miss tier: the single problem filter is the only non-pass active one.
    probs = [(f, _reason_of(f)) for f in active(filters) if f["status"] != "pass"]
    if len(probs) != 1 or probs[0][1] != reason:
        return None
    f = probs[0][0]
    pct = int(
        (Decimal(f["hits"] * 100) / Decimal(f["games"])).quantize(
            Decimal(1), ROUND_HALF_UP
        )
    )
    if cfg is not None and f["status"] == "near":
        top = int((Decimal(str(cfg.pass_bar)) * 100).to_integral_value(ROUND_CEILING))
        pct = min(pct, top - 1)
    label = f"{f['label']} vs team" if reason == "team_fallback" else f["label"]
    return f"{label} {f['hits']}/{f['games']} ({pct}%)"


def rank_key(min_rate, edge, total_games):
    return (round(min_rate, 4), round(edge, 4) if edge is not None else -1, total_games)


def rank_score(min_rate, edge, total_games) -> int:
    mr, ed, tg = rank_key(min_rate, edge, total_games)
    return (
        round(mr * 10000) * 10**10
        + (round(ed * 10000) + 10000) * 10**5
        + min(tg, 99999)
    )


def choose_side(over_result, under_result) -> str:
    """Each result is (l10_rate, min_rate), l10 -1 when unknown. Higher L10 rate wins, tie -> higher
    min rate -> over."""
    return "under" if tuple(under_result) > tuple(over_result) else "over"


def price_edge(min_rate: float, price) -> tuple[Optional[float], Optional[float]]:
    """-> (implied prob, edge); both None without a price."""
    if price is None:
        return None, None
    imp = round(american_to_prob(price), 4)
    return imp, min_rate - imp


def slim(filters: list[dict]) -> list[dict]:
    """Filter summaries without the per-game ids (what an unshown ``none`` row stores)."""
    return [{k: v for k, v in f.items() if k != "game_ids"} for f in filters]


def ladder_rungs(values, lines_with_offsets, side) -> list[dict]:
    """Hit rate of ``values`` (stat values, no Nones) at each (offset, line) rung."""
    out = []
    for off, ln in lines_with_offsets:
        if ln < 0.5:  # a sub-0.5 line is not a real market (2.5 - 3 = -0.5)
            continue
        outs = [outcome(v, ln, side) for v in values]
        hits, n = outs.count("hit"), outs.count("hit") + outs.count("miss")
        out.append(
            {"offset": off, "line": ln, "hits": hits, "games": n, "rate": rate(hits, n)}
        )
    return out
