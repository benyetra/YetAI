# odds_line_snapshots retention

`odds_line_snapshots` keeps every quote change from every Odds API fetch, and the arbitrage
poller adds to it every 5 minutes. Nothing ever removed rows, so it grows without limit.

## What the prune keeps

For games older than `ODDS_SNAPSHOT_KEEP_DAYS` (default 45, never below 35), each
(event, market, player, book) keeps:

- the **opening** observation (earliest held), and
- the **closing** observation (latest first seen before `commence_time`; the latest held
  when the start time is unknown).

Everything in between is deleted. Rows seen in the same fetch (alternate lines) stay or go
together. Games inside the window are never touched.

## Why 45 days

- Daily model review and its shadow section read every observation of the last 30 days
  (`MODEL_WINDOW_DAYS`, `SHADOW_WINDOW_DAYS`); fair-price grading reads 7.
- The record gate grades on the `best_price` stored on each prediction row, so it does not
  re-read old quotes.
- Closing-line value keeps working forever: the close is kept.

What is lost past the window: the quote "in effect at time T" for times between open and
close (`rows_at` / `quotes_at`). That affects Streak Finder cards for past dates and the
streak backtest scripts, which will see the opening quote instead of the T-minus quote.

## Turning it on

1. Dry run against production (from `backend/`, `DATABASE_URL` set):
   `PYTHONPATH=. .venv/bin/python scripts/prune_odds_snapshots.py`
2. If the counts look right, run once with `--apply` (or let the daily task do it).
3. Set `ODDS_SNAPSHOT_PRUNE_ENABLED=true` on the beat service (celery-worker). The
   `odds-snapshots-prune` beat entry runs daily at 04:45 ET and re-checks the 14 days
   before the cutoff so missed runs catch up.

## Disk space

Deleting rows frees space **inside** Postgres for reuse (autovacuum), so the table stops
growing; it does not shrink the Railway volume. Giving disk back needs `VACUUM FULL` (or
pg_repack), which locks the table while it runs and pauses arbitrage and boards that read
it. That is a separate, manual decision.
