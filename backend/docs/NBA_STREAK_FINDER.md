# NBA Streak Finder

A **rules-based filter, not a proven edge.** It lists NBA player props (FanDuel line of record) whose
historical hit rate clears a bar in five independent slices. It shows prices, sample sizes and its own
graded record plainly. It does not feed auto-pick. Backtest and caveats:
`docs/streak-finder-backtest-2026-11-30.md`.

## The rules

A **hit** is strict over/under against the line; a push is dropped from hits and games; games under the
minutes cutoff are excluded (shown greyed on the card). PRA = pts + reb + ast. Both sides are scored;
the kept side has the higher L10 rate (tie: higher minimum rate, then over).

Five filters, each hits/games over its own pool:

| key | pool | min games |
|---|---|---|
| `l10` | last 10 counted games (this season, then last; early-season fill flagged) | 10 (8 early season) |
| `position` | games vs tonight's projected opposing starter at the player's slot (fallback "vs team") | 3 |
| `season` | this season | 10 |
| `venue` | this season, same home/away | 5 |
| `rest` | this season, same rest state (`days_rest == 1` is back-to-back; else rested) | b2b 3, rested 5 |

Informational sixth result `position_all` (every opposing starter at that slot this season) never affects tier or rank.

Rules worth knowing:
- **Matchup history** = games against tonight's projected opposing starter, this season plus the last `history_seasons - 1`. It is restricted to the player's current slot only on positive evidence: slot data in this season AND an earlier season, with different modal slots. With no slot data, or data in only one season, he is assumed unchanged and all seasons count (note is just "vs F. Last").
- **Projected five** = expected minutes when `pred_player_expected_minutes` has the player; otherwise trailing 5-game average minutes (then started rate, then player id). The backtest derives it the same way from box rows before each date. Roster positions are today's, not historical.
- **L10** takes the last 10 decided (non-push) games, extending past pushes.
- A filter with 0 games in scope (e.g. first back-to-back of the season tonight) makes the prop tier `none`.
- Withdrawn reasons emitted: `line_moved`, `ruled_out`, `no_line`, `no_longer_qualifies`. `postponed` is not emitted (no reliable signal in append-only snapshots); grading voids picks for postponed games (no box row).

- **Stale-history guard.** Before scoring, a player is skipped when his team has played `max_missed_team_games` (5) or more games after his newest box row. Team game dates come from other players' box rows that carry his `team_id`, strictly before today. Run and backtest share `streak_finder.stale_history`. A player with no rows is handled separately (no history = no pick).
  - The run counts these as `stale_history` and logs their names at WARNING. **A nonzero `stale_history` signals an ETL gap**: the box ETL silently stopped storing that player (name resolution, team mapping), so his history is frozen and his picks would later void. Check the box ETL for those names before trusting the board.
  - Known, deliberate cost: a player returning from a real absence of 5+ team games is skipped until his first game back is stored.

Tiers: **Qualified** = all five at or above `pass_bar` with enough games and no vs-team fallback.
**Near Miss** = exactly one of: one filter at 80-90% (`rate_short`); one filter short of its minimum games
(`low_sample`); the position filter on the vs-team fallback at 90%+ (`team_fallback`); L10 at 8/10 (`l10_8of10`).
Anything else is `none`. Early season, the season filter cannot count toward Qualified before 10 games.
Warnings (`questionable`, `doubtful`, `minutes_restriction`, `early_season`) never remove a pick.
Rank: lowest filter rate desc, then edge (lowest rate minus implied probability of the price), then total games.

## Config (`backend/app/services/etl/nba/streak_finder_config.json`, loader `streak_config.py`)

| key | default | meaning |
|---|---|---|
| `config_version` | `streak-v1` | saved on every pick |
| `pass_bar` | 0.90 | rate needed to pass a filter |
| `near_floor` | 0.80 | lowest rate that is a near miss |
| `minutes_cutoff` | 10 | games under this are excluded |
| `min_games.l10` / `l10_early` | 10 / 8 | L10 minimum (normal / early season) |
| `min_games.position` / `season` / `venue` | 3 / 10 / 5 | per filter |
| `min_games.rest_b2b` / `rest_rested` | 3 / 5 | rest filter, per state |
| `history_seasons` | 3 | this season plus two earlier |
| `l10_window` | 10 | games in the L10 filter |
| `max_missed_team_games` | 5 | stale-history guard: team games after the player's newest row at which he is skipped |
| `position_filter_enabled` | true | false = four-filter mode, position status `off` |
| `default_book` | `fanduel` | line of record |
| `position_overrides` | `{}` | `{player_id: slot}` manual slot fixes |
| `ladder_offsets` | -3..3 | card ladder around the line |
| `markets` | 7 markets | points, rebounds, assists, three_pt_made, pra, steals, blocks |

Never hard-code a threshold elsewhere; change the file and bump `config_version`.

## Flags

| `NBA_STREAK_FINDER_ENABLED` | pipeline task | API |
|---|---|---|
| unset / `0` | no-ops (`{"status": "disabled"}`) | 404 `{"detail": "streak_finder_disabled"}` for everyone |
| `admin` | runs | admins only; others get the same 404 |
| `1` / `true` / `all` | runs | paid tiers (403 free tier); admins always |

Anonymous callers get 401 whatever the flag says (auth runs before the flag check, so the flag is not revealed); the 404 only reaches authenticated users.

Frontend link: `NEXT_PUBLIC_NBA_STREAK_FINDER_UI` (off by default; admins always see the link).
One function, `streak_flag()` in `streak_config.py`, serves the task and the API.

## Schedule

- Last phase (`streak_finder`, non-critical) of `NBA_PHASES` and `NBA_PREGAME_PHASES` in `app/tasks/etl_pipeline.py`: re-scores after each refresh, withdraws, grades.
- Beat `nba-streak-finder` at 10:30 ET (board ready by 11:00); listed in `PIPELINE_ENQUEUE_CATALOG` so admins can move, disable or fire it. No Odds API credits.
- Task: `app.tasks.etl_pipeline.nba.streak_finder`; `streak_finder.run(now=None, *, grade=True)`. Idempotent; never raises into the pipeline.

## Endpoints (`/api/v1/nba/streaks`, `app/api/v1/nba_streaks.py`)

- `GET /?date=&tier=qualified|near_miss&market=&side=over|under&min_price=-250` board (latest run; past dates show each published pick at its newest row, graded when settled; withdrawn picks last).
- `GET /{pick_id}` card: pick, game log, ladder, matchup games.
- `GET /record?days=30` graded record by tier and market.

Routes are plain `def` (threadpool, like predictions). Responses use a per-process TTL cache (5 min): board keyed by date + latest `run_at` + filters; record keyed by days + end date, and the board's 30-day header reuses the `days=30` record entry. The record query loads only the columns it needs.
The card's `rank` is the board's rank for that pick (same newest-row-per-(player, market) set at the date's latest run, same ordering, one light column query); lines/ladder prices read snapshots through `streak_config.odds_market` (internal market -> Odds API key).
Full shapes: `docs/api/openapi*.json`.

## Grading and the record

- `pred_nba_streak_picks` holds one row per (game_date, player, market, run_at). Withdrawals carry the published line/price/tier plus a `withdrawn_reason`.
- Grading (in `run`, or alone) fills `actual_value` and `result` hit/miss/push at the row's own line and side. **Void** = no box row (or 0 minutes) once the date is a day past: did not play or postponed. Stays ungraded while the game could be pending. Re-grading is idempotent.
- CLV: `closing_line`, `closing_price`, `line_clv`, `prob_clv` via `closing_quotes` + `prop_clv.clv_vs_close`.
- **Record counting (first-published rule):** one entry per (game_date, player, market), the first run that published it as qualified or near miss, at that run's line, price and tier. A pick later withdrawn still counts at its first line. Voids are excluded. `hit_rate = hits / (hits + misses)`; units at 1u via `odds_math.units_for_result`; `roi = units / (hits + misses + pushes)`.

## Go-live runbook

**Deploy order (read first).** `RecentGames` maps four new columns, so every query on
`pred_recent_games` (box-score ETL, every NBA projector, grading) fails until migration
`20261130_recent_games_streak_cols` has run. In this repo migrations reach production through
`.github/workflows/railway-production-deploy.yml`: on a push to `main` touching `backend/**` (or
`workflow_dispatch`) its `migrate` job runs `alembic upgrade head` against the Railway database, and
`deploy-api` (API + celery-worker `railway up`) has `needs: migrate`, so the new code is only deployed
after the migrations succeed (same mechanism as #191; see `docs/build-2026-11-18.md` "Deploy order").
`railway.json` has no release command, so nothing else migrates. Therefore:
- Merge through that workflow only. No manual `railway up`, no service redeploy of a new image, no
  Railway dashboard GitHub auto-deploy of this commit before the migrate job has finished (if the
  Railway services are set to auto-deploy from GitHub, turn that off for this merge or migrate first).
- If deploying any other way, run the migrations against production **before** merging:
  `cd backend && DATABASE_URL="$(python3 scripts/resolve_railway_database_url.py)" alembic upgrade head`
  (safe ahead of the code: nullable columns and a new table only; old code ignores them).
- The migrations use a 5 s lock timeout; merge outside the NBA refresh windows (03:30, 10:30, 12:00,
  17:00, 18:30 ET) so a held lock does not fail the deploy.

1. Merge via the deploy workflow; confirm the `migrate` job log shows `alembic current` =
   `20261130_nba_streak_picks` (adds `pred_recent_games` columns `team_id`, `started`, `days_rest`,
   `position`, and the `pred_nba_streak_picks` table).
2. Backfill the context columns: `PYTHONPATH=. python scripts/nba_streak_backfill.py` (dry run, default), then `--apply` (optionally `--since YYYY-MM-DD`). It fills NULL columns only, so a stored value never moves and reruns change 0 rows; `--recompute` (with `--apply`) rewrites values that differ. The ETL fill is scoped to the dates it just wrote.
3. Set `NBA_STREAK_FINDER_ENABLED=admin`; deploy.
4. Check the board as an admin by 11:00 ET: games present, lines recent, positions/starters sensible, no unmatched-name spike in logs.
5. Once enough days have accumulated, backtest on prod snapshots (below). Review the record endpoint honestly; do not tune to it.
6. Set `NBA_STREAK_FINDER_ENABLED=1` and the frontend flag `NEXT_PUBLIC_NBA_STREAK_FINDER_UI`.

Rollback: set the flag to `0` (the table stays; nothing else changes).

## Rerun the backtest

```bash
cd backend
DATABASE_URL=<local db> PYTHONPATH=. python scripts/nba_streak_backtest.py \
  --start 2025-11-15 --end 2026-04-12 --markets rebounds,assists --t-minus 360 \
  --holdout-days 30 --sensitivity 0.85,0.95 --out-dir /tmp/streak [--four-filter] [--config PATH]
```

It needs `team_id`/`started` filled (run the backfill first) and `odds_line_snapshots`. Non-local hosts are
refused unless `--i-mean-production` is passed (sqlite file URLs count as local). Use `--line-time 12:00`
(default) instead of `--t-minus` to mirror the live line. Output is a CSV plus a markdown report per run.
