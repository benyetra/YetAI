"""Pure arbitrage detector: quotes in, opportunity dicts out. No I/O."""

import os
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Optional

from app.services.odds_math import REFERENCE_ONLY_BOOKS, american_to_decimal

MARKETS = ("h2h", "spreads", "totals")
# Taker fee coefficient per exchange: fee per $1 contract bought at price p is rate * p * (1 - p).
# polymarket_us: 0.11 is its app/web tier 1 (docs.polymarket.us/fees, read 2026-12-10).
# kalshi: 0.07 is the commonly cited general rate, NOT confirmed from Kalshi's own schedule.
DEFAULT_BOOK_FEES = "kalshi:0.07,polymarket_us:0.11,polymarket:0.05"
# Books never used as a leg. Other jobs still store their quotes, so the poller's list alone is not enough.
DEFAULT_EXCLUDED_BOOKS = "betrivers,novig"


def excluded_books() -> frozenset:
    """ARB_EXCLUDED_BOOKS ("book,book"); unset uses DEFAULT_EXCLUDED_BOOKS, empty excludes none."""
    raw = os.getenv("ARB_EXCLUDED_BOOKS", DEFAULT_EXCLUDED_BOOKS)
    return frozenset(b.strip().lower() for b in raw.split(",") if b.strip())


def book_fees() -> dict:
    """ARB_BOOK_FEES ("book:rate,book:rate") -> {book: rate}; unset uses DEFAULT_BOOK_FEES."""
    out = {}
    for part in os.getenv("ARB_BOOK_FEES", DEFAULT_BOOK_FEES).split(","):
        book, _, rate = part.partition(":")
        if book.strip() and rate.strip():
            out[book.strip().lower()] = float(rate)
    return out


def net_decimal(decimal: float, rate: float) -> float:
    """Decimal odds after an exchange's taker fee: each $1 of payout costs p + rate*p*(1-p)."""
    # ponytail: ignores per-order cent rounding and volume rebates; matters only on tiny stakes
    p = 1 / decimal
    return 1 / (p + rate * p * (1 - p))


_ORDER = {"home": 0, "away": 1, "draw": 2, "over": 0, "under": 1}


@dataclass(frozen=True)
class Quote:
    sport_key: str
    event_id: str
    home_team: str
    away_team: str
    commence_time: datetime
    market: str
    line: Optional[float]
    outcome: str
    book: str
    price_american: int
    book_updated_at: Optional[datetime]
    last_seen_at: datetime


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def quotes_from_snapshots(rows: Iterable) -> list[Quote]:
    """Latest observation per (event_id, market, book) -> home/away or over/under quotes."""
    rows = [r for r in rows if r.market in MARKETS and not r.player_key]
    newest: dict = {}
    for r in rows:
        k = (r.event_id, r.market, r.book)
        if k not in newest or r.first_seen_at > newest[k]:
            newest[k] = r.first_seen_at
    out = []
    for r in rows:
        if r.first_seen_at != newest[(r.event_id, r.market, r.book)]:
            continue
        if r.market == "totals":
            sides = (("over", r.over_price), ("under", r.under_price))
        else:
            sides = (("home", r.home_price), ("away", r.away_price))
        for outcome, price in sides:
            if price is None:
                continue
            out.append(
                Quote(
                    sport_key=r.sport,
                    event_id=r.event_id,
                    home_team=r.home_team,
                    away_team=r.away_team,
                    commence_time=_utc(r.commence_time),
                    market=r.market,
                    line=r.line,
                    outcome=outcome,
                    book=r.book,
                    price_american=int(price),
                    book_updated_at=_utc(r.book_updated_at),
                    last_seen_at=_utc(r.last_seen_at),
                )
            )
    return out


def _label(q: Quote) -> str:
    if q.outcome == "draw":
        return "Draw"
    if q.market == "totals":
        return f"{q.outcome.capitalize()} {format(q.line, 'g')}"
    team = q.home_team if q.outcome == "home" else q.away_team
    if q.market == "spreads" and q.line is not None:
        point = q.line if q.outcome == "home" else -q.line
        return f"{team} {point:+g}"
    return team


def find_arbs(
    quotes: Iterable[Quote],
    now: datetime,
    *,
    max_age_s: Optional[float] = None,
    max_edge_pct: Optional[float] = None,
) -> list[dict]:
    if max_age_s is None:
        max_age_s = float(os.getenv("ARB_MAX_QUOTE_AGE_SECONDS", "600"))
    if max_edge_pct is None:
        max_edge_pct = float(os.getenv("ARB_MAX_EDGE_PCT", "15"))

    fees = book_fees()
    skip_books = REFERENCE_ONLY_BOOKS | excluded_books()

    def dec(q: Quote) -> float:
        return net_decimal(american_to_decimal(q.price_american), fees.get(q.book, 0.0))

    groups: dict = defaultdict(list)
    for q in quotes:
        if q.book in skip_books or q.commence_time <= now:
            continue
        if (now - q.last_seen_at).total_seconds() > max_age_s:
            continue
        line = None if q.line is None else round(q.line, 2)
        groups[(q.event_id, q.market, line)].append(q)

    found = []
    for (event_id, market, line), qs in groups.items():
        if market == "totals":
            required = ("over", "under")
        elif any(q.outcome == "draw" for q in qs):
            required = ("home", "away", "draw")
        else:
            required = ("home", "away")
        best = {}
        for q in sorted(qs, key=lambda q: (-dec(q), q.book)):
            best.setdefault(q.outcome, q)
        if any(o not in best for o in required):
            continue
        legs_q = [best[o] for o in required]
        decs = [dec(q) for q in legs_q]
        total = sum(1 / d for d in decs)
        if total >= 1:
            continue
        edge = round((1 / total - 1) * 100, 2)
        if edge <= 0 or edge > max_edge_pct:
            continue
        if len({q.book for q in legs_q}) == 1:
            continue
        legs = [
            {
                "outcome": q.outcome,
                "label": _label(Quote(**{**q.__dict__, "line": line})),
                "book": q.book,
                "price_american": q.price_american,
                # After fees: price_american is what the book shows, price_decimal what it pays.
                "price_decimal": round(d, 4),
                "fee_rate": fees.get(q.book, 0.0),
                "stake_pct": round((1 / d) / total * 100, 3),
                "book_updated_at": (
                    q.book_updated_at.isoformat() if q.book_updated_at else None
                ),
            }
            for q, d in zip(legs_q, decs)
        ]
        first = legs_q[0]
        found.append(
            {
                "dedupe_key": f"{event_id}|{market}|{'' if line is None else format(line, 'g')}|"
                + ",".join(sorted(f"{q.outcome}@{q.book}" for q in legs_q)),
                "sport_key": first.sport_key,
                "event_id": event_id,
                "home_team": first.home_team,
                "away_team": first.away_team,
                "commence_time": first.commence_time,
                "market": market,
                "line": line,
                "edge_pct": edge,
                "legs": legs,
            }
        )
    return sorted(found, key=lambda o: -o["edge_pct"])
