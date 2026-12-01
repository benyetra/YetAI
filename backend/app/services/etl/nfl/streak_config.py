"""NFL Streak Finder config (JSON) and feature flag. Thresholds live in nfl_streak_finder_config.json."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping, Optional

from app.services.etl.nba.streak_config import _is_int, _num, _pos_int
from app.services.etl.nfl.streak_markets import STREAK_MARKETS

logger = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).with_name("nfl_streak_finder_config.json")
_MIN_GAME_KEYS = (
    "l10",
    "l10_early",
    "position",
    "season",
    "venue",
    "rest_short",
    "rest_normal",
    "rest_long",
)


@dataclass(frozen=True)
class NFLStreakConfig:
    config_version: str
    pass_bar: float
    near_floor: float
    snap_share_cutoff: float
    min_games: Mapping[str, int]
    rest_short_max: int
    rest_long_min: int
    history_seasons: int
    l10_window: int
    defense_tier_min_week: int
    tier_thirds: tuple[int, int, int]
    max_missed_team_games: int
    position_filter_enabled: bool
    default_book: str
    ladder: Mapping[str, tuple[float, ...]]  # per market: yardage offsets, or TD rungs
    markets: tuple[str, ...]


def _numbers(v, what: str) -> tuple[float, ...]:
    ok = (
        isinstance(v, list)
        and v
        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
    )
    if not ok:
        raise ValueError(f"{what} must be a non-empty list of numbers")
    return tuple(v)


def _parse(raw: dict) -> NFLStreakConfig:
    if not isinstance(raw, dict):
        raise ValueError("config must be a JSON object")
    version = raw.get("config_version")
    if not isinstance(version, str) or not version:
        raise ValueError("config_version must be a non-empty string")
    bar, floor = _num(raw, "pass_bar"), _num(raw, "near_floor")
    if not 0 < floor < bar <= 1:
        raise ValueError(f"need 0 < near_floor < pass_bar <= 1, got {floor} / {bar}")
    cutoff = _num(raw, "snap_share_cutoff")
    if not 0 <= cutoff <= 1:
        raise ValueError("snap_share_cutoff must be between 0 and 1")
    mg = raw.get("min_games")
    if not isinstance(mg, dict):
        raise ValueError("min_games must be an object")
    for k in _MIN_GAME_KEYS:
        if not _is_int(mg.get(k)) or mg[k] <= 0:
            raise ValueError(
                f"min_games.{k} must be a positive integer, got {mg.get(k)!r}"
            )
    rd = raw.get("rest_days")
    if not isinstance(rd, dict):
        raise ValueError("rest_days must be an object")
    short_max, long_min = rd.get("short_max"), rd.get("long_min")
    if not (_is_int(short_max) and _is_int(long_min) and 0 < short_max < long_min):
        raise ValueError("rest_days needs integers with 0 < short_max < long_min")
    thirds = raw.get("tier_thirds")
    if (
        not isinstance(thirds, list)
        or len(thirds) != 3
        or not all(_is_int(t) and t > 0 for t in thirds)
        or sum(thirds) != 32
    ):
        raise ValueError("tier_thirds must be three positive integers summing to 32")
    markets = raw.get("markets")
    if not isinstance(markets, list) or not markets:
        raise ValueError("markets must be a non-empty list")
    unknown = [m for m in markets if m not in STREAK_MARKETS]
    if unknown:
        raise ValueError(f"unknown markets {unknown}; allowed {sorted(STREAK_MARKETS)}")
    lad = raw.get("ladder")
    if not isinstance(lad, dict):
        raise ValueError("ladder must be an object")
    ladder: dict[str, tuple[float, ...]] = {}
    for m in markets:
        if m not in lad:
            raise ValueError(f"ladder.{m} is missing")
        entry = lad[m]
        if (
            STREAK_MARKETS[m]["fixed_line"] is not None
        ):  # fixed-line market: rungs, no offsets
            if not isinstance(entry, dict):
                raise ValueError(f"ladder.{m} must be an object with 'rungs'")
            ladder[m] = _numbers(entry.get("rungs"), f"ladder.{m}.rungs")
        else:
            ladder[m] = _numbers(entry, f"ladder.{m}")
    enabled = raw.get("position_filter_enabled")
    if not isinstance(enabled, bool):
        raise ValueError("position_filter_enabled must be a boolean")
    book = raw.get("default_book")
    if not isinstance(book, str) or not book:
        raise ValueError("default_book must be a non-empty string")
    return NFLStreakConfig(
        config_version=version,
        pass_bar=bar,
        near_floor=floor,
        snap_share_cutoff=cutoff,
        min_games=dict(mg),
        rest_short_max=short_max,
        rest_long_min=long_min,
        history_seasons=_pos_int(raw, "history_seasons"),
        l10_window=_pos_int(raw, "l10_window"),
        defense_tier_min_week=_pos_int(raw, "defense_tier_min_week"),
        tier_thirds=tuple(thirds),
        max_missed_team_games=_pos_int(raw, "max_missed_team_games"),
        position_filter_enabled=enabled,
        default_book=book,
        ladder=ladder,
        markets=tuple(markets),
    )


def _load(path: Path) -> NFLStreakConfig:
    with open(path, encoding="utf-8") as fh:
        return _parse(json.load(fh))


@lru_cache(maxsize=1)
def _default() -> NFLStreakConfig:
    return _load(DEFAULT_PATH)


def load_config(path: Optional[str | Path] = None) -> NFLStreakConfig:
    """Default path is cached; an explicit path is read and validated every call."""
    return _default() if path is None else _load(Path(path))


_OFF = {"", "0", "false", "no", "off"}
_ALL = {"1", "true", "yes", "all"}


def streak_flag() -> str:
    """'off' | 'admin' | 'all' from NFL_STREAK_FINDER_ENABLED (default off)."""
    v = os.environ.get("NFL_STREAK_FINDER_ENABLED", "").strip().lower()
    if v in _OFF:
        return "off"
    if v == "admin":
        return "admin"
    if v in _ALL:
        return "all"
    logger.warning("NFL_STREAK_FINDER_ENABLED=%r not recognised; treating as off", v)
    return "off"
