# NBA Streak Finder backtest (2025-11-15 to 2026-04-12), round 2, stale-history guard on

Rules-based filter, not a proven edge. Nothing here was tuned: the config (`streak-v1`, pass bar 0.90,
near floor 0.80, `max_missed_team_games` 5) is the shipped one and every number is at the posted FanDuel-first
price. Code: streak/engine at 1d47122a (point-in-time projected five, position-history rule, stale-history guard).
Markets: rebounds + assists (all the odds archive holds). Lines at T-360 min before tip. Held-out month = last 30
days (2026-03-14..04-12). "Per day" divides by the 140 days that had lines. Units are 1u stakes; ROI = units / graded.

## What the guard is and why

A player is skipped when his team played 5+ games after his newest box row (`streak_finder.stale_history`, shared
by run and backtest). Why: in the dump the box rows of a group of players simply stop in early January while they
kept playing and kept getting lines, so the filter scored them on frozen history and then voided the pick.
Evidence (`local.db`, 2025-26 rows): last box row Cody Williams 2026-01-05, Baylor Scheierman 01-05, Isaiah Collier
01-05, Matas Buzelis 01-05, Oso Ighodaro 01-06, Bub Carrington 01-07 (Cody Williams was lined ~30 more times to
April). Distinct players with rows per month: Dec 378, Jan 372, Feb 333, Mar 333, Apr 310 (Jaylon Tyson and Gui Santos
have sparse later rows). A box ETL that silently stops storing a player (name resolution) would do the same in
production, so this is a data-quality hole, not a rule to tune. Known cost: a player back from a real 5+ game absence
is skipped until his first game back is stored.

## Headline (guard on, all days)

| mode | tier | props | per day | graded | hit-miss-push-void | hit rate (Wilson 95%) | units | ROI | avg edge |
|---|---|---|---|---|---|---|---|---|---|
| 5-filter | Qualified | 1 | 0.01 | 0 | 0-0-0-1 | - | 0.00 | - | 0.367 |
| 5-filter | Near Miss | 1 | 0.01 | 1 | 1-0-0-0 | 100% (21%-100%) | +0.62 | +62.5% | 0.285 |
| 4-filter | Qualified | 22 | 0.16 | 16 | 10-6-0-6 | 62.5% (39%-82%) | +1.16 | +7.2% | 0.323 |
| 4-filter | Near Miss | 30 | 0.21 | 18 | 8-10-0-12 | 44.4% (25%-66%) | -3.96 | -22.0% | 0.300 |
| all other props (5-filter) | none | 20,076 | 143 | 16,240 | 8,422-7,818-0-3,836 | 51.9% (51%-53%) | -1,009 | -6.2% | -0.337 |

Guard off (previous run, same code otherwise, labelled, not the headline):

| mode | tier | props | graded | hit-miss-push-void | hit rate | ROI | held-out graded | held-out ROI |
|---|---|---|---|---|---|---|---|---|
| 4-filter | Qualified | 80 | 17 | 10-7-0-63 | 58.8% (36%-78%) | +0.9% | 4 | -12.9% |
| 4-filter | Near Miss | 67 | 19 | 8-11-0-48 | 42.1% | -26.1% | - | - |
| 5-filter | Qualified / Near Miss | 1 / 1 | 0 / 1 | void / hit | - | - | 0 | - |

The guard removed 2,084 of 22,162 scored props (9.4%; 2,220 prop-quotes, 141 distinct players). It removed 58 of the
80 4-filter Qualified props (void 63 -> 6) and 37 of 67 Near Miss (void 48 -> 12). Total voids fell 5,670 -> 3,837
(25.6% -> 19.1%). Graded Qualified went 17 -> 16 (10-7 -> 10-6): the guard mostly removed props that could never have been graded,
so the graded sample did not grow.

## Held-out month (2026-03-14..04-12, 29 days with lines)

| mode | tier | props | graded | hit-miss-push-void | hit rate (Wilson 95%) | units | ROI |
|---|---|---|---|---|---|---|---|
| 5-filter | Qualified | 1 | 0 | 0-0-0-1 | - | 0.00 | - |
| 5-filter | Near Miss | 0 | 0 | - | - | - | - |
| 4-filter | Qualified | 5 | 4 | 2-2-0-1 | 50.0% (15%-85%) | -0.52 | -12.9% |
| 4-filter | Near Miss | 1 | 1 | 0-1-0-0 | 0% (0%-79%) | -1.00 | -100% |

## Gate (PRD phase 1: Qualified positive ROI at the posted price, confirmed on the held-out month)

**Not demonstrable.** 5-filter: one Qualified prop in 140 days, and it voided. 4-filter: Qualified is +7.2% ROI on
16 graded picks (Wilson 39-82%) but the held-out month is -12.9% on 4 graded picks, so it is not confirmed there.
Neither a "met" nor a "not met" follows: samples of 16 and 4 cannot separate +7% from the -6% vig baseline. The guard
made the Qualified list honest (6 of 22 void instead of 63 of 80), it did not make it larger.

## By market and side (4-filter, guard on; 5-filter has only the two props above)

| group | props | graded | hit-miss-push-void | hit rate | units | ROI |
|---|---|---|---|---|---|---|
| Qualified rebounds under | 14 | 12 | 8-4-0-2 | 66.7% (39%-86%) | +1.82 | +15.1% |
| Qualified rebounds over | 2 | 0 | 0-0-0-2 | - | 0 | - |
| Qualified assists under | 6 | 4 | 2-2-0-2 | 50.0% (15%-85%) | -0.66 | -16.5% |
| Near Miss rebounds under | 13 | 8 | 3-5-0-5 | 37.5% (14%-69%) | -2.99 | -37.3% |
| Near Miss rebounds over | 3 | 3 | 1-2-0-0 | 33.3% (6%-79%) | -1.31 | -43.7% |
| Near Miss assists under | 9 | 5 | 2-3-0-4 | 40.0% (12%-77%) | -1.33 | -26.7% |
| Near Miss assists over | 5 | 2 | 2-0-0-3 | 100% (34%-100%) | +1.66 | +83.2% |
| baseline over (no tier) | 9,421 | 7,624 | 3,797-3,827-0-1,797 | 49.8% | -715 | -9.4% |
| baseline under (no tier) | 10,605 | 8,583 | 4,642-3,941-0-2,022 | 54.1% | -326 | -3.8% |

Only Qualified rebounds under has more than 10 graded; read the rest as anecdotes.

## Void counts and why

Void = no box row for the player on the game date (a did-not-play has no row in production either).
- Guard on: 3,837 of 20,078 props (19.1%); 4-filter Qualified 6 of 22 (27%), Near Miss 12 of 30 (40%).
- The guard removed the frozen-history voids. What remains is bench players with true DNPs and players with a
  missing row on that night; the data cannot separate the two (upper bound below).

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

## Opposing-starter coverage (share of 20,078 scored props, guard on)

| mode | direct named opposing starter | team fallback | off |
|---|---|---|---|
| 5-filter | 530 (2.6%) | 11,611 (57.8%) | 7,937 (39.5%) |
| 4-filter | 0 (by design) | 0 | 20,078 (100%) |

The direct share is capped by the copy's thin rows and one season of history (3-game minimum vs one named starter).
Skipped: no history/team 2,925; team not in game 912; stale history 2,220 prop-quotes (141 players); unmatched names
771 prop-quotes (12 names).

## Sensitivity (labelled, not used to change the config; guard on)

| mode | variant | Qualified props | graded | hit rate | ROI | held-out graded | held-out ROI |
|---|---|---|---|---|---|---|---|
| 4-filter | pass bar 0.85 | 56 | 40 | 65.0% | +9.8% | 8 | +3.7% |
| 4-filter | pass bar 0.90 (config) | 22 | 16 | 62.5% | +7.2% | 4 | -12.9% |
| 4-filter | pass bar 0.95 | 1 | 1 | 0.0% | -100% | 1 | -100% |
| 4-filter | min price -250 (drop worse) | 22 | 16 | 62.5% | +7.2% | 4 | -12.9% |
| 5-filter | pass bar 0.85 | 1 | 0 | - | - | 0 | - |
| 5-filter | pass bar 0.95 | 0 | 0 | - | - | 0 | - |
| 5-filter | min price -250 | 1 | 0 | - | - | 0 | - |

(Guard-off sensitivity is in `artifacts/backtest2/guard_off/analysis.txt`.) The price cut removes no prop now.
Samples are far too small to pick a bar from; the bar stays at 0.90.

## Caveats

1. Two markets only (rebounds, assists); points, threes, PRA, steals, blocks are untested.
2. One season of box history: "last 2 seasons" and the early-season L10 fill are not exercised.
3. Box data is partial (above); the copy is the dump itself, not a complete season.
4. Roster positions are current (2026-11-14), not historical.
5. Projected five is built from trailing box minutes (point in time), not a real lineup report.
6. Lines are the T-360 snapshot; the live run uses the 12:00 ET line.
7. Dates were repaired: 1,003 rows under ambiguous keys are still possibly a day off.
8. Qualified samples (16 graded; 4 held-out) support no conclusion.
9. The stale-history guard is a data-quality filter, not a tuned rule: its cutoff (5 team games) was fixed before the rerun and not varied.

## Reproduce

Scratch worktree off `streak/scratch-backtest2` merged with current `streak/engine` incl. the guard (branch `streak/scratch-backtest3`,
never merged back). Guard-off numbers are the t8 run (`$A/guard_off/`). From its `backend/` (`A=<repo>/.factory/streak-engine/artifacts/backtest2`):

```bash
PYTHONPATH=. python $A/build_local_db.py        # parse the dump COPY blocks -> sqlite, load archived odds
python $A/load_names.py                          # names for load_player_keys
DATABASE_URL=sqlite:///$A/local.db python $A/normalize_dates.py   # ET dating + fill_game_context
DATABASE_URL=sqlite:///$A/local.db python $A/coverage.py          # box coverage
for b in 0.85 0.90 0.95; do  # config_bar$b.json = streak_finder_config.json (incl. max_missed_team_games 5) with that pass_bar
  DATABASE_URL=sqlite:///$A/local.db PYTHONPATH=. python scripts/nba_streak_backtest.py \
    --start 2025-11-15 --end 2026-04-12 --markets rebounds,assists --t-minus 360 --holdout-days 30 \
    --config $A/config_bar$b.json --out-dir $A/five/bar$b   # and with --four-filter, --out-dir $A/four/bar$b
done
python3 $A/analyze.py   # tables (incl. the -250 price cut) from the per-prop CSVs
```
