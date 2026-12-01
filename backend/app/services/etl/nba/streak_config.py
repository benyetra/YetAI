"""Streak Finder config (JSON) and feature flag. All thresholds live in streak_finder_config.json."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping, Optional

from app.services.etl.nba._fanduel_lines import PROP_MARKETS

logger = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).with_name("streak_finder_config.json")
SLOTS = ("PG", "SG", "SF", "PF", "C")
_MIN_GAME_KEYS = (
    "l10",
    "l10_early",
    "position",
    "season",
    "venue",
    "rest_b2b",
    "rest_rested",
)


@dataclass(frozen=True)
class StreakConfig:
    config_version: str
    pass_bar: float
    near_floor: float
    minutes_cutoff: float
    min_games: Mapping[str, int]
    history_seasons: int
    l10_window: int
    max_missed_team_games: int
    position_filter_enabled: bool
    default_book: str
    position_overrides: Mapping[str, str]
    ladder_offsets: tuple[int, ...]
    markets: tuple[str, ...]


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _num(raw: dict, key: str) -> float:
    v = raw.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{key} must be a number, got {v!r}")
    return float(v)


def _pos_int(raw: dict, key: str) -> int:
    v = raw.get(key)
    if not _is_int(v) or v <= 0:
        raise ValueError(f"{key} must be a positive integer, got {v!r}")
    return v


def _parse(raw: dict) -> StreakConfig:
    if not isinstance(raw, dict):
        raise ValueError("config must be a JSON object")
    version = raw.get("config_version")
    if not isinstance(version, str) or not version:
        raise ValueError("config_version must be a non-empty string")
    bar, floor = _num(raw, "pass_bar"), _num(raw, "near_floor")
    if not 0 < floor < bar <= 1:
        raise ValueError(f"need 0 < near_floor < pass_bar <= 1, got {floor} / {bar}")
    cutoff = _num(raw, "minutes_cutoff")
    if cutoff < 0:
        raise ValueError("minutes_cutoff must be >= 0")
    mg = raw.get("min_games")
    if not isinstance(mg, dict):
        raise ValueError("min_games must be an object")
    for k in _MIN_GAME_KEYS:
        if not _is_int(mg.get(k)) or mg[k] <= 0:
            raise ValueError(
                f"min_games.{k} must be a positive integer, got {mg.get(k)!r}"
            )
    overrides = raw.get("position_overrides")
    if not isinstance(overrides, dict):
        raise ValueError("position_overrides must be an object")
    for pid, slot in overrides.items():
        if slot not in SLOTS:
            raise ValueError(
                f"position_overrides[{pid!r}] must be one of {SLOTS}, got {slot!r}"
            )
    offsets = raw.get("ladder_offsets")
    if (
        not isinstance(offsets, list)
        or not offsets
        or not all(_is_int(o) for o in offsets)
    ):
        raise ValueError("ladder_offsets must be a non-empty list of integers")
    markets = raw.get("markets")
    if not isinstance(markets, list) or not markets:
        raise ValueError("markets must be a non-empty list")
    unknown = [m for m in markets if m not in PROP_MARKETS]
    if unknown:
        raise ValueError(f"unknown markets {unknown}; allowed {sorted(PROP_MARKETS)}")
    enabled = raw.get("position_filter_enabled")
    if not isinstance(enabled, bool):
        raise ValueError("position_filter_enabled must be a boolean")
    book = raw.get("default_book")
    if not isinstance(book, str) or not book:
        raise ValueError("default_book must be a non-empty string")
    return StreakConfig(
        config_version=version,
        pass_bar=bar,
        near_floor=floor,
        minutes_cutoff=cutoff,
        min_games=dict(mg),
        history_seasons=_pos_int(raw, "history_seasons"),
        l10_window=_pos_int(raw, "l10_window"),
        max_missed_team_games=_pos_int(raw, "max_missed_team_games"),
        position_filter_enabled=enabled,
        default_book=book,
        position_overrides=dict(overrides),
        ladder_offsets=tuple(offsets),
        markets=tuple(markets),
    )


def _load(path: Path) -> StreakConfig:
    with open(path, encoding="utf-8") as fh:
        return _parse(json.load(fh))


@lru_cache(maxsize=1)
def _default() -> StreakConfig:
    return _load(DEFAULT_PATH)


def load_config(path: Optional[str | Path] = None) -> StreakConfig:
    """Default path is cached; an explicit path is read and validated every call."""
    return _default() if path is None else _load(Path(path))


_OFF = {"", "0", "false", "no", "off"}
_ALL = {"1", "true", "yes", "all"}


def streak_flag() -> str:
    """'off' | 'admin' | 'all' from NBA_STREAK_FINDER_ENABLED."""
    v = os.environ.get("NBA_STREAK_FINDER_ENABLED", "").strip().lower()
    if v in _OFF:
        return "off"
    if v == "admin":
        return "admin"
    if v in _ALL:
        return "all"
    logger.warning("NBA_STREAK_FINDER_ENABLED=%r not recognised; treating as off", v)
    return "off"


# Picks, config and the API use internal market names ("points"); odds_line_snapshots stores the
# Odds API keys ("player_points"). Every crossing of that boundary goes through these two.
_INTERNAL_BY_ODDS = {v: k for k, v in PROP_MARKETS.items()}


def odds_market(market: str) -> str:
    """Odds API snapshot key for an internal market name ("points" -> "player_points")."""
    return PROP_MARKETS[market]


def internal_market(odds_key: str) -> Optional[str]:
    """Internal market name for an Odds API snapshot key, None when not a streak market."""
    return _INTERNAL_BY_ODDS.get(odds_key)
