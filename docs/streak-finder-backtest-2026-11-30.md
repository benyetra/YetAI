# NBA Streak Finder backtest (2025-11-15 to 2026-04-12), round 2

Rules-based filter, not a proven edge. Nothing here was tuned: the config (`streak-v1`, pass bar 0.90,
near floor 0.80) is unchanged and every number is at the posted FanDuel-first price. Code: streak/engine at
25bc0204 (incl. the point-in-time projected five and the position-history rule). Markets: rebounds + assists
(all the odds archive holds). Lines at T-360 min before tip. Held-out month = last 30 days (2026-03-14..04-12).
"Per day" divides by the 140 days that had lines. Units are 1u stakes; ROI = units / graded (hit+miss+push).

## Headline (all days)

| mode | tier | props | per day | graded | hit-miss-push-void | hit rate (Wilson 95%) | units | ROI | avg edge |
|---|---|---|---|---|---|---|---|---|---|
| 5-filter | Qualified | 1 | 0.01 | 0 | 0-0-0-1 | - | 0.00 | - | 0.367 |
| 5-filter | Near Miss | 1 | 0.01 | 1 | 1-0-0-0 | 100% (21%-100%) | +0.62 | +62.5% | 0.285 |
| 4-filter | Qualified | 80 | 0.57 | 17 | 10-7-0-63 | 58.8% (36%-78%) | +0.16 | +0.9% | 0.364 |
| 4-filter | Near Miss | 67 | 0.48 | 19 | 8-11-0-48 | 42.1% (23%-64%) | -4.96 | -26.1% | 0.316 |
| all other props | none | ~22,000 | ~157 | ~16,470 | ~8,560-7,910-0-5,600 | 52.0% (51%-53%) | -1,040 | -6.3% | n/a |

(The "other props" row is the no-tier baseline; its ROI is the vig.) The 4-filter "per day" is lower than t6's 1.5 because t6 divided by days that had a
qualified prop; this table divides by all 140 line-days.

## Held-out month (2026-03-14..04-12, 29 days with lines)

| mode | tier | props | graded | hit-miss-push-void | hit rate (Wilson 95%) | units | ROI |
|---|---|---|---|---|---|---|---|
| 5-filter | Qualified | 1 | 0 | 0-0-0-1 | - | 0.00 | - |
| 5-filter | Near Miss | 0 | 0 | - | - | - | - |
| 4-filter | Qualified | 37 | 4 | 2-2-0-33 | 50.0% (15%-85%) | -0.52 | -12.9% |
| 4-filter | Near Miss | 14 | 1 | 0-1-0-13 | 0% (0%-79%) | -1.00 | -100% |

## Gate (PRD phase 1: Qualified positive ROI at the posted price, confirmed on the held-out month)

**Not demonstrable.** 5-filter: one Qualified prop in 140 days, and it voided. 4-filter: Qualified is +0.9% ROI on
17 graded picks (Wilson 36-78%), and the held-out month is -12.9% on 4 graded picks. Neither supports "met" or
"not met" as a statement about the filter: 79% of 4-filter Qualified props (63 of 80) could not be graded because
the box copy has no row for the player that night (see Coverage). A sample of 17 (4) cannot separate +0.9% from
the -6% vig baseline.

## By market and side (4-filter; 5-filter has only the two props above)

| group | props | graded | hit-miss-push-void | hit rate | units | ROI |
|---|---|---|---|---|---|---|
| Qualified rebounds under | 31 | 12 | 8-4-0-19 | 66.7% (39%-86%) | +1.82 | +15.1% |
| Qualified rebounds over | 6 | 0 | 0-0-0-6 | - | 0 | - |
| Qualified assists under | 43 | 5 | 2-3-0-38 | 40.0% (12%-77%) | -1.66 | -33.2% |
| Near Miss rebounds under | 32 | 8 | 3-5-0-24 | 37.5% (14%-69%) | -2.99 | -37.3% |
| Near Miss rebounds over | 3 | 3 | 1-2-0-0 | 33.3% | -1.31 | -43.7% |
| Near Miss assists under | 24 | 5 | 2-3-0-19 | 40.0% | -1.33 | -26.7% |
| Near Miss assists over | 8 | 3 | 2-1-0-5 | 66.7% | +0.66 | +22.2% |
| baseline over (no tier) | 10,323 | 7,782 | 3,874-3,908 | 49.8% | -731 | -9.4% |
| baseline under (no tier) | 11,692 | 8,674 | 4,693-3,981 | 54.1% | -326 | -3.8% |

Unders are 74 of 80 Qualified props (streak-heavy low-minute players). Every cell here is under 15 graded.

## Void counts and why

Void = no box row for the player on the game date (a did-not-play has no row in production either).
- Overall 5,670 of 22,162 props (25.6%). 4-filter Qualified 63 of 80 (79%), Near Miss 48 of 67 (72%).
- Qualified/Near Miss are voided far more than the baseline because streaks concentrate in bench players
  with few minutes (true DNPs/DNP-CDs) and in players whose rows are missing from the copy. The data cannot
  separate the two; the measurement below is an upper bound on the missing-row share.

## Coverage of the box data (measured on `local.db`, built from the 2026-11-14 pg_dump)

Dump: 26,203 box rows, 15,961 in the window, no `api_game_id`, legacy UTC dating (night games filed a day late),
minutes buckets 0-10: 1,678; 10-20: 3,393; 20-30: 5,752; 30-40: 4,853; 40+: 334, averaging 6.6 rows per
(date, opponent). It is the same partial data as the offline copy it was cut from. After re-dating to ET
(`normalize_dates.py`: 11,098 rows moved, 1,003 under ambiguous keys left) and filling `team_id` (25,722 of
26,203 rows) / `started` / `days_rest` with `fill_game_context`, over the 2,066 scheduled team-games (1,033
games with archived odds events):

| measure | value |
|---|---|
| rows per team-game | mean 7.0, median 8, p10 1, p90 11 (a full box is ~10-13) |
| rows with 10+ minutes per team-game | mean 6.2, median 7 (full box ~8-9) |
| team-games with 0 rows | 8.0% |
| team-games with >= 5 / >= 8 / >= 10 rows | 79.0% / 52.3% / 18.9% |
| team-games with 5-7 rows (top-five rule most distorted) | 26.7% |
| slate days under 50% of expected rows (10 per team) | 6 of 140 (4.3%); worst 2025-12-16 (17 rows) |
| lined player-games (FanDuel line, name mapped) with no box row | rebounds 33.2% (4,412 of 13,273), assists 31.5% (2,528 of 8,014), both 33.5% |

What the gap means:
- **(a) `started` (top five by minutes among rows present).** In 26.7% of team-games the copy holds 5-7 rows
  and in 8% none. When a true starter's row is missing, the next-best bench player is promoted into the five,
  so `started` and the projected five are wrong for those games. I cannot measure how many starters are wrongly
  promoted: the dump has no payload starter flag, so I report only the exposure (22.3% of team-games have
  fewer than 5 players with 10+ minutes, so no real five can be ranked).
- **(b) Position filter.** It needs a named opposing starter plus the player's own history against him.
  Direct matchup coverage is only 2.4% of props (below). A wrong or promoted opposing "starter" gives the
  wrong matchup; thin rows also cut the 3-game minimum. Roster positions are current, not historical.
- **(c) Grading in production.** A pick whose box row is missing is voided although the player may have
  played; if the miss is correlated with the pick (bench, low-minute players) the record is biased. In this
  copy up to 33.5% of lined player-games have no row. That is an upper bound on missing rows (it includes true
  DNPs) and it is a measurement of the dump, not of production's live ETL, which should be checked before
  trusting a production record. Nothing here proves production is complete.

## Opposing-starter coverage (share of 22,162 scored props)

| mode | direct named opposing starter | team fallback | off |
|---|---|---|---|
| 5-filter | 541 (2.4%) | 12,478 (56.3%) | 9,143 (41.3%) |
| 4-filter | 0 (by design) | 0 | 22,162 (100%) |

t7's point-in-time projected five did not materially change coverage (t6: 2.2%). The direct share is capped by
the copy's thin rows and one season of history (3-game minimum vs one named starter). Skipped: no history/team
2,925; team not in game 1,048; unmatched names 771 prop-quotes (12 names).

## Sensitivity (labelled, not used to change the config)

| mode | variant | Qualified props | graded | hit rate | ROI | held-out graded | held-out ROI |
|---|---|---|---|---|---|---|---|
| 4-filter | pass bar 0.85 | 131 | 43 | 62.8% | +5.9% | 8 | +3.7% |
| 4-filter | pass bar 0.90 (config) | 80 | 17 | 58.8% | +0.9% | 4 | -12.9% |
| 4-filter | pass bar 0.95 | 26 | 2 | 0.0% | -100% | 1 | -100% |
| 4-filter | min price -250 (drop worse) | 79 | 17 | 58.8% | +0.9% | 4 | -12.9% |
| 5-filter | pass bar 0.85 | 1 | 0 | - | - | 0 | - |
| 5-filter | pass bar 0.95 | 0 | 0 | - | - | 0 | - |
| 5-filter | min price -250 | 1 | 0 | - | - | 0 | - |

The price cut removes one prop. Samples are far too small to pick a bar from; the bar stays at 0.90.

## Caveats

1. Two markets only (rebounds, assists); points, threes, PRA, steals, blocks are untested.
2. One season of box history: "last 2 seasons" and the early-season L10 fill are not exercised.
3. Box data is partial (above); the copy is the dump itself, not a complete season.
4. Roster positions are current (2026-11-14), not historical.
5. Projected five is built from trailing box minutes (point in time), not a real lineup report.
6. Lines are the T-360 snapshot; the live run uses the 12:00 ET line.
7. Dates were repaired: 1,003 rows under ambiguous keys are still possibly a day off.
8. Qualified samples (17 graded; 4 held-out) support no conclusion.

## Reproduce

Scratch worktree off `streak/scratch-backtest` merged with `streak/engine` (branch `streak/scratch-backtest2`,
never merged back). From its `backend/` (`A=<repo>/.factory/streak-engine/artifacts/backtest2`):

```bash
PYTHONPATH=. python $A/build_local_db.py        # parse the dump COPY blocks -> sqlite, load archived odds
python $A/load_names.py                          # names for load_player_keys
DATABASE_URL=sqlite:///$A/local.db python $A/normalize_dates.py   # ET dating + fill_game_context
DATABASE_URL=sqlite:///$A/local.db python $A/coverage.py          # box coverage
for b in 0.85 0.90 0.95; do  # config_bar$b.json = streak_finder_config.json with that pass_bar
  DATABASE_URL=sqlite:///$A/local.db PYTHONPATH=. python scripts/nba_streak_backtest.py \
    --start 2025-11-15 --end 2026-04-12 --markets rebounds,assists --t-minus 360 --holdout-days 30 \
    --config $A/config_bar$b.json --out-dir $A/five/bar$b   # and with --four-filter, --out-dir $A/four/bar$b
done
python3 $A/analyze.py   # tables (incl. the -250 price cut) from the per-prop CSVs
```
