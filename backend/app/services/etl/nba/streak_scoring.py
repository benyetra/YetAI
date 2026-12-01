"""Pure Streak Finder scoring: no DB, no I/O. Rules-based filters, not a proven edge."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Mapping, Optional

from app.services.streaks import core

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


def stat_value(game: Game, market: str) -> Optional[float]:
    if market == "pra":
        parts = [game.stats.get(k) for k in ("points", "rebounds", "assists")]
        return None if any(p is None for p in parts) else float(sum(parts))
    v = game.stats.get(market)
    return None if v is None else float(v)


outcome = core.outcome  # shared sport-neutral rule


def is_counted(game: Game, cfg: StreakConfig) -> bool:
    return game.minutes is not None and game.minutes >= cfg.minutes_cutoff


def season_label(season: int) -> str:
    return f"{season}-{(season + 1) % 100:02d}"


_rate = core.rate
_status = core.filter_status
_off = core.off_filter


def _build(
    key, label, pool, market, line, side, mn, cfg, note=None, status=None
) -> dict:
    """pool: counted games in scope (pushes included)."""
    return core.build_filter(
        key,
        label,
        pool,
        lambda g: stat_value(g, market),
        line,
        side,
        mn,
        cfg,
        note,
        status,
    )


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
    l10_pool, picked = core.last_window_pool(
        [g for g in ok if g.season in (s, s - 1)],
        lambda g: stat_value(g, market),
        line,
        side,
        cfg.l10_window,
    )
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

    return [l10, pos, season_f, venue, rest]


_active = core.active
_problems = core.problems
assign_tier = core.assign_tier
near_miss_detail = core.near_miss_detail
rank_key = core.rank_key
rank_score = core.rank_score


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
    side = core.choose_side((o[4], o[3]), (u[4], u[3]))
    filters, tier, reason, min_rate, _, act = sides[side]
    imp, edge = core.price_edge(min_rate, price)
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
    values = [
        stat_value(g, market)
        for g in games
        if g.season == season
        and is_counted(g, cfg)
        and stat_value(g, market) is not None
    ]
    return core.ladder_rungs(values, [(o, line + o) for o in cfg.ladder_offsets], side)
