"""The one NFL streak market map. Adding a market later is one entry here (plus a capture)."""

from __future__ import annotations

from typing import Any, Mapping, Optional

NFL_SPORT = "americanfootball_nfl"

# stat: how the value comes from a game row. Anytime TD counts rushing + receiving TDs only
# (a passing TD is not an anytime-TD score).
STREAK_MARKETS: dict[str, dict[str, Any]] = {
    "passing_yards": {
        "odds_key": "player_pass_yds",
        "label": "Pass Yds",
        "stat": ("passing_yards",),
        "sides": ("over", "under"),
        "fixed_line": None,
        "defense_stat_label": "pass yds allowed/g",
        "group_by_position": False,
    },
    "receiving_yards": {
        "odds_key": "player_reception_yds",
        "label": "Rec Yds",
        "stat": ("receiving_yards",),
        "sides": ("over", "under"),
        "fixed_line": None,
        "defense_stat_label": "rec yds allowed to {group}/g",
        "group_by_position": True,
    },
    "anytime_td": {
        "odds_key": "player_anytime_td",
        "label": "Anytime TD",
        "stat": ("rushing_tds", "receiving_tds"),
        "sides": ("over",),
        "fixed_line": 0.5,
        "defense_stat_label": "TDs allowed to {group}/g",
        "group_by_position": True,
    },
}

_INTERNAL_BY_ODDS = {v["odds_key"]: k for k, v in STREAK_MARKETS.items()}
_GROUPS = {"WR": "WR", "TE": "TE", "RB": "RB", "FB": "RB", "QB": "QB"}


def odds_market(m: str) -> str:
    """Odds API key for an internal market name ("passing_yards" -> "player_pass_yds")."""
    return STREAK_MARKETS[m]["odds_key"]


def internal_market(odds_key: str) -> Optional[str]:
    """Internal market name for an Odds API key, None when it is not a streak market."""
    return _INTERNAL_BY_ODDS.get(odds_key)


def market_label(m: str) -> str:
    return STREAK_MARKETS[m]["label"]


def stat_value(row: Any, m: str) -> Optional[float]:
    """The market's number for one game (ORM row or mapping); None when a stat is missing."""
    total = 0.0
    for name in STREAK_MARKETS[m]["stat"]:
        v = row.get(name) if isinstance(row, Mapping) else getattr(row, name, None)
        if v is None:
            return None
        total += v
    return total


def position_group(position: Optional[str]) -> Optional[str]:
    """WR/TE/RB stay; QB -> QB; FB -> RB; anything else (K, OL, ...) has no group."""
    return _GROUPS.get((position or "").upper())
