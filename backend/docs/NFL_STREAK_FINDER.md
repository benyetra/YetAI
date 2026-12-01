# NFL Streak Finder

A **rules-based filter, not a proven edge.** It lists NFL player props whose historical hit rate clears a
bar in five independent slices, shows prices and sample sizes plainly, and does not feed auto-pick. NFL
samples are small (17 games a season), so every filter shows its game count; a 3-for-3 is only a 3-for-3.
Same engine and shapes as the NBA finder (`docs/NBA_STREAK_FINDER.md`); this page covers what is built for
NFL and where it differs. Backtest and its limits: `docs/nfl-streak-finder-backtest-2026-12-01.md`.

## Markets (`etl/nfl/streak_markets.py`, the one map)

| internal | Odds API key | stat | label | sides |
|---|---|---|---|---|
| `passing_yards` | `player_pass_yds` | passing yards | Pass Yds | over, under |
| `receiving_yards` | `player_reception_yds` | receiving yards | Rec Yds | over, under |
| `anytime_td` | `player_anytime_td` | rushing TDs + receiving TDs (a passing TD does not count) | Anytime TD | over only |

Adding a market (rush yards, receptions) = one entry in `STREAK_MARKETS`, the name in `markets` and a
`ladder` entry in the config, plus an odds capture for it. Kickers have no market and are out.

**Anytime TD** is scored as Over 0.5 touchdowns (`line` stored as 0.5, side `over`), priced at the **Yes** price:
FanDuel's if it has one, else the best offerable book (reference-only and consensus-only books are skipped).
It has no line in the snapshots, so it does not use `line_of_record`; the board shows "Anytime TD", never
"Over 0.5". Its ladder has two rungs: 1+ TD (the posted price) and 2+ TD (no price).

## The rules

A **hit** is strict over/under against the line; a push is dropped from hits and games. PRA does not exist
here. Both sides are scored for the yardage markets; the kept side has the higher L10 rate (tie: higher
minimum rate, then over).

**A game counts** when the player took at least `snap_share_cutoff` (25%) of his team's offensive snaps
(`offense_pct`, stored 0-1).
- `offense_pct = 0` is a real figure (he was on the field for no offensive snaps): **excluded**.
- `offense_pct IS NULL` (figure missing) falls back to usage: a QB counts with >= 1 attempt; anyone else with
  >= 1 target or carry.
- Excluded games stay in the card's game log, greyed ("Under 25% snaps (not counted)", `excluded_reason`
  `under_snaps`). Only games before this week's game date are used.

Five filters, each hits/games over its own pool. Keys and chip order are NBA's so tiers, ranking and the UI
are shared code:

| key | label | pool | min games |
|---|---|---|---|
| `l10` | L10 | last 10 counted games across this season and last (note "incl. last season" when borrowed) | 10 (8 early season) |
| `position` | Def | counted games (this season + last two) against defenses in the same tier as this week's opponent | 4 |
| `season` | Szn | this season | 5 |
| `venue` | Home / Away | this season + last, same home/away | 4 |
| `rest` | Short / Normal / Long | this season + last two, same rest state as this week | Short 3, Normal 5, Long 3 |

- **Early season** = fewer than 5 counted games this season (`min_games.season`): L10 needs 8 instead of 10, the
  season filter cannot reach Qualified, and the `early_season` warning is added.
- **Defense tier (key `position`, label "Def").** A defense's tier ranks all 32 teams by what they allowed per
  game *played* for that market: passing yards allowed (`passing_yards`); receiving yards allowed to the
  player's position group WR / TE / RB (`receiving_yards`); touchdowns allowed to the position group
  (`anytime_td`, group QB included; FB counts as RB). Rank 1 = fewest allowed. Thirds are 11 / 10 / 11
  (`tier_thirds`) = **tough / average / soft**; ties break by team abbreviation (anytime TD first by yards allowed per game to the group: WR/TE receiving yards, RB
  rushing + receiving, QB rushing; many defenses tie on TDs per game, so alphabetical order never decides a third
  unless yards tie too; the `defense` object is unchanged); with fewer than 32 teams the thirds
  scale proportionally. The tier is **point in time**: classifying a game at week W uses only that season's
  games with week < W (so a historical game is judged by the defense as it looked then, never by later
  results). Every past game is tiered on the player's *current* position group (his most recent row), so his
  whole pool uses one defense stat. A listed position with no group (a CB who plays receiver) is tiered as WR when he
  has targets in his games, and the note says so ("listed CB, tiered as WR").
  **Week-5 rule:** for weeks below `defense_tier_min_week` (5) the season-to-date table is too thin, so the
  opponent's tier comes from last season's full table (note ends "tier from last season"; `defense.basis`
  "2025 season" vs "2026 to date"). If the history is a week behind, the newest cut at or before the week is
  used, never a later one. No tier data (e.g. first loaded season, week < 5) = filter `off`
  with the min kept and note "no tier data", which blocks a Qualified tier. Note text: "vs soft pass D (CAR 28th)".
  `position_filter_enabled=false` = four-filter mode (filter `off`, min 0). The card's Matchup table lists the
  player's actual past games against this week's opponent for context; they are not a filter.
- **Rest.** Short = team `days_rest <= 5` (`rest_days.short_max`), Long >= 9 (`long_min`), Normal otherwise;
  unknown rest counts as Normal. Tonight's rest is the schedule's `home_rest`/`away_rest`, else days since the
  team's newest stored game.
- **Neutral site** (schedule `location == "Neutral"`: international games, Super Bowl): no home or away, so the
  venue filter is `off` (label "Venue", min 0, note "neutral site") and the other four decide; `is_home` is stored
  NULL. Past neutral games (`is_home` NULL) count for neither Home nor Away. The API shows such a matchup as
  "DAL vs PHI" (alphabetical), because picks do not store the event's home team.
- A filter with 0 games in scope makes the prop tier `none`.

Tiers, the three Near Miss reasons (`rate_short`, `low_sample`, `l10_8of10`; `team_fallback` is not used, there
is no fallback status), ranking and `rank_score` are the shared functions in `app/services/streaks/core.py`:
**Qualified** = all five at or above `pass_bar` with enough games; **Near Miss** = exactly one shortfall;
anything else `none`. Warnings: `questionable`, `early_season` (`minutes_restriction` does not exist
for NFL). They never remove a pick.

### Line of record, availability, stale guard

- **Line of record** (yardage): FanDuel's line (`default_book`), else the modal line of the offerable books
  (`streaks.lines.line_of_record`); price = the kept side at the book of record. **Unpriced picks are never
  published**: scored and saved as tier `none` for backtesting only.
- **Candidates**: newest quotes of `odds_line_snapshots` (`americanfootball_nfl`) for events that have not kicked off,
  restricted to the open slate week's games (same two teams, kickoff within a day of the scheduled gameday).
  **The week is never guessed.** The open week is the first schedule week with a game still to kick off; it is saved
  in `pred_nfl_slates`. If the schedule cannot be loaded (20 s timeout) the last saved slate that still has a game to
  kick off is used; if there is none the run returns `{"status": "error", "reason": "schedule_unavailable"}` and
  writes and deletes nothing. A pick is graded only from the player's row of the same (season, week) whose game
  date is within a day of the pick's game date. A prop none of whose quotes appeared in the newest capture of its
  event+market is treated as gone (best-effort: a partial-book capture hides props only other books offer).
- **Names** map odds name -> GSIS id through `pred_nfl_player_games` (name key + one of the event's two teams).
  Unmatched or ambiguous names are counted (`unmatched_names`, `ambiguous_names`) and skipped, never guessed.
  Team-defense props ("Rams D/ST") are skipped first and counted as `skipped_defense`. A nickname ("Irv Charles")
  matches only when the same team has exactly one player with that last name and a first name that is a prefix
  (3+ letters) of, or prefixed by, the prop's.
- **Availability**: the nflverse injury file (one load per run, 15 s timeout), open week's records only (last
  week's status is never carried). Game status **Out / Doubtful** = dropped (`dropped_inactive`) and a published
  prop is withdrawn `ruled_out`; **Questionable** = `questionable` warning; no game status yet and the latest
  practice status is Did Not Participate = `did_not_practice` warning. Practice reports start Wednesday and game
  statuses Friday, so **availability is only known from the Wednesday practice report on (game statuses from Friday)**;
  before that it is not known: the run reports `availability: "report_pending"`
  (else `"reported"`, stored on the week's slate row). `injuries_unavailable` means the file could not be loaded
  (nothing is dropped; `availability` is null). There is no other fallback source.
- **Stale-history guard**: a player is skipped (`stale_history`, logged at WARNING) when his team has played
  `max_missed_team_games` (3) or more games after his newest stored row. A nonzero count is **not** an ETL-gap
  signal: it is players returning after 3+ missed team games (injury, suspension), whose newest stored games are too old
  to describe their role now (real week 13 had 6). They are skipped, not repaired. A count far above a handful, or
  players who did play recently, is the ETL signal.

### The week, sticky lines and withdrawals

A board is one **(season, week)**, not a day. Picks store `season`, `week`, `game_date`. The default board is the
newer of the newest week that has a run and the saved slate week (`pred_nfl_slates`); the API reads only the database
(no schedule download in a request), and with neither it returns an empty board. On Tuesday / Wednesday before new
lines post the saved slate week is empty, so the API also returns `previous_week`. A `season` without a `week` is that
season's newest week with a run. The board response carries `availability` (`reported` / `report_pending` / null) of
the week's slate row. A prop is not re-scored
or carried once its game kicks off, so its newest row may come from an earlier run.

The published line is sticky exactly as NBA (shared `streaks.publish.carry_published`), with "previous run today"
becoming "previous run this week": a prop first shown keeps its side, line, price, book, tier and filters for the
week; later runs write a copy carrying `current_line` / `current_price`. Withdrawal reasons, in precedence order:
`ruled_out`, `no_line`, `stale_history`, flipped side or `line_moved`, `no_longer_qualifies`. A line-less prop
(anytime TD) is "on the board without a line", never `no_line`. `postponed` is not emitted.

## How it differs from NBA, and why

| | NBA | NFL | why |
|---|---|---|---|
| Slate | a day | a week (`season`, `week`) | one game per team per week |
| Game counts | minutes >= 10 | >= 25% of offensive snaps | usage, not minutes, defines a role |
| `position` filter | vs tonight's opposing starter at the slot | **defense tier** (label "Def") | football has no one-on-one matchup; defenses differ by unit |
| Rest | b2b / rested | Short / Normal / Long (<=5 / 6-8 / >=9 days) | weekly schedule, short weeks matter |
| Min games | 10 / 3 / 10 / 5 / b2b 3, rested 5 | 10 / 4 / 5 / 4 / 3, 5, 3 | 17-game seasons |
| History | this + 2 seasons | this + 2 seasons (L10 and venue: this + last) | |
| Markets | 7 | 3 | only props with a posted price |
| Anytime TD | n/a | over 0.5 at the Yes price, no line | yes/no market |
| Stale guard | 5 team games | 3 team games | a missed week is a bigger share |
| Grading window | 3 days | 21 days | weekly games, late stat corrections |
| Closing line | closing capture | last pre-kickoff snapshot; anytime TD skipped | no NFL close capture exists |
| History source | `pred_recent_games` | `pred_nfl_player_games` (nflverse weekly) | no stored NFL box score otherwise |
| Neutral site | n/a | venue filter off | |
| Starters / `matchup_player` | yes | `null` | no slot matchup |
| Ids | integer | string (GSIS) + `headshot_url` | nflverse ids |

Same flag vocabulary, tier maths, side choice, ranking, record rule and API shapes (board response also carries
`season`, `week`, `week_label`, `previous_week`, `weeks` (<= 25), and the pick's `defense` object).

## Schedule source

Every NFL schedule read goes through `etl/nfl/schedule_source.py` (`load_schedules`, 20 s timeout): `nfl_data_py`
first, then the nflverse release `games.parquet` with the same columns; the log line says which served
(`schedules: served by ...`). `nfl_data_py.import_schedules` (habitatring) was failing on 2026-12-01. The run's open
week and slate come from it and are saved (see Candidates); requests never load it.

## Shared core

Sport-neutral pieces live in `app/services/streaks/` (`core.py` outcome / filters / tiers / ranking / side choice,
`lines.py` line of record and prices, `publish.py` sticky lines and withdrawals, `api_common.py` ordering, tally,
TTL cache). NBA imports them through back-compat aliases; its behaviour is pinned by `tests/test_streak_nba_golden.py`.
NFL-only: `etl/nfl/streak_scoring.py` (pure scoring), `defense_tiers.py` (pure tiers), `streak_finder.py` (run and
grading), `streak_config.py`, `streak_markets.py`, `api/v1/nfl_streaks.py`, `scripts/nfl_streak_backtest.py`.

## Config (`backend/app/services/etl/nfl/nfl_streak_finder_config.json`, loader `streak_config.py`)

| key | default | meaning |
|---|---|---|
| `config_version` | `nfl-streak-v1` | saved on every pick |
| `pass_bar` | 0.90 | rate needed to pass a filter |
| `near_floor` | 0.80 | lowest rate that is a near miss |
| `snap_share_cutoff` | 0.25 | games under this share of offensive snaps are excluded |
| `min_games.l10` / `l10_early` | 10 / 8 | L10 minimum (normal / early season) |
| `min_games.position` | 4 | defense-tier filter |
| `min_games.season` / `venue` | 5 / 4 | per filter (`season` also defines "early season") |
| `min_games.rest_short` / `rest_normal` / `rest_long` | 3 / 5 / 3 | rest filter, per state |
| `rest_days.short_max` / `long_min` | 5 / 9 | Short <= 5, Long >= 9, else Normal |
| `history_seasons` | 3 | this season plus two earlier |
| `l10_window` | 10 | games in the L10 filter |
| `defense_tier_min_week` | 5 | before this week the opponent's tier comes from last season |
| `tier_thirds` | [11, 10, 11] | tough / average / soft team counts (must sum to 32) |
| `max_missed_team_games` | 3 | stale-history guard |
| `position_filter_enabled` | true | false = four-filter mode |
| `default_book` | `fanduel` | line of record (and anytime-TD preferred Yes price) |
| `ladder` | per market | yardage offsets around the line; anytime TD `{"rungs": [0.5, 1.5]}` |
| `markets` | 3 markets | passing_yards, receiving_yards, anytime_td |

Never hard-code a threshold elsewhere; change the file and bump `config_version`. The loader rejects bad keys.

## Flags

| `NFL_STREAK_FINDER_ENABLED` | pipeline task | API |
|---|---|---|
| unset / `0` | no-ops (`{"status": "disabled"}`) | 404 `{"detail": "streak_finder_disabled"}` for everyone |
| `admin` | runs | admins only; others get the same 404 |
| `1` / `true` / `all` | runs | paid tiers (403 free tier); admins always |

Anonymous callers get 401 whatever the flag says. Frontend link: `NEXT_PUBLIC_NFL_STREAK_FINDER_UI` (off by default;
admins always see it). `streak_flag()` in `streak_config.py` serves the task and the API.

## Schedule

- Last phase `streak_finder` (non-critical) of `NFL_PHASES` (04:30 ET daily) and `NFL_GAMEDAY_AVAILABILITY_PHASES`; it
  runs after `nfl.player_games` (the history refresh, in the `actuals` phase of `NFL_PHASES`).
- Beat `nfl-streak-finder` Tue-Sat 11:30 ET; in `ADMIN_FIREABLE_TASKS` and `PIPELINE_ENQUEUE_CATALOG` ("NFL Streak Finder")
  so admins can move, disable or fire it. No Odds API credits. There is no beat-level season gate; out of season there
  are no future events, so a run finds no candidates.
- **One admin switch**: `pipeline_schedules` row `nfl-streak-finder` with `enabled = false` builds no board from any
  caller but still grades (`{"status": "disabled", "graded": n, "reason": "admin"}`). A second run in the same minute
  returns `{"status": "skipped"}`.
- Task `app.tasks.etl_pipeline.nfl.streak_finder`; `streak_finder.run(now=None, *, grade=True)`; idempotent, never raises.

## Endpoints (`/api/v1/nfl/streaks`, `app/api/v1/nfl_streaks.py`)

- `GET /?season=&week=&tier=qualified|near_miss|all&market=&side=&min_price=` board (default = open slate week; latest
  row per prop, because a kicked-off prop's newest row predates the week's latest run; withdrawn picks last).
- `GET /{pick_id}` card: pick, `game_log` (with `snap_pct`, `excluded_reason`), `ladder`, `matchup_games`.
- `GET /record?days=30` graded record by tier and market.

Plain `def` routes with a 5-minute per-process TTL cache keyed by season, week, latest `run_at` and filters. No route
downloads anything (a test fails if one does). Full shapes:
`docs/api/openapi*.json`.

## Grading and the record

- `pred_nfl_streak_picks` holds one row per (season, week, player, market, run, side, tier). Withdrawals carry the
  published line, price and tier plus `withdrawn_reason`.
- Grading (in `run`, or `streak_finder.grade()` alone) covers the **last 21 days** (`NFL_GRADING_LOOKBACK_DAYS` overrides),
  matching `pred_nfl_player_games` by (player, season, week) and game date within a day of the pick's: `actual_value`, `result` hit / miss / push at the row's own
  line and side. Anytime TD grades on rushing + receiving TDs (both must be non-NULL, else it stays pending).
- **Void**: the pick's game has rows (any row with the pick's team or opponent that week) and the player has none
  (a special-teams-only appearance has no row, so that pick is void too).
  While the week has no rows the pick stays pending (late ETL). A void inside the window is re-checked each run and
  becomes hit/miss/push if his row arrives. Idempotent. A rostered player nflverse omits entirely is voided, not a miss.
- **CLV is best-effort**: `closing_line` / `closing_price` / `line_clv` / `prob_clv` come from the last snapshot seen
  before kickoff via `closing_index` + `prop_clv.clv_vs_close`; nothing captures a true NFL close, so it is only as good as
  the last pre-kickoff capture. **Anytime TD is skipped** (it has no line to compare).
- **Record** (first-published rule): one entry per (season, week, player, market), the first run that published it as
  qualified or near miss, at that run's line, price and tier; later withdrawal still counts. Voids excluded.
  `hit_rate = hits / (hits + misses)`; units at 1u via `odds_math.units_for_result`; `roi = units / (hits + misses + pushes)`.

## Storage estimate (not measured in production)

Rows per run = props scored that run. The backtest scored 14,813 player-weeks over 34 weeks (~435/week: ~225 anytime
TD, ~185 receiving yards, ~25 passing yards), and that counts every player with a game row, so it is a ceiling; books post
fewer props, so expect roughly **150-450 scored props per run**. Runs per week: up to ~21 (04:30 daily 7, game-day
availability 9, Tue-Sat 11:30 beat 5), fewer once games kick off because kicked-off props are not re-scored.
Shown (qualified / near miss / withdrawn) rows keep every run; an older unshown `none` row is deleted only when
the same (player, market) has a newer row in this run, so rows of kicked-off games survive later runs (All props and
cards keep them; `tier=all` lists the newest `none` row per prop, ordered by filters passed, then near, then games,
then `rank_score`). Steady state per week:
~150-450 `none` rows + (shown props x runs they stay live), e.g. ~10-30 shown x ~15 runs = 150-450 -> **~300-900 rows per
week**, ~22 weeks (regular season + playoffs) -> **~7-20k rows per season, a few MB to ~30 MB** at 0.5-3 KB a row.
Transient peak per run = one extra ~150-450 rows before the delete. This is negligible next to NBA (~2k rows/day).

## Go-live runbook

**Deploy order.** The new tables (`pred_nfl_player_games`, `pred_nfl_streak_picks`) must exist before the code that
writes them runs. Merge through `.github/workflows/railway-production-deploy.yml` only: on a push to `main` touching
`backend/**` (or `workflow_dispatch`) its `migrate` job runs `alembic upgrade head` and `deploy-api` has
`needs: migrate`. No manual `railway up`; if Railway services auto-deploy from GitHub, migrate first
(`cd backend && DATABASE_URL="$(python3 scripts/resolve_railway_database_url.py)" alembic upgrade head`; new tables only,
safe ahead of the code). Revision ids stay <= 32 chars.

1. Merge via the deploy workflow (migrate first). Confirm the `migrate` log shows `alembic current` =
   `20261201_nfl_streak_picks` (chain: `20261201_nfl_player_games` -> `20261201_nfl_streak_picks`).
2. Backfill history: `PYTHONPATH=. python scripts/nfl_streak_backfill.py` (dry run is the default: rows to insert or
   update and per-season coverage, with suspicious team-games), then `--apply` (optionally `--seasons 2024,2025,2026`;
   default = current season and the two before). Idempotent bulk upsert. Check coverage: snaps, rest and headshot
   percentages and the "suspicious" list (a team-game with no QB or fewer than 3 other players).
3. Set `NFL_STREAK_FINDER_ENABLED=admin`; deploy.
4. Fire **NFL Streak Finder** once from the admin pipeline page (or wait for 11:30 ET Tue-Sat) and read the run's result:
   `scored`, `unmatched_names`, `skipped_defense`, `stale_history` (should be ~0), `dropped_inactive`, `availability`,
   `warnings` (`injuries_unavailable`); `reason: schedule_unavailable` = nothing was written.
5. Check the board as an admin: right week, lines recent, Def tier notes sensible, anytime TD priced at Yes, no unmatched-name
   spike in logs. Review the record honestly once weeks are graded; do not tune to it.
6. Set `NFL_STREAK_FINDER_ENABLED=1` and the frontend flag `NEXT_PUBLIC_NFL_STREAK_FINDER_UI`.

Rollback: set the flag to `0` (the tables stay; nothing else changes). Disable the beat entry in the admin pipeline page to
stop even grading.

## Backtest

`docs/nfl-streak-finder-backtest-2026-12-01.md`: 2025 wk 1 to 2026 wk 12, 14,813 player-week props scored, **0 qualified and
0 near miss in every week**, also at pass bars 0.85 and 0.95 (best minimum filter rate seen 0.875). It uses **synthetic
lines** (median of the player's trailing 5 counted games; anytime TD at 0.5) because no archived NFL prop odds exist, so it
is a count of opportunities with no prices, units or ROI, and says nothing about real lines. Priced mode is tested only on
synthetic snapshots. Rerun:

```bash
cd backend
DATABASE_URL=<local db> PYTHONPATH=. python scripts/nfl_streak_backtest.py \
  --start 2025-09-01 --end 2026-11-30 --synthetic-lines --sensitivity 0.85,0.95 \
  --out ../docs/nfl-streak-finder-backtest-2026-12-01.md [--four-filter] [--config PATH]
```

Non-local hosts are refused unless `--i-mean-production` is passed. Once real prices have accumulated (production has
NFL prop snapshots from 2026-11-15 only), re-run in priced mode.
