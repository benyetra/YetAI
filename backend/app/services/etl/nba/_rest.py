"""Rest between a player's games, one definition for every NBA module.

days_rest is the plain date difference to the player's previous game, so consecutive nights
give 1 (a back-to-back) — the same number ``_feature_engineering`` uses for ``is_b2b``.
"""

from __future__ import annotations

from datetime import date


def days_rest(game_date: date, previous_game_date: date | None) -> int | None:
    """Days since the previous game; None when there is no previous game."""
    if previous_game_date is None:
        return None
    return (game_date - previous_game_date).days


def rest_state(days_rest: int | None) -> str:
    """'b2b' for a second night in a row, else 'rested' (including unknown / first game)."""
    return "b2b" if days_rest == 1 else "rested"
