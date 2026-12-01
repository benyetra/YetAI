# NFL Streak Finder backtest 2025-09-01 to 2026-11-30

Rules-based filter, not a proven edge. Nothing here is tuned.

- Command: `DATABASE_URL=sqlite:////tmp/nfl6b/nfl.db PYTHONPATH=. .venv/bin/python scripts/nfl_streak_backtest.py --start 2025-09-01 --end 2026-11-30 --synthetic-lines --sensitivity 0.85,0.95 --out ../docs/nfl-streak-finder-backtest-2026-12-01.md`
- Config: `/Users/byetz/Development/YetAI/wt/streak-engine/backend/app/services/etl/nfl/nfl_streak_finder_config.json`, config_version `nfl-streak-v1` (pass bar 0.9, near floor 0.8)
- Mode: 5 filters; markets: passing_yards, receiving_yards, anytime_td
- Line rule: SYNTHETIC. Yardage line = the player's trailing 5-game median of counted games before the week; anytime TD at 0.5; both sides scored for yardage.

> **Count of opportunities, not a betting result; no prices.** No archived NFL prop odds exist, so nothing here is graded at a posted price: no units, no ROI. A player-week appears only if the player has a game row that week (a player who was inactive, or whose team was on bye, is not counted), and a real book would not post every one of these lines. Hit rates below are of the synthetic median line, for sample size only.

## Opportunities by week

| season | week | market | player-weeks scored | qualified over | qualified under | near miss |
|---|---|---|---|---|---|---|
| 2025 | 1 | anytime_td | 238 | 0 | 0 | 0 |
| 2025 | 1 | passing_yards | 29 | 0 | 0 | 0 |
| 2025 | 1 | receiving_yards | 201 | 0 | 0 | 0 |
| 2025 | 2 | anytime_td | 237 | 0 | 0 | 0 |
| 2025 | 2 | passing_yards | 32 | 0 | 0 | 0 |
| 2025 | 2 | receiving_yards | 197 | 0 | 0 | 0 |
| 2025 | 3 | anytime_td | 232 | 0 | 0 | 0 |
| 2025 | 3 | passing_yards | 31 | 0 | 0 | 0 |
| 2025 | 3 | receiving_yards | 192 | 0 | 0 | 0 |
| 2025 | 4 | anytime_td | 234 | 0 | 0 | 0 |
| 2025 | 4 | passing_yards | 31 | 0 | 0 | 0 |
| 2025 | 4 | receiving_yards | 191 | 0 | 0 | 0 |
| 2025 | 5 | anytime_td | 198 | 0 | 0 | 0 |
| 2025 | 5 | passing_yards | 25 | 0 | 0 | 0 |
| 2025 | 5 | receiving_yards | 160 | 0 | 0 | 0 |
| 2025 | 6 | anytime_td | 226 | 0 | 0 | 0 |
| 2025 | 6 | passing_yards | 31 | 0 | 0 | 0 |
| 2025 | 6 | receiving_yards | 187 | 0 | 0 | 0 |
| 2025 | 7 | anytime_td | 239 | 0 | 0 | 0 |
| 2025 | 7 | passing_yards | 29 | 0 | 0 | 0 |
| 2025 | 7 | receiving_yards | 201 | 0 | 0 | 0 |
| 2025 | 8 | anytime_td | 213 | 0 | 0 | 0 |
| 2025 | 8 | passing_yards | 24 | 0 | 0 | 0 |
| 2025 | 8 | receiving_yards | 176 | 0 | 0 | 0 |
| 2025 | 9 | anytime_td | 230 | 0 | 0 | 0 |
| 2025 | 9 | passing_yards | 26 | 0 | 0 | 0 |
| 2025 | 9 | receiving_yards | 192 | 0 | 0 | 0 |
| 2025 | 10 | anytime_td | 237 | 0 | 0 | 0 |
| 2025 | 10 | passing_yards | 26 | 0 | 0 | 0 |
| 2025 | 10 | receiving_yards | 196 | 0 | 0 | 0 |
| 2025 | 11 | anytime_td | 249 | 0 | 0 | 0 |
| 2025 | 11 | passing_yards | 31 | 0 | 0 | 0 |
| 2025 | 11 | receiving_yards | 202 | 0 | 0 | 0 |
| 2025 | 12 | anytime_td | 235 | 0 | 0 | 0 |
| 2025 | 12 | passing_yards | 25 | 0 | 0 | 0 |
| 2025 | 12 | receiving_yards | 196 | 0 | 0 | 0 |
| 2025 | 13 | anytime_td | 275 | 0 | 0 | 0 |
| 2025 | 13 | passing_yards | 32 | 0 | 0 | 0 |
| 2025 | 13 | receiving_yards | 227 | 0 | 0 | 0 |
| 2025 | 14 | anytime_td | 256 | 0 | 0 | 0 |
| 2025 | 14 | passing_yards | 29 | 0 | 0 | 0 |
| 2025 | 14 | receiving_yards | 210 | 0 | 0 | 0 |
| 2025 | 15 | anytime_td | 281 | 0 | 0 | 0 |
| 2025 | 15 | passing_yards | 32 | 0 | 0 | 0 |
| 2025 | 15 | receiving_yards | 225 | 0 | 0 | 0 |
| 2025 | 16 | anytime_td | 291 | 0 | 0 | 0 |
| 2025 | 16 | passing_yards | 33 | 0 | 0 | 0 |
| 2025 | 16 | receiving_yards | 228 | 0 | 0 | 0 |
| 2025 | 17 | anytime_td | 278 | 0 | 0 | 0 |
| 2025 | 17 | passing_yards | 27 | 0 | 0 | 0 |
| 2025 | 17 | receiving_yards | 225 | 0 | 0 | 0 |
| 2025 | 18 | anytime_td | 255 | 0 | 0 | 0 |
| 2025 | 18 | passing_yards | 25 | 0 | 0 | 0 |
| 2025 | 18 | receiving_yards | 205 | 0 | 0 | 0 |
| 2025 | 19 | anytime_td | 114 | 0 | 0 | 0 |
| 2025 | 19 | passing_yards | 13 | 0 | 0 | 0 |
| 2025 | 19 | receiving_yards | 95 | 0 | 0 | 0 |
| 2025 | 20 | anytime_td | 80 | 0 | 0 | 0 |
| 2025 | 20 | passing_yards | 9 | 0 | 0 | 0 |
| 2025 | 20 | receiving_yards | 64 | 0 | 0 | 0 |
| 2025 | 21 | anytime_td | 36 | 0 | 0 | 0 |
| 2025 | 21 | passing_yards | 3 | 0 | 0 | 0 |
| 2025 | 21 | receiving_yards | 30 | 0 | 0 | 0 |
| 2025 | 22 | anytime_td | 17 | 0 | 0 | 0 |
| 2025 | 22 | passing_yards | 2 | 0 | 0 | 0 |
| 2025 | 22 | receiving_yards | 14 | 0 | 0 | 0 |
| 2026 | 1 | anytime_td | 265 | 0 | 0 | 0 |
| 2026 | 1 | passing_yards | 34 | 0 | 0 | 0 |
| 2026 | 1 | receiving_yards | 210 | 0 | 0 | 0 |
| 2026 | 2 | anytime_td | 273 | 0 | 0 | 0 |
| 2026 | 2 | passing_yards | 36 | 0 | 0 | 0 |
| 2026 | 2 | receiving_yards | 213 | 0 | 0 | 0 |
| 2026 | 3 | anytime_td | 264 | 0 | 0 | 0 |
| 2026 | 3 | passing_yards | 33 | 0 | 0 | 0 |
| 2026 | 3 | receiving_yards | 209 | 0 | 0 | 0 |
| 2026 | 4 | anytime_td | 264 | 0 | 0 | 0 |
| 2026 | 4 | passing_yards | 31 | 0 | 0 | 0 |
| 2026 | 4 | receiving_yards | 212 | 0 | 0 | 0 |
| 2026 | 5 | anytime_td | 249 | 0 | 0 | 0 |
| 2026 | 5 | passing_yards | 32 | 0 | 0 | 0 |
| 2026 | 5 | receiving_yards | 201 | 0 | 0 | 0 |
| 2026 | 6 | anytime_td | 231 | 0 | 0 | 0 |
| 2026 | 6 | passing_yards | 27 | 0 | 0 | 0 |
| 2026 | 6 | receiving_yards | 191 | 0 | 0 | 0 |
| 2026 | 7 | anytime_td | 230 | 0 | 0 | 0 |
| 2026 | 7 | passing_yards | 29 | 0 | 0 | 0 |
| 2026 | 7 | receiving_yards | 184 | 0 | 0 | 0 |
| 2026 | 8 | anytime_td | 235 | 0 | 0 | 0 |
| 2026 | 8 | passing_yards | 32 | 0 | 0 | 0 |
| 2026 | 8 | receiving_yards | 185 | 0 | 0 | 0 |
| 2026 | 9 | anytime_td | 250 | 0 | 0 | 0 |
| 2026 | 9 | passing_yards | 32 | 0 | 0 | 0 |
| 2026 | 9 | receiving_yards | 198 | 0 | 0 | 0 |
| 2026 | 10 | anytime_td | 246 | 0 | 0 | 0 |
| 2026 | 10 | passing_yards | 29 | 0 | 0 | 0 |
| 2026 | 10 | receiving_yards | 200 | 0 | 0 | 0 |
| 2026 | 11 | anytime_td | 234 | 0 | 0 | 0 |
| 2026 | 11 | passing_yards | 27 | 0 | 0 | 0 |
| 2026 | 11 | receiving_yards | 188 | 0 | 0 | 0 |
| 2026 | 12 | anytime_td | 276 | 0 | 0 | 0 |
| 2026 | 12 | passing_yards | 30 | 0 | 0 | 0 |
| 2026 | 12 | receiving_yards | 223 | 0 | 0 | 0 |


## Tiers at the synthetic lines (all weeks)

#### By tier

| group | props | per week | hits | misses | pushes | void | hit rate (95% Wilson) | units | ROI | avg edge | avg implied |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | 14813 | 435.7 | 5834 | 8876 | 103 | 0 | 39.7% (38.9%-40.5%) | 0.00 | - | - | - |

#### By tier and market

| group | props | per week | hits | misses | pushes | void | hit rate (95% Wilson) | units | ROI | avg edge | avg implied |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none / anytime_td | 7668 | 225.5 | 1683 | 5985 | 0 | 0 | 21.9% (21.0%-22.9%) | 0.00 | - | - | - |
| none / passing_yards | 917 | 27.0 | 551 | 364 | 2 | 0 | 60.2% (57.0%-63.3%) | 0.00 | - | - | - |
| none / receiving_yards | 6228 | 183.2 | 3600 | 2527 | 101 | 0 | 58.8% (57.5%-60.0%) | 0.00 | - | - | - |

#### By tier and side

| group | props | per week | hits | misses | pushes | void | hit rate (95% Wilson) | units | ROI | avg edge | avg implied |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none / over | 11470 | 337.4 | 3655 | 7753 | 62 | 0 | 32.0% (31.2%-32.9%) | 0.00 | - | - | - |
| none / under | 3343 | 98.3 | 2179 | 1123 | 41 | 0 | 66.0% (64.4%-67.6%) | 0.00 | - | - | - |


## Coverage

- Player-week props scored: 14813; weeks 34
- Defense-tier filter on scored props: fail 9260, low_sample 4125, near 921, pass 507
- Void (no stat): 0
- fewer than 5 counted games: 4032
- median line zero: 523
- Props with no price (excluded from units/ROI): 14813
- Positions are those on the player's previous game row; schedule context (team, venue, rest) is taken from the replayed week's own game row.

## Sensitivity (not tuned)

| pass_bar | qualified | hit rate | ROI |
|---|---|---|---|
| 0.85 | 0 | - | - |
| 0.95 | 0 | - | - |
