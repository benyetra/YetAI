# Arbitrage scanner

Finds guaranteed-return pre-game arbs (h2h / spreads / totals; NBA, NFL, NHL, MLB, WNBA, NCAAF, NCAAMB)
across the `PROP_BOOKS` list. Celery task `arbitrage.poll_and_scan` (beat entry `arbitrage-poll-and-scan`):
polls The Odds API (the snapshot hook stores the rows), then scans stored `odds_line_snapshots`, upserts
`arb_opportunities`, closes arbs no longer found, and notifies on new ones. API: `GET /api/v1/arbitrage`.

## Env vars

| var | default | meaning |
|---|---|---|
| ARBITRAGE_ENABLED | `0` | `0` off (task is a no-op, 0 credits, API 404), `admin`, `1` all paid users |
| ARB_POLL_INTERVAL_SECONDS | 300 | beat interval |
| ARB_DAILY_CREDIT_BUDGET | 150 | own daily cap (credits, UTC day, budget group `arbitrage`) |
| ARB_MAX_QUOTE_AGE_SECONDS | 600 | quotes older than this are ignored |
| ARB_MAX_EDGE_PCT | 15 | edges above this are treated as bad data |
| ARB_NOTIFY_MIN_EDGE | 1.0 | min edge % for websocket/SMS |

## Credits

3 credits per sport per poll (3 markets x 1 region; the events call is free). At the default 150 cap that is
50 sport-polls/day, i.e. ~4 hours of 5-minute polling for one sport. Arb calls also count against the shared
`ODDS_API_DAILY_BUDGET`. With 5 sports in season (December) at 300 s the cap is spent ~30 minutes after the
UTC day starts (19:00 ET) and nothing is polled until the next UTC day; scans of snapshots written by other
jobs continue. Size the pair as `cap >= 3 * sports * 86400 / interval` (e.g. 5 sports, 1800 s -> 720/day). If Redis is down the poll is skipped (fail closed); the scan still runs on stored data.

## Turn on

Set `ARBITRAGE_ENABLED=admin` on the API and worker/beat, optionally raise `ARB_DAILY_CREDIT_BUDGET`, restart.

## Runbook (no arbs showing)

1. `scanned_at` in the API response: null/old means beat or the worker is not running the task.
2. Budget: `get_usage_by_group_sync(<utc day>)["arbitrage"]` vs cap; task result `skipped_budget`.
3. Snapshot freshness: newest `last_seen_at` in `odds_line_snapshots` per book must be within ARB_MAX_QUOTE_AGE_SECONDS.
4. Task result `skipped_no_events` high: nothing scheduled in the next 48h.

## Known limits

- The worker publishes websocket messages on Redis channel `yetai.arbitrage`; the API process's
  `AdminNotificationSubscriber` relays them to `/ws/{user_id}` sockets. If that subscriber is down, only SMS
  and the REST endpoint deliver.
- Snapshots do not store draws, so 3-way h2h never fires from stored data.
- prophetx is not polled. betrivers and novig are excluded entirely (see Books and exchange fees).

## Pacing and SMS cap

The poller's daily cap is paced evenly over the UTC day (`_allowed` in `app/tasks/arbitrage.py`), so a small
cap gives evenly spaced polls instead of running out minutes after the day starts. Uncapped polling of N
in-season sports every `ARB_POLL_INTERVAL_SECONDS` needs `3 * N * 86400 / interval` credits a day
(5 sports at 300 s = 4,320). At most 2 SMS are sent per scan, best edge first; websocket gets every new arb.

## Limiting sports

`ARB_SPORTS` (comma-separated Odds API sport keys, default `basketball_nba,americanfootball_nfl`) sets which
sports are polled. Two sports at 300 s = 1,728 credits a day (about 52K a month). Other sports are still
scanned for free from snapshots that existing jobs write, but those are refreshed far less often.

## Books and exchange fees

`ARB_BOOKS` (default: fanduel, draftkings, betmgm, williamhill_us, espnbet, hardrockbet, kalshi, polymarket_us)
is what the poller asks for. Keep it at 10 or fewer: an 11th book doubles the credits.

`ARB_EXCLUDED_BOOKS` (default `betrivers,novig`) lists books the detector never uses as a leg. Other jobs (NBA
lines) still store quotes from them, so leaving a book out of `ARB_BOOKS` alone does not keep it out of arbs.
Set it to an empty string to exclude none.

Exchange prices are quoted before fees, so the detector prices each leg after the taker fee
`rate * p * (1 - p)` per $1 contract. `ARB_BOOK_FEES` (default `kalshi:0.07,polymarket_us:0.11,polymarket:0.05`)
sets the rates. In a leg, `price_american` is what the exchange shows and `price_decimal` is what it pays after
the fee; `fee_rate` is the rate used. The Kalshi rate is not confirmed from Kalshi's schedule: check it.
Exchange quotes are resting orders of unknown size, so check the available size before staking.
