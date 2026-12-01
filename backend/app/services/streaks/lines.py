"""Sport-neutral line/price picking over odds-snapshot rows (``.book .line .over_price
.under_price``). ``side`` is "over" or "under"."""

from __future__ import annotations

import statistics
from collections import Counter
from typing import Optional

from app.services import odds_math


def gap(r) -> float:
    """How far a two-sided quote is from even (smaller = more central)."""
    if r.over_price and r.under_price:
        return abs(
            odds_math.american_to_prob(r.over_price)
            - odds_math.american_to_prob(r.under_price)
        )
    return float("inf")


def offerable(obs):
    skip = odds_math.REFERENCE_ONLY_BOOKS | odds_math.consensus_only_books()
    return [r for r in obs if r.book not in skip and r.line is not None]


def line_of_record(obs, default_book: str):
    """-> (line, the default book's row or None); None line when nothing is offerable."""
    fd = [r for r in obs if r.book == default_book and r.line is not None]
    if fd:
        row = min(fd, key=lambda r: (gap(r), r.line))
        return row.line, row
    off = offerable(obs)
    if not off:
        return None, None
    counts = Counter(r.line for r in off)
    top = max(counts.values())
    med = statistics.median(r.line for r in off)
    line = min(
        (ln for ln, n in counts.items() if n == top), key=lambda ln: (abs(ln - med), ln)
    )
    return line, None


def price_for(row, side: str) -> Optional[int]:
    return row.over_price if side == "over" else row.under_price


def current_price(obs, line, book: Optional[str], side: str) -> Optional[int]:
    """Newest price on the published side at the published book (its current line)."""
    rows = [r for r in obs if r.book == book and r.line is not None]
    if not rows:
        return None
    r = min(rows, key=lambda r: (r.line != line, gap(r), r.line))
    return price_for(r, side) or None


def book_of_record(obs, line, default_row, side: str):
    """-> (book, price) of record for the kept side."""
    if default_row is not None:
        return default_row.book, price_for(default_row, side) or None
    priced = [r for r in offerable(obs) if r.line == line and price_for(r, side)]
    if not priced:
        return None, None
    best = max(
        priced,
        key=lambda r: (
            odds_math.american_to_decimal(price_for(r, side)),
            tuple(-ord(ch) for ch in r.book),
        ),
    )
    return best.book, price_for(best, side)


def best_at_line(obs, line, side: str):
    """Best quote across books at exactly ``line`` (None when nobody has the side priced)."""
    return odds_math.best_quote(
        [
            odds_math.Quote(r.book, r.line, r.over_price, r.under_price)
            for r in obs
            if r.line == line
        ],
        "o" if side == "over" else "u",
    )
