"""Sport-neutral "published line is sticky" logic. A prop first shown today keeps its
side/line/price/tier all day. Each run re-scores at the current line; the prop stays live (a copy of
the published row) while that still shows on the same side, else a withdrawn copy is carried with
the reason. Rows are dicts keyed by a caller-supplied prop key; ``earlier`` values are the
as-published pick objects (attribute access)."""

from __future__ import annotations

from .core import slim

SHOWN = ("qualified", "near_miss")
# Fields a carried copy forgets: they belong to the original grading/closing, not this run.
RESET = (
    "closing_line",
    "closing_price",
    "line_clv",
    "prob_clv",
    "actual_value",
    "result",
    "graded_at",
)


def carry_published(
    earlier,
    now_rows,
    *,
    cols,
    now_naive,
    run_at,
    lines_now,
    current_price,
    gone,
    stale_ids,
):
    """-> (carried, sticky, replaced).

    earlier       {key: published pick} (first live row of the day)
    now_rows      {key: this run's scored row dict}; mutated: a re-score that is not the published
                  row is stored as tier "none" with slim filters
    cols          column names to copy from the published pick
    lines_now     {key: line offered now}; key missing = nothing offered (no_line); value None = on
                  the board without a line (anytime TD)
    current_price callable(key, pick) -> current price at the published book (None if unknown)
    gone          callable(pick) -> True when the player is ruled out
    stale_ids     player ids whose box history is stale

    Withdraw reason precedence: ruled_out > no_line > stale_history > flipped
    (no_longer_qualifies) > line_moved > no_longer_qualifies.
    """
    carried, sticky, replaced = [], [], set()
    for key, p in earlier.items():
        if p.commence_time is not None and p.commence_time <= now_naive:
            continue  # game started
        cur = now_rows.get(key)
        line_now = lines_now.get(key)
        offered = (
            key in lines_now
        )  # a line-less prop (anytime TD) is offered with line None
        is_gone = gone(p)
        shown = cur is not None and cur["tier"] in SHOWN
        flipped = shown and cur["side"] != p.side
        row = {c_: getattr(p, c_) for c_ in cols}
        row.update({c_: None for c_ in RESET})
        row.update(
            run_at=run_at,
            current_line=line_now,
            current_price=None if is_gone else current_price(key, p),
        )
        if cur is not None:
            row["warnings"] = cur[
                "warnings"
            ]  # warnings track today's injury report only
        if shown and not flipped:
            row["withdrawn_reason"] = None
            sticky.append(row)
            if cur["line"] == p.line:
                replaced.add(key)  # identical to the published row: no second copy
        else:
            if is_gone:
                reason = "ruled_out"
            elif not offered:
                reason = "no_line"
            elif p.player_id in stale_ids:
                reason = "stale_history"
            elif flipped:
                reason = "no_longer_qualifies"  # the published side is gone
            elif (line_now is None) != (p.line is None) or (
                line_now is not None and abs(line_now - p.line) > 1e-9
            ):
                reason = "line_moved"
            else:
                reason = "no_longer_qualifies"
            row["withdrawn_reason"] = reason
            carried.append(row)
        if cur is not None and key not in replaced and cur["tier"] in SHOWN:
            # the run's own re-score stays for backtesting, but only the published row is shown
            cur.update(tier="none", near_miss_reason=None, filters=slim(cur["filters"]))
    return carried, sticky, replaced


def final_rows(carried, sticky, now_rows, replaced) -> list[dict]:
    """Carried/sticky rows go in with this run's own scored rows (tier none when a published row
    exists, so the API and record only ever see the published one)."""
    return carried + sticky + [r for k, r in now_rows.items() if k not in replaced]


def prune_unshown(db, model, scope, run_at, final, ruled_out=()) -> None:
    """Delete older ``none`` rows of ``scope`` (a list of filter clauses: the run's date/week) only
    where this run wrote a row for the same (player, market), or the player is now ruled out
    (``ruled_out`` = {(player, market)}: no stale All-props row for an Out player). A prop that
    stopped being scored because its game kicked off keeps its last unshown row, so All props,
    cards and grades survive.
    """
    keys = {(r["player_id"], r["market"]) for r in final} | set(ruled_out)
    old = db.query(model.id, model.player_id, model.market).filter(
        *scope, model.run_at < run_at, model.tier == "none"
    )
    ids = [i for i, pid, m in old if (pid, m) in keys]
    for k in range(0, len(ids), 500):
        db.query(model).filter(model.id.in_(ids[k : k + 500])).delete(
            synchronize_session=False
        )
