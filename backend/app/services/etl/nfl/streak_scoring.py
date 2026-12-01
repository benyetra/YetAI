"""Pure NFL Streak Finder scoring: no DB, no I/O. Rules-based filters, not a proven edge.

Mirrors etl/nba/streak_scoring.py on top of the shared core (tiers, statuses, ranking, side choice).
The key `position` keeps its name for the shared UI/core but means the *defense tier* filter here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Mapping, Optional

from app.services.streaks import core

from .streak_config import NFLStreakConfig
from .streak_markets import STREAK_MARKETS, position_group, stat_value as _market_stat

_STAT_COLS = (
    "attempts",
    "completions",
    "passing_yards",
    "passing_tds",
    "interceptions",
    "carries",
    "rushing_yards",
    "rushing_tds",
    "targets",
    "receptions",
    "receiving_yards",
    "receiving_tds",
)


def _get(row: Any, name: str):
    return row.get(name) if isinstance(row, Mapping) else getattr(row, name, None)


@dataclass(frozen=True)
class Game:
    game_id: int  # the pred_nfl_player_games row id
    player_id: str
    game_date: date
    season: int
    week: int
    season_type: Optional[str]
    team: str
    opponent: str
    is_home: Optional[bool]
    days_rest: Optional[int]
    snap_pct: Optional[float]  # offense_pct, 0-1; None = unknown
    position: Optional[str]
    stats: Mapping[str, Optional[float]]

    @classmethod
    def from_row(cls, row: Any) -> "Game":
        """Build from a pred_nfl_player_games ORM row or a mapping with the same column names."""
        return cls(
            game_id=_get(row, "id"),
            player_id=_get(row, "player_id"),
            game_date=_get(row, "game_date"),
            season=_get(row, "season"),
            week=_get(row, "week"),
            season_type=_get(row, "season_type"),
            team=_get(row, "team"),
            opponent=_get(row, "opponent"),
            is_home=_get(row, "is_home"),
            days_rest=_get(row, "days_rest"),
            snap_pct=_get(row, "offense_pct"),
            position=_get(row, "position"),
            stats={k: _get(row, k) for k in _STAT_COLS},
        )


@dataclass(frozen=True)
class Week:
    """This week's context for one player: the game being scored."""

    season: int
    week: int
    game_date: date
    is_home: Optional[bool]  # None = neutral site (Super Bowl, international)
    days_rest: Optional[int]
    opponent: str
    position_group: Optional[str]
    defense: Optional[dict]  # the API `defense` object
    defense_tier: Optional[str]  # tough | average | soft | None
    defense_note: Optional[str]


def tier_group(
    market: str, position: Optional[str], games
) -> tuple[Optional[str], Optional[str]]:
    """-> (group, off_position_note). The player's CURRENT position group (his most recent row)
    picks which defense stat his whole pool is tiered on. A listed position with no group (a CB
    who plays receiver) is tiered as WR when he has targets in his games, and the note says so.
    """
    if not STREAK_MARKETS[market]["group_by_position"]:
        return None, None
    group = position_group(position)
    if group is None and any((g.stats.get("targets") or 0) > 0 for g in games):
        return "WR", f"listed {position or 'unknown'}, tiered as WR"
    return group, None


def stat_value(game: Game, market: str) -> Optional[float]:
    return _market_stat(game.stats, market)


outcome = core.outcome


def is_counted(game: Game, cfg: NFLStreakConfig, market: Optional[str] = None) -> bool:
    """A game counts when the player took >= snap_share_cutoff of offensive snaps.

    snap_pct 0.0 is a real value (excluded). Only None (figure missing) falls back to
    usage by the game row's own position: a QB needs >= 1 attempt, anyone else >= 1
    target or carry. `market` is accepted for API symmetry and does not change the rule.
    """
    if game.snap_pct is not None:
        return game.snap_pct >= cfg.snap_share_cutoff
    st = game.stats
    if (game.position or "").upper() == "QB":
        return (st.get("attempts") or 0) >= 1
    return (st.get("targets") or 0) >= 1 or (st.get("carries") or 0) >= 1


def rest_state(days_rest: Optional[int], cfg: NFLStreakConfig) -> str:
    """short | normal | long. Unknown rest (season opener, missing schedule) counts as normal."""
    if days_rest is None:
        return "normal"
    if days_rest <= cfg.rest_short_max:
        return "short"
    return "long" if days_rest >= cfg.rest_long_min else "normal"


REST_LABELS = {"short": "Short", "normal": "Normal", "long": "Long"}


def season_label(season: int) -> str:
    return str(season)


_status = core.filter_status
_off = core.off_filter


def _build(key, label, pool, market, line, side, mn, cfg, note=None, status=None):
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


def _usable(games, market, week, cfg):
    """Counted games before this week's game with a value for the market."""
    return [
        g
        for g in games
        if g.game_date < week.game_date
        and is_counted(g, cfg, market)
        and stat_value(g, market) is not None
    ]


def score_filters(
    games, market, line, side, week: Week, cfg: NFLStreakConfig, *, tier_of
) -> list[dict]:
    """Five filters in NBA key order. tier_of(game) -> the tier of game.opponent for this
    market (and the game row's own position group) as of that game, or None if unknown.
    """
    s = week.season
    mg = cfg.min_games
    ok = _usable(games, market, week, cfg)
    this = [g for g in ok if g.season == s]
    early = len(this) < mg["season"]

    l10_pool, picked = core.last_window_pool(
        [g for g in ok if g.season in (s, s - 1)],
        lambda g: stat_value(g, market),
        line,
        side,
        cfg.l10_window,
    )
    l10 = _build(
        "l10",
        "L10",
        l10_pool,
        market,
        line,
        side,
        mg["l10_early"] if early else mg["l10"],
        cfg,
        "incl. last season" if any(g.season != s for g in picked) else None,
    )

    # Defense tier: games against defenses in the same third as this week's opponent.
    if not cfg.position_filter_enabled:
        pos = _off("position", "Def", 0)  # min 0 marks "disabled", not "no data"
    elif week.defense_tier is None:
        # blocks a tier (as NBA's "no matchup data"): no tier data means we cannot say
        pos = _off("position", "Def", mg["position"], "no tier data")
    else:
        recent = [g for g in ok if s - (cfg.history_seasons - 1) <= g.season <= s]
        pool = [g for g in recent if tier_of(g) == week.defense_tier]
        pos = _build(
            "position",
            "Def",
            pool,
            market,
            line,
            side,
            mg["position"],
            cfg,
            week.defense_note,
        )

    season_f = _build("season", "Szn", this, market, line, side, mg["season"], cfg)
    if week.is_home is None:
        # Neutral site: no home or away to compare, so the filter is off and the others decide.
        venue = _off("venue", "Venue", 0, "neutral site")
    else:
        venue_pool = [
            g for g in ok if g.season in (s, s - 1) and g.is_home == week.is_home
        ]  # neutral past games (is_home None) match neither side
        venue = _build(
            "venue",
            "Home" if week.is_home else "Away",
            venue_pool,
            market,
            line,
            side,
            mg["venue"],
            cfg,
        )
    state = rest_state(week.days_rest, cfg)
    rest_pool = [
        g for g in recent_seasons(ok, s, cfg) if rest_state(g.days_rest, cfg) == state
    ]
    rest = _build(
        "rest",
        REST_LABELS[state],
        rest_pool,
        market,
        line,
        side,
        mg[f"rest_{state}"],
        cfg,
    )
    return [l10, pos, season_f, venue, rest]


def recent_seasons(games, season, cfg):
    """Games from this season and the previous (history_seasons - 1)."""
    return [
        g for g in games if season - (cfg.history_seasons - 1) <= g.season <= season
    ]


_active = core.active
assign_tier = core.assign_tier
near_miss_detail = core.near_miss_detail
rank_key = core.rank_key
rank_score = core.rank_score


def _score_side(games, market, line, side, week, cfg, tier_of):
    filters = score_filters(games, market, line, side, week, cfg, tier_of=tier_of)
    tier, reason = assign_tier(filters, cfg)
    act = _active(filters)
    rates = [f["rate"] if f["rate"] is not None else 0 for f in act]
    min_rate = min(rates) if rates else 0
    l10r = filters[0]["rate"]
    return filters, tier, reason, min_rate, -1 if l10r is None else l10r, act


def score_prop(games, market, line, price, week, cfg, *, tier_of) -> dict:
    """Same dict shape as NBA's score_prop. Anytime TD: over only, line forced to the market's fixed line."""
    spec = STREAK_MARKETS[market]
    if spec["fixed_line"] is not None:
        line = spec["fixed_line"]
    sides = {
        sd: _score_side(games, market, line, sd, week, cfg, tier_of)
        for sd in spec["sides"]
    }
    if len(sides) == 1:
        side = next(iter(sides))
    else:
        o, u = sides["over"], sides["under"]
        side = core.choose_side((o[4], o[3]), (u[4], u[3]))
    filters, tier, reason, min_rate, _, act = sides[side]
    imp, edge = core.price_edge(min_rate, price)
    early = (
        len([g for g in _usable(games, market, week, cfg) if g.season == week.season])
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
    """Yardage: line + each configured offset (rungs under 0.5 skipped). Anytime TD: the
    configured rungs (0.5 = 1+ TD, 1.5 = 2+ TD), over. This season's counted games."""
    values = [
        stat_value(g, market)
        for g in games
        if g.season == season
        and is_counted(g, cfg, market)
        and stat_value(g, market) is not None
    ]
    rungs = cfg.ladder[market]
    if STREAK_MARKETS[market]["fixed_line"] is not None:
        pairs = [(r, r) for r in rungs]
        side = "over"
    else:
        pairs = [(o, line + o) for o in rungs]
    return core.ladder_rungs(values, pairs, side)
