# YetAI agent notes

## Pre-commit quality gates (required)

Before **commit or push**, run formatters and tests for every area you changed; **fix failures and re-run until green**. See `.cursor/rules/yetai-pre-commit-gates.mdc`.

**Backend:** `cd backend && python3 -m black . && python3 -m black --check . && PYTHONPATH=. .venv/bin/python -m pytest -q`

**Frontend:** `cd frontend && npm run lint && npm run type-check && npm run test:ci`

Regenerate `docs/api/openapi*.json` after API route changes (`scripts/export_openapi.py`).

## Python formatting (required)

Backend CI enforces **Black** from `backend/`:

```bash
cd backend && python3 -m black .
cd backend && python3 -m black --check .
```

Before committing any change under `backend/`, run Black on touched files (or the whole tree) and include formatted files in the commit. See `.cursor/rules/yetai-python-black.mdc`.

## Seasonal jobs (MLB / WNBA)

MLB and WNBA Celery Beat jobs are **off** in the off-season. Set `MLB_JOBS_ENABLED=true` / `WNBA_JOBS_ENABLED=true` on the beat service and restart it when the next season starts. Entries live in `_MLB_BEAT_SCHEDULE` / `_WNBA_BEAT_SCHEDULE` in `backend/app/celery_app.py`.

## MLB Monte Carlo smoke (no deploy)

```bash
cd backend
PYTHONPATH=. .venv/bin/python scripts/smoke_mlb_monte_carlo.py
```

Game pipeline runs MC by default (`MLB_MC_ENABLED=1`). See `backend/docs/MLB_MONTE_CARLO.md`.

## MLB Ballpark Pal smoke (no deploy)

```bash
cd backend
PYTHONPATH=. .venv/bin/python scripts/smoke_mlb_ballpark_pal.py
```

Optional: `--live` (today's games count when `BALLPARK_PAL_ENABLED=1` and key set). See `backend/docs/MLB_BALLPARK_PAL.md`.

## MLB strikeouts quick check (no deploy)

```bash
cd backend
PYTHONPATH=. .venv/bin/python scripts/smoke_mlb_strikeouts.py
```

Optional: `--with-optional` (sklearn tests), `--live` (full `strikeouts.run()` against `DATABASE_URL`).

## MLB backtest historical odds (Odds API credits)

Prefetch dates into `scripts/mlb_backtest_cache.db` (~20 credits/date for h2h+totals):

```bash
cd backend
PYTHONPATH=. .venv/bin/python scripts/mlb_backfill_historical_odds.py \
  --from-csv scripts/mlb_backtest_results/backtest_<run>_YYYY-MM-DD.csv --max-dates 20 --dry-run
```

Set `ODDS_API_KEY` in `.env.production` (paid plan). Then rerun `scripts/mlb_backtest.py` **without** `--skip-odds`.

## MLB matchup profiles (no deploy)

```bash
cd backend
PYTHONPATH=. .venv/bin/python scripts/mlb_statcast_backfill.py --season 2024 --month 5
PYTHONPATH=. .venv/bin/python scripts/mlb_rebuild_profiles.py --as-of 2024-10-01
PYTHONPATH=. .venv/bin/python scripts/prod_verify_mlb_profiles.py
```

See `backend/docs/MLB_MATCHUP_PROFILES.md`.

## NBA season rollover (no deploy)

```bash
cd backend
PYTHONPATH=. .venv/bin/python scripts/nba_season_rollover_repair.py verify
```

Roster vs ESPN, offseason rows, misattributed ids. Each October add opening night to `app/services/etl/nba/_season.py`. See `backend/docs/NBA_ML_OPS.md`.

## NBA Streak Finder (no deploy)

Rules-based historical-evidence board for NBA props (not a proven edge). Off by default: `NBA_STREAK_FINDER_ENABLED` = `0` / `admin` / `1`.

```bash
cd backend
DATABASE_URL=<local db> PYTHONPATH=. .venv/bin/python scripts/nba_streak_backtest.py --start 2025-11-15 --end 2026-04-12 --markets rebounds,assists --t-minus 360
```

Rules, config, flags, runbook: `backend/docs/NBA_STREAK_FINDER.md`. Backtest: `docs/streak-finder-backtest-2026-11-30.md`.

## NFL Streak Finder (no deploy)

Rules-based historical-evidence board for NFL props (not a proven edge): Pass Yds, Rec Yds, Anytime TD; one board per week. Off by default: `NFL_STREAK_FINDER_ENABLED` = `0` / `admin` / `1`.

```bash
cd backend
DATABASE_URL=<local db> PYTHONPATH=. .venv/bin/python scripts/nfl_streak_backtest.py --start 2025-09-01 --end 2026-11-30 --synthetic-lines
```

Rules, config, flags, runbook (migrate, `scripts/nfl_streak_backfill.py`, flag `admin`): `backend/docs/NFL_STREAK_FINDER.md`. Backtest: `docs/nfl-streak-finder-backtest-2026-12-01.md`.

## NFL backtest (no deploy)

```bash
cd backend
PYTHONPATH=. .venv/bin/python scripts/nfl_backtest.py --quick
```

## Team logos (design UI)

MLB/NFL SVGs live under `frontend/public/team-logos/{mlb,nfl}/`. Other leagues are synced from ESPN’s public teams API:

```bash
cd backend && PYTHONPATH=. python3 scripts/download_espn_team_logos.py
```

Refreshes `frontend/public/team-logos/{nba,wnba,nhl,epl,mls,ucl,ncaaf,ncaab}/` and `frontend/src/lib/team-logo-registry.generated.ts`.

Team primary/secondary colors (same ESPN source):

```bash
cd backend && PYTHONPATH=. python3 scripts/sync_team_colors.py
```

Refreshes `frontend/src/lib/team-colors-registry.generated.ts`. UI lookups: `frontend/src/lib/team-colors.ts`.

## Gambly "Gamble It" (one-click betslips)

Projection/pick/bet-slip surfaces link to Gambly's Ask-Gambly entry (`https://gambly.com/chat?entry=ask-gambly&prompt=…&autoSubmit=1`), which turns the leg text into a one-click sportsbook betslip. Frontend-only URL hand-off (no API key). Builders: `frontend/src/lib/gambly.ts`; button: `frontend/src/components/yetai/GambleItButton.tsx`. Disable with `NEXT_PUBLIC_GAMBLY_ENABLED=0`.

## League Vault auto-sync

Public vault sites refresh on a **Tuesday 07:15 ET** Celery Beat job (`league-vault-weekly-sync` → re-ingest + force recompute). Snapshot GET also recomputes when `last_synced` is newer than the record book. Disable with `LEAGUE_VAULT_AUTO_SYNC=false`. Manual: `PYTHONPATH=. python3 scripts/league_vault/refresh_pilot.py`.

## Railway production deploy

**Railway Production Deploy** runs only on `backend/**`, `railway.json`, or workflow changes — not on frontend-only commits. Use **workflow_dispatch** if you need to redeploy API after a frontend-only push.

## OpenAPI / Swagger

Regenerate committed specs after API route changes:

```bash
cd backend && PYTHONPATH=. .venv/bin/python scripts/export_openapi.py
```

Outputs: `docs/api/openapi-public.json` (agents/apps), `docs/api/openapi-admin.json`, `docs/api/openapi.json`. Live UI: `/docs`, `/redoc`. See `docs/api/README.md`.

## Deployment

Production deploy: GitHub Actions workflow **Railway Production Deploy** (`workflow_dispatch` or push to `main` after CI passes). Deploys API and celery-worker.
