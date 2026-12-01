"""Map free-text positions to lineup slots (PG/SG/SF/PF/C) for the Streak Finder.

Pure helpers, no DB. ``position_slots`` says which slots a position text can fill;
``assign_lineup_slots`` gives one team's starters one distinct slot each, deterministically.
"""

from __future__ import annotations

SLOTS = ("PG", "SG", "SF", "PF", "C")

_WORDS = {
    "GUARD": "G",
    "FORWARD": "F",
    "CENTER": "C",
    "POINT GUARD": "PG",
    "SHOOTING GUARD": "SG",
    "SMALL FORWARD": "SF",
    "POWER FORWARD": "PF",
}
_COARSE = {
    "G": ("PG", "SG"),
    "F": ("SF", "PF"),
    "G-F": ("SG", "SF"),
    "F-G": ("SG", "SF"),
    "F-C": ("PF", "C"),
    "C-F": ("C", "PF"),
}


def position_slots(position_text: str | None) -> tuple[str, ...]:
    """Slots a position can fill, most likely first; unknown text -> ()."""
    text = " ".join(str(position_text or "").upper().split())
    text = _WORDS.get(text, text)
    if text in SLOTS:
        return (text,)
    if text in _COARSE:
        return _COARSE[text]
    parts = text.split("-")
    if len(parts) == 2 and parts[0] != parts[1] and all(p in SLOTS for p in parts):
        return tuple(parts)
    return ()


def _rate(player: dict, key: str) -> float:
    minutes = player.get("minutes") or 0
    return (player.get(key) or 0) / minutes if minutes > 0 else 0.0


def assign_lineup_slots(
    players: list[dict], overrides: dict[int, str] | None = None
) -> dict[int, str]:
    """{player_id: slot}, each slot used at most once.

    players: [{'player_id', 'position', 'minutes', 'assists', 'rebounds'}] for one team.
    Order: overrides, then exact-position players, then the rest (guards by assists per
    minute, forwards/bigs by rebounds per minute; the bigger rate takes the bigger slot).
    Only the first 5 players by minutes are considered; pass one team's five starters.
    Clashing positions (three 'C') still get distinct slots, nearest first.
    """
    top = sorted(players, key=lambda p: (-(p.get("minutes") or 0), p["player_id"]))[:5]
    by_id = {p["player_id"]: p for p in top}
    out: dict[int, str] = {}
    for pid, slot in (overrides or {}).items():
        if pid in by_id and slot in SLOTS and slot not in out.values():
            out[pid] = slot

    # Exact positions: one claimant per slot, the one with more minutes (top is minutes-sorted).
    for p in top:
        slots = position_slots(p.get("position"))
        if (
            p["player_id"] not in out
            and len(slots) == 1
            and slots[0] not in out.values()
        ):
            out[p["player_id"]] = slots[0]

    rest = [p for p in top if p["player_id"] not in out]

    def is_guard(p):
        slots = position_slots(p.get("position"))
        return bool(slots) and slots[0] in ("PG", "SG")

    # Guards first (assists/min, high -> PG), then everyone else (rebounds/min, high -> C).
    guards = sorted(
        (p for p in rest if is_guard(p)),
        key=lambda p: (-_rate(p, "assists"), p["player_id"]),
    )
    bigs = sorted(
        (p for p in rest if not is_guard(p)),
        key=lambda p: (-_rate(p, "rebounds"), p["player_id"]),
    )
    for group, order in ((guards, SLOTS), (bigs, SLOTS[::-1])):
        for p in group:
            free = [s for s in order if s not in out.values()]
            if not free:
                break
            wanted = [s for s in free if s in position_slots(p.get("position"))]
            if wanted:
                out[p["player_id"]] = wanted[0]
                continue
            # No listed slot is free: nearest free slot to the first listed one (unknown
            # position: the best end of the order for that group).
            slots = position_slots(p.get("position"))
            home = SLOTS.index(slots[0]) if slots else SLOTS.index(order[0])
            out[p["player_id"]] = min(
                free, key=lambda s: (abs(SLOTS.index(s) - home), SLOTS.index(s))
            )
    return out
