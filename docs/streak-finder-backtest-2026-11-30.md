# NBA Streak Finder backtest, 2025-11-15 to 2026-04-12

**Rules-based filter, not a proven edge.** Nothing here was tuned: config `streak-v1` (pass bar 0.90, near floor 0.80, minutes cutoff 10), the posted FanDuel (else modal-book) price, strictly point-in-time history (`game_date < D`). Void results (no box row or 0 minutes) are excluded from hit rate and units.

## Verdict on the PRD phase-1 gate

**Not met, and not demonstrable.** The gate is positive ROI for Qualified at the posted price, confirmed on the held-out month.

| mode | Qualified graded picks | ROI | held-out month |
|---|---|---|---|
| 5 filters (shipping config) | **0** (1 prop, void) | n/a | 0 graded, so cannot be confirmed |
| 4 filters (rollout phase 2) | 17 (10 hit, 7 miss) | +0.9% (Wilson hit rate 36%-78%) | 4 graded, 2-2, **-12.9%** |

Seventeen graded picks cannot distinguish +0.9% from -30%, the held-out month is negative, and the offline box copy is missing roughly a third of player-games (see Coverage), so most Qualified props could not be graded at all. Do not read the four-filter overall number as evidence of an edge.

## Setup

- Window 2025-11-15 to 2026-04-12 (140 days with lines, 9 without), held-out final 30 days (2026-03-14 to 2026-04-12), `--t-minus 360` (line at T-360 min before tip), markets rebounds and assists.
- 22,162 props scored (the same in both modes). Lines: 3,415 archived Odds API snapshots (T-600/T-360/T-5), 794k rows, loaded with the existing loader.
- Reproduce: see the end of this file.

## Headline: tiers (all days)

| mode | tier | props | per day | hit / miss / void | hit rate (Wilson 95%) | units | ROI | avg edge |
|---|---|---|---|---|---|---|---|---|
| 5-filter | qualified | 1 | 1.0 | 0 / 0 / 1 | n/a | 0.00 | n/a | 0.367 |
| 5-filter | near_miss | 1 | 1.0 | 1 / 0 / 0 | 100% (20.7%-100%) | +0.62 | +62.5% | 0.285 |
| 5-filter | none (everything else) | 22,160 | 158.3 | 8553 / 7938 / 5669 | 51.9% (51.1%-52.6%) | -1020.9 | -6.2% | -0.341 |
| 4-filter | qualified | 80 | 1.5 | 10 / 7 / 63 | 58.8% (36.0%-78.4%) | +0.16 | +0.9% | 0.364 |
| 4-filter | near_miss | 67 | 1.2 | 8 / 11 / 48 | 42.1% (23.1%-63.7%) | -4.96 | -26.1% | 0.316 |
| 4-filter | none | 22,015 | 157.2 | 8567 / 7889 / 5559 | 52.1% (51.3%-52.8%) | -1057.8 | -6.4% | -0.047 |

"Per day" is per day that had at least one prop in the tier. The untiered baseline (every scored prop, best side by L10) loses about 6% at the posted price: the book's vig, not an edge.

## Tier by market and side (4-filter; the 5-filter tiers have too few props to split)

| tier / group | props | hit / miss / void | hit rate (Wilson 95%) | units | ROI |
|---|---|---|---|---|---|
| qualified / rebounds | 37 | 8 / 4 / 25 | 66.7% (39.1%-86.2%) | +1.82 | +15.1% |
| qualified / assists | 43 | 2 / 3 / 38 | 40.0% (11.8%-76.9%) | -1.66 | -33.2% |
| qualified / over | 6 | 0 / 0 / 6 | n/a | 0.00 | n/a |
| qualified / under | 74 | 10 / 7 / 57 | 58.8% (36.0%-78.4%) | +0.16 | +0.9% |
| near_miss / rebounds | 35 | 4 / 7 / 24 | 36.4% (15.2%-64.6%) | -4.30 | -39.1% |
| near_miss / assists | 32 | 4 / 4 / 24 | 50.0% (21.5%-78.5%) | -0.67 | -8.4% |
| near_miss / over | 11 | 3 / 3 / 5 | 50.0% (18.8%-81.2%) | -0.65 | -10.8% |
| near_miss / under | 56 | 5 / 8 / 43 | 38.5% (17.7%-64.5%) | -4.32 | -33.2% |

Every cell is under 20 graded picks. The rebounds-vs-assists split is noise-sized.

## Held-out final 30 days

| mode | tier | props | hit / miss / void | hit rate (Wilson 95%) | units | ROI |
|---|---|---|---|---|---|---|
| 5-filter | qualified | 1 | 0 / 0 / 1 | n/a | 0.00 | n/a |
| 5-filter | near_miss | 0 | | | | |
| 5-filter | none | 3,791 | 1425 / 1384 / 982 | 50.7% (48.9%-52.6%) | -217.2 | -7.7% |
| 4-filter | qualified | 37 | 2 / 2 / 33 | 50.0% (15.0%-85.0%) | -0.52 | -12.9% |
| 4-filter | near_miss | 14 | 0 / 1 / 13 | 0% (0%-79.3%) | -1.00 | -100% |
| 4-filter | none | 3,741 | 1410 / 1394 / 937 | 50.3% (48.4%-52.1%) | -254.2 | -9.1% |

Before the held-out window, 4-filter qualified was 8-5 (61.5%, +5.2% ROI, 43 props); the held-out month reversed it, on four graded picks.

## Five vs four filters

| | 5 filters | 4 filters |
|---|---|---|
| Qualified props / 140 days | 1 | 80 |
| Near miss props | 1 | 67 |
| Qualified graded | 0 | 17 |

With the position filter the board is almost empty in this data. Reason (coverage below): the matchup filter could only be computed against a named opposing starter for 2.2% of props. Fallback "vs team" (56.5%) can never be Qualified, and the position filter was `off` (no usable data) for 41.3%, which the five-filter rules also cannot qualify. That is a property of this copy's position data, not a finding about the filter. In production, with position and starter data stored per game, it needs to be re-measured (see the runbook).

## Sensitivity on pass_bar (labelled, NOT a tuning result; nothing was changed)

Counts are graded picks (hit + miss). Qualified tier only, near floor held at 0.80.

| mode | pass_bar | graded (all) | hit rate | ROI | graded (held-out) | hit rate | ROI |
|---|---|---|---|---|---|---|---|
| 5-filter | 0.85 | 0 | n/a | n/a | 0 | n/a | n/a |
| 5-filter | 0.95 | 0 | n/a | n/a | 0 | n/a | n/a |
| 4-filter | 0.85 | 43 | 62.8% | +5.9% | 8 | 62.5% | +3.7% |
| 4-filter | 0.90 (config) | 17 | 58.8% | +0.9% | 4 | 50.0% | -12.9% |
| 4-filter | 0.95 | 2 | 0.0% | -100% | 1 | 0.0% | -100% |

Samples are far too small to pick a bar from. The bar stays at 0.90.

## Coverage

- Position filter on scored props (5-filter): direct (named opposing starter) 486 (2.2%), team fallback 12,525 (56.5%), off 9,151 (41.3%). 4-filter: off 100% by design.
- "No slot history -> this season only" rule: the copy has one season of box history before 2026-27, so no player had a prior-season slot and every matchup check used games from this season (plus earlier games vs that starter, which here exist only within 2025-26). The backtest does not implement the "changed position" edge case. I did not measure how much of the 2.2% direct share this rule cost; the min of 3 games vs one named starter within a single season is the likelier limit.
- Unmatched player names (never guessed): 771 prop-quotes, 12 distinct names.
- Skipped: no history or team 2,925; team not in game 1,048; line at/after tip 0.
- Void (no box row, or 0 minutes): 5,670 of 22,162 overall, but 63 of 80 four-filter qualified props. The evidence points to **missing box rows in the offline copy, not players sitting out**: over the window it averages 7.5 player rows per team-game (a full box has roughly 10-13), and e.g. Bub Carrington, a 25-40 minute starter, has no rows from 2025-11-17 to 2025-12-11. Gaps also thin the history the filters read, which can manufacture streaks (a player with a month missing looks like he has fewer, cleaner games). So the graded samples above are a biased subset of an incomplete history; treat every rate in this report as unreliable. The meaningful backtest is the one in the runbook: rerun this script on production snapshots and box scores once enough game days exist.

## Caveats

1. **Two markets only** (rebounds, assists): that is all the archive holds. Points, three-pointers, PRA, steals and blocks are untested.
2. **One season of box history in the copy** (2025-10-21 onward): "last 2 seasons" and the early-season L10 fill could not be exercised before 2025-26.
3. **Roster positions are current, not historical** (from the pre-2026-11-14 production snapshot). Players who moved or changed role carry today's position.
4. **Projected starters are approximated** from the opponent's previous game's starters, not a real projected lineup.
5. **Lines are the T-360 snapshot**, not the 12:00 ET line the live run uses.
6. **Box dates repaired for this run.** The offline box copy files most night games under the UTC date (legacy rows); production's ETL files by Eastern date. Left as is, 72% of props graded void. Scratch step `normalize_dates.py` re-dated 11,098 rows to the Eastern date using the archived tip times; 1,003 rows under ambiguous keys were left as they were, so some history and grading rows are still off by a day. Roster-name ids come from the dump's projection tables (names only).
7. `started`, `team_id` and `days_rest` were derived by streak-data's `fill_game_context` (starters = top five by minutes where the copy has no payload position).
8. Qualified sample sizes (17 graded, 4 in the held-out month) are far below anything that supports a conclusion. This is a rules-based filter, not a proven edge.

## Reproduce

Scratch worktree (branch `streak/scratch-backtest`, streak/engine plus streak-data's five commits; not part of any real branch). From the scratch `backend/`:

```bash
A=<repo>/.factory/streak-engine/artifacts/backtest
PYTHONPATH=. python $A/build_local_db.py      # copy offline.db, add columns, roster, odds, game context
python3 $A/load_names.py                       # player names for load_player_keys
DATABASE_URL=sqlite:///$A/local.db PYTHONPATH=. python $A/normalize_dates.py
DATABASE_URL=sqlite:///$A/local.db PYTHONPATH=. python scripts/nba_streak_backtest.py \
  --start 2025-11-15 --end 2026-04-12 --markets rebounds,assists --t-minus 360 \
  --holdout-days 30 --sensitivity 0.85,0.95 --out-dir $A/five            # add --four-filter, --out-dir $A/four
```

Raw outputs: `.factory/streak-engine/artifacts/backtest/{five,four}/` (CSV per prop and markdown).
