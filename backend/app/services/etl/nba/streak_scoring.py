"""Pure Streak Finder scoring: no DB, no I/O. Rules-based filters, not a proven edge."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Mapping, Optional

from app.services.odds_math import american_to_prob

from .streak_config import StreakConfig

try:  # streak-data owns the canonical rule; keep one definition
    from app.services.etl.nba._rest import rest_state
except ImportError:  # pragma: no cover - until streak-data merges

    def rest_state(days_rest: Optional[int]) -> str:
        return "b2b" if days_rest == 1 else "rested"


@dataclass(frozen=True)
class Game:
    game_id: int
    api_game_id: Optional[int]
    game_date: date
    season: int  # season start year
    opponent_team_id: int
    team_id: Optional[int]
    is_home: Optional[bool]
    days_rest: Optional[int]
    minutes: Optional[float]
    stats: Mapping[str, Optional[float]]
    started: Optional[bool]
    position: Optional[str]


@dataclass(frozen=True)
class Tonight:
    game_date: date
    season: int
    is_home: bool
    days_rest: Optional[int]
    opponent_team_id: int
    matchup_game_ids: Optional[frozenset[int]]  # None = starter unknown
    matchup_note: Optional[str]
    position_all_game_ids: Optional[frozenset[int]]
    position_all_slot: Optional[str]


def stat_value(game: Game, market: str) -> Optional[float]:
    if market == "pra":
        parts = [game.stats.get(k) for k in ("points", "rebounds", "assists")]
        return None if any(p is None for p in parts) else float(sum(parts))
    v = game.stats.get(market)
    return None if v is None else float(v)


def outcome(value: float, line: float, side: str) -> str:
    if value == line:
        return "push"
    return "hit" if (value > line) == (side == "over") else "miss"


def is_counted(game: Game, cfg: StreakConfig) -> bool:
    return game.minutes is not None and game.minutes >= cfg.minutes_cutoff


def season_label(season: int) -> str:
    return f"{season}-{(season + 1) % 100:02d}"


def _rate(hits: int, games: int) -> Optional[float]:
    return round(hits / games, 4) if games else None


def _status(hits: int, games: int, mn: int, cfg: StreakConfig) -> str:
    if games < mn or games == 0:
        return "low_sample"
    exact = Fraction(hits, games)  # exact, never the rounded rate
    if exact >= Fraction(str(cfg.pass_bar)):
        return "pass"
    return "near" if exact >= Fraction(str(cfg.near_floor)) else "fail"


def _build(
    key, label, pool, market, line, side, mn, cfg, note=None, status=None
) -> dict:
    """pool: counted games in scope (pushes included)."""
    pool = sorted(pool, key=lambda g: (g.game_date, g.game_id))
    hits = games = 0
    for g in pool:
        o = outcome(stat_value(g, market), line, side)
        if o != "push":
            games += 1
            hits += o == "hit"
    return {
        "key": key,
        "label": label,
        "hits": hits,
        "games": games,
        "rate": _rate(hits, games),
        "min_games": mn,
        "status": status or _status(hits, games, mn, cfg),
        "note": note,
        "game_ids": [g.game_id for g in pool],
    }


def _off(key, label, mn, note=None) -> dict:
    return {
        "key": key, "label": label, "hits": 0, "games": 0, "rate": None,
        "min_games": mn, "status": "off", "note": note, "game_ids": [],
    }  # fmt: skip


def score_filters(
    games, market, line, side, tonight, cfg, *, position_enabled
) -> list[dict]:
    s = tonight.season
    mg = cfg.min_games
    ok = [
        g
        for g in games
        if g.game_date < tonight.game_date
        and is_counted(g, cfg)
        and stat_value(g, market) is not None
    ]
    this = [g for g in ok if g.season == s]
    early = len(this) < mg["season"]

    # l10: last window of non-push games across this and last season
    two = sorted(
        (g for g in ok if g.season in (s, s - 1)),
        key=lambda g: (g.game_date, g.game_id),
    )
    picked: list[Game] = []
    for g in reversed(two):
        if outcome(stat_value(g, market), line, side) != "push":
            picked.append(g)
            if len(picked) == cfg.l10_window:
                break
    l10_pool = [
        g
        for g in two
        if picked
        and (g.game_date, g.game_id) >= min((p.game_date, p.game_id) for p in picked)
    ]
    l10_note = "incl. last season" if any(g.season != s for g in picked) else None
    l10 = _build(
        "l10",
        "L10",
        l10_pool,
        market,
        line,
        side,
        mg["l10_early"] if early else mg["l10"],
        cfg,
        l10_note,
    )

    # position (opposing starter) with team fallback
    if not position_enabled:
        pos = _off("position", "Pos", 0)  # min 0 marks "disabled", not "no data"
    else:
        direct = []
        if tonight.matchup_game_ids is not None:
            direct = [g for g in ok if g.game_id in tonight.matchup_game_ids]
        pmin = mg["position"]
        pos = _build(
            "position",
            "Pos",
            direct,
            market,
            line,
            side,
            pmin,
            cfg,
            tonight.matchup_note,
        )
        if tonight.matchup_game_ids is None or pos["games"] < pmin:
            vs_team = [
                g
                for g in ok
                if g.opponent_team_id == tonight.opponent_team_id
                and s - (cfg.history_seasons - 1) <= g.season <= s
            ]
            fb = _build(
                "position",
                "Pos",
                vs_team,
                market,
                line,
                side,
                pmin,
                cfg,
                "vs team",
                "fallback",
            )
            pos = (
                fb
                if fb["game_ids"]
                else _off("position", "Pos", pmin, "no matchup data")
            )

    season_f = _build("season", "Szn", this, market, line, side, mg["season"], cfg)
    venue_pool = [
        g for g in this if g.is_home is not None and g.is_home == tonight.is_home
    ]
    venue = _build(
        "venue",
        "Home" if tonight.is_home else "Away",
        venue_pool,
        market,
        line,
        side,
        mg["venue"],
        cfg,
    )
    state = rest_state(tonight.days_rest)
    # Unknown rest (first game, offseason gap) counts as rested (STREAK-COMMON decision 2).
    rest_pool = [g for g in this if rest_state(g.days_rest) == state]
    rest = _build(
        "rest", "B2B" if state == "b2b" else "Rested", rest_pool, market, line, side,
        mg["rest_b2b" if state == "b2b" else "rest_rested"], cfg,
    )  # fmt: skip

    if tonight.position_all_game_ids is None:
        pall = _off("position_all", f"vs {tonight.position_all_slot}", 0)
    else:
        slot = tonight.position_all_slot
        pool = [g for g in this if g.game_id in tonight.position_all_game_ids]
        pall = _build(
            "position_all", f"vs {slot}", pool, market, line, side, 0, cfg,
            f"all opposing starting {slot}s this season", "info",
        )  # fmt: skip
    return [l10, pos, season_f, venue, rest, pall]


def _active(filters):
    return [
        f
        for f in filters
        if f["key"] != "position_all"
        and not (f["status"] == "off" and f["min_games"] == 0)
    ]


def _exact(f) -> Optional[Fraction]:
    return Fraction(f["hits"], f["games"]) if f["games"] else None


def _problems(filters, cfg):
    """-> (list of (filter, reason), fatal)"""
    out, fatal = [], False
    bar = Fraction(str(cfg.pass_bar))
    for f in _active(filters):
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
    probs, fatal = _problems(filters, cfg)
    if fatal or len(probs) > 1:
        return "none", None
    if not probs:
        return "qualified", None
    return "near_miss", probs[0][1]


def near_miss_detail(
    filters, reason, cfg: Optional[StreakConfig] = None
) -> Optional[str]:
    """Human text for the one filter that fell short. With ``cfg`` a below-bar rate is never shown
    as the bar itself (26/29 = 89.66% reads 89%, not a passing 90%)."""
    if reason is None:
        return None
    # cfg-free: recompute problems without cfg by using stored statuses (bar check is in assign_tier)
    probs = [(f, r) for f, r in _problems_nocfg(filters)]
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


def _problems_nocfg(filters):
    # near_miss_detail is only meaningful for a near_miss tier, so the single problem filter is the
    # only non-pass active filter; find it by status.
    return [(f, _reason_of(f)) for f in _active(filters) if f["status"] != "pass"]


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


def rank_key(min_rate, edge, total_games):
    return (round(min_rate, 4), round(edge, 4) if edge is not None else -1, total_games)


def rank_score(min_rate, edge, total_games) -> int:
    mr, ed, tg = rank_key(min_rate, edge, total_games)
    return (
        round(mr * 10000) * 10**10
        + (round(ed * 10000) + 10000) * 10**5
        + min(tg, 99999)
    )


def _score_side(games, market, line, price, side, tonight, cfg):
    filters = score_filters(
        games,
        market,
        line,
        side,
        tonight,
        cfg,
        position_enabled=cfg.position_filter_enabled,
    )
    tier, reason = assign_tier(filters, cfg)
    act = _active(filters)
    rates = [f["rate"] if f["rate"] is not None else 0 for f in act]
    min_rate = min(rates) if rates else 0
    l10r = filters[0]["rate"]
    return filters, tier, reason, min_rate, -1 if l10r is None else l10r, act


def score_prop(games, market, line, price, tonight, cfg) -> dict:
    sides = {
        sd: _score_side(games, market, line, price, sd, tonight, cfg)
        for sd in ("over", "under")
    }
    o, u = sides["over"], sides["under"]
    side = "under" if (u[4], u[3]) > (o[4], o[3]) else "over"
    filters, tier, reason, min_rate, _, act = sides[side]
    imp = round(american_to_prob(price), 4) if price is not None else None
    edge = None if imp is None else min_rate - imp
    early = (
        len(
            [
                g
                for g in games
                if g.season == tonight.season
                and g.game_date < tonight.game_date
                and is_counted(g, cfg)
                and stat_value(g, market) is not None
            ]
        )
        < cfg.min_games["season"]
    )
    total = sum(f["games"] for f in act)
    return {
        "side": side,
        "filters": filters,
        "tier": tier,
        "near_miss_reason": reason,
        "near_miss_detail": (
            near_miss_detail(filters, reason, cfg) if tier == "near_miss" else None
        ),
        "min_rate": min_rate,
        "implied_prob": imp,
        "edge": edge,
        "total_games": total,
        "rank_score": rank_score(min_rate, edge, total),
        "warnings": ["early_season"] if early else [],
    }


def ladder(games, market, side, line, cfg, season) -> list[dict]:
    this = [
        g
        for g in games
        if g.season == season
        and is_counted(g, cfg)
        and stat_value(g, market) is not None
    ]
    out = []
    for off in cfg.ladder_offsets:
        ln = line + off
        if ln < 0.5:  # a sub-0.5 line is not a real market (2.5 - 3 = -0.5)
            continue
        outs = [outcome(stat_value(g, market), ln, side) for g in this]
        hits, n = outs.count("hit"), outs.count("hit") + outs.count("miss")
        out.append(
            {
                "offset": off,
                "line": ln,
                "hits": hits,
                "games": n,
                "rate": _rate(hits, n),
            }
        )
    return out
