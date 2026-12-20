"""
Celery application + Beat schedule for YetAI background workers.

Task groups:
- etl_pipeline (Development-u9t): nightly run of the prediction-generation
  pipeline (ports YetiBets's nba_update_runner.py + sibling sport orchestrators).

Per Development-vir (2026-05-17): no Discord notifications. Alerts route through
WebSocket + Twilio only.
"""

from celery import Celery
from celery.schedules import crontab
from kombu import Queue

from app.core.redis_broker import pick_redis_url

_broker_url = pick_redis_url()

celery_app = Celery(
    "yetai",
    broker=_broker_url,
    backend=_broker_url,
    include=[
        "app.tasks.etl_pipeline",
        "app.tasks.games_sync",
        "app.tasks.health",
        "app.tasks.auto_pick",
        "app.tasks.settle_yetai_bets",
        "app.tasks.yetai_settlement_alert",
        "app.tasks.expire_pending_picks",
        "app.tasks.model_review",
        "app.tasks.odds_credit_alert",
        "app.tasks.league_vault_sync",
        "app.tasks.fair_price",
        "app.tasks.arbitrage",
        "app.tasks.odds_retention",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="America/New_York",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    # Redis redelivers unacked messages after visibility_timeout (default 1h).
    # mlb.rebuild_profiles routinely runs 2–3h; without a higher timeout the
    # same task_id is re-queued while still executing and blocks concurrency=1
    # workers from picking up run_mlb_update_pipeline (manual or beat).
    broker_transport_options={"visibility_timeout": 86400},
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=15,
    redis_socket_connect_timeout=15,
    redis_socket_timeout=15,
)

# === Queues ===
# Time-critical, short YetAI Bets work has its own queue so it is never stuck
# behind an hour-long ETL task on a concurrency=1 worker. Routing lives only
# here (task_routes, by task name); everything else stays on the default queue.
# A worker started without -Q consumes every queue in task_queues, so the
# single-worker deployment keeps running both (see app/worker_role.py and
# docs/runbooks/bets-worker.md).
DEFAULT_QUEUE = "celery"
BETS_QUEUE = "yetai_bets"
BETS_QUEUE_TASKS = (
    "yetai_bets.settle",
    "yetai_bets.settlement_alert",
    "auto_pick.yetai_bets",
    "auto_pick.expire_pending",
    # Seconds per run, and useless after tip-off: the window is the 25 minutes before.
    "app.tasks.etl_pipeline.nba.close_capture",
    # Seconds per run (reads the snapshot table only) and useless if it waits behind an
    # hour-long ETL task: a quote older than 30 minutes is not flagged.
    "fair_price.shadow_flag",
    # Seconds per run; a scan that waits behind an ETL task finds only stale quotes.
    "arbitrage.poll_and_scan",
)
celery_app.conf.task_default_queue = DEFAULT_QUEUE
# Explicit routing keys: Queue(name) alone binds every queue to the "celery" key
# on the default exchange, so a message published by key would reach both queues.
celery_app.conf.task_queues = (
    Queue(DEFAULT_QUEUE, routing_key=DEFAULT_QUEUE),
    Queue(BETS_QUEUE, routing_key=BETS_QUEUE),
)
celery_app.conf.task_routes = {name: {"queue": BETS_QUEUE} for name in BETS_QUEUE_TASKS}

# Use the custom DB-backed scheduler so admin edits to the 7 catalog
# orchestrators' schedules take effect within ~30s without restarting beat.
celery_app.conf.beat_scheduler = "app.core.db_scheduler.DatabaseScheduler"

celery_app.conf.beat_schedule = {
    # Popular-games DB cache (Odds API + ESPN broadcast metadata).
    # One Odds API request per sport per run (4 sports). Cap at 3 runs/day
    # to stay within Odds API quota goals.
    "sync-games-cache-thrice-daily": {
        "task": "app.tasks.games_sync.sync_games_cache",
        "schedule": crontab(hour=[6, 14, 22], minute=0),
        "options": {"expires": 10800},
    },
    # YetAI Bets settlement — always on, independent of the API-process scheduler.
    "settle-yetai-bets": {
        "task": "yetai_bets.settle",
        "schedule": crontab(minute="*/15"),
        "options": {"expires": 600},
    },
    # Hourly: bets stuck unsettled / voided (alert only when state changed).
    "yetai-settlement-alert": {
        "task": "yetai_bets.settlement_alert",
        "schedule": crontab(minute=15),
        "options": {"expires": 1800},
    },
    # === ETL pipeline (u9t) — overnight orchestrator ===
    "nba-update-pipeline-daily": {
        "task": "app.tasks.etl_pipeline.run_nba_update_pipeline",
        "schedule": crontab(hour=3, minute=30),
    },
    "nba-pregame-refresh": {
        "task": "app.tasks.etl_pipeline.run_nba_pregame_refresh",
        "schedule": crontab(hour=[11, 17], minute=0),  # ET (celery tz)
        "options": {"expires": 7200},
    },
    # Lineups are due 30 minutes before a 19:00 ET tip, so this re-run picks up late
    # scratches. Games that have started are skipped by active_players_not_started.
    # Respects NBA_PREGAME_REFRESH_ENABLED; spends Odds API credits like the others.
    "nba-pregame-refresh-late": {
        "task": "app.tasks.etl_pipeline.run_nba_pregame_refresh",
        "schedule": crontab(hour=18, minute=30),  # ET (celery tz)
        "options": {"expires": 3600},
    },
    # Streak Finder board (no Odds API credits); NBA_STREAK_FINDER_ENABLED gates it.
    "nba-streak-finder": {
        "task": "app.tasks.etl_pipeline.nba.streak_finder",
        "schedule": crontab(hour=10, minute=30),  # ET (celery tz)
        "options": {"expires": 3600},
    },
    # Closing prop lines: one call per NBA event in the ~25 min before tip-off. Runs that
    # find no event in the window cost nothing (the events list is free), so the window
    # also covers weekend afternoon tips.
    "nba-close-capture": {
        "task": "app.tasks.etl_pipeline.nba.close_capture",
        "schedule": crontab(minute="*/10", hour="11-23"),  # ET (celery tz)
        "options": {"expires": 540},
    },
    # Fair-price shadow study: flag (all day: the 30-min max quote age means an off-hours
    # fetch such as the 03:30 NBA pipeline must be seen within 30 min), grade, monthly refit.
    # Kill switch FAIR_PRICE_SHADOW_ENABLED is read by the flag task.
    "fair-price-shadow-flag": {
        "task": "fair_price.shadow_flag",
        "schedule": crontab(minute="*/10"),
        "options": {"expires": 540},
    },
    "fair-price-shadow-grade": {
        "task": "fair_price.shadow_grade",
        "schedule": crontab(hour=8, minute=30),  # ET (celery tz)
        "options": {"expires": 10800},
    },
    # odds_line_snapshots retention: games older than ODDS_SNAPSHOT_KEEP_DAYS (default 45)
    # keep only each book's opening and closing quote. No-op unless
    # ODDS_SNAPSHOT_PRUNE_ENABLED is set. Runbook: docs/runbooks/odds-snapshot-retention.md.
    "odds-snapshots-prune": {
        "task": "odds_snapshots.prune",
        "schedule": crontab(hour=4, minute=45),  # ET (celery tz)
        "options": {"expires": 10800},
    },
    "fair-price-fit-weights": {
        "task": "fair_price.fit_weights",
        "schedule": crontab(hour=6, minute=0, day_of_month=2),  # ET (celery tz)
        "options": {"expires": 86400},
    },
    # Watches the yetai_bets queue from the default queue: alerts when nothing
    # is consuming it (backlog), which a task on that queue could never report.
    "yetai-bets-queue-watch": {
        "task": "app.tasks.health.bets_queue_watch",
        "schedule": crontab(minute="*/10"),
        "options": {"expires": 540},
    },
    # NHL pregame refresh (starters, saves/shots/totals lines) every 2 hours at :45, ET.
    # Each run refreshes only unstarted games starting within 3h15m (PREGAME_WINDOW), so
    # matinees get a 10:45 run and 19:00+ games still get 16:45 before the 18:00 auto pick.
    "nhl-pregame-refresh": {
        "task": "app.tasks.etl_pipeline.run_nhl_pregame_refresh",
        "schedule": crontab(hour="10,12,14,16,18,20", minute=45),  # ET (celery tz)
        "options": {"expires": 3600},
    },
    "nba-spreads-accuracy-morning": {
        "task": "app.tasks.etl_pipeline.nba.spreads_accuracy",
        "schedule": crontab(hour=5, minute=5),
    },
    # === Auto-pick orchestrator (Task 14) — on unless AUTO_YETAI_PICKS_ENABLED=false ===
    # Beat entries below are added conditionally after this dict is built.
    "nfl-update-pipeline-daily": {
        "task": "app.tasks.etl_pipeline.run_nfl_update_pipeline",
        "schedule": crontab(hour=4, minute=30),
    },
    # Gameday late availability — refresh QB/kicker boards as Q→Out locks in,
    # then reprice spreads/totals (QB-out ±3.5). Horizon matches game lines (14d).
    # Sun 10:00 / 11:30 / 15:30 ET; Mon 17:00 / 18:15 MNF; Thu 10:00 / 17:00 / 19:00 TNF;
    # Sat 11:30. The 11:30 runs finish before the 12:30 auto-pick run (13:00 kickoffs).
    "nfl-gameday-availability-sun-am": {
        "task": "app.tasks.etl_pipeline.run_nfl_gameday_availability",
        "schedule": crontab(hour=10, minute=0, day_of_week="0"),
        "options": {"expires": 7200},
    },
    "nfl-gameday-availability-sun-mid": {
        "task": "app.tasks.etl_pipeline.run_nfl_gameday_availability",
        "schedule": crontab(hour=11, minute=30, day_of_week="0"),
        "options": {"expires": 7200},
    },
    "nfl-gameday-availability-sun-pm": {
        "task": "app.tasks.etl_pipeline.run_nfl_gameday_availability",
        "schedule": crontab(hour=15, minute=30, day_of_week="0"),
        "options": {"expires": 7200},
    },
    # Mon/Thu 17:00 ET: the runs that matter for MNF/TNF, before the last auto-pick
    # run (18:00) so those picks see the refreshed availability.
    "nfl-gameday-availability-mon-pre-pick": {
        "task": "app.tasks.etl_pipeline.run_nfl_gameday_availability",
        "schedule": crontab(hour=17, minute=0, day_of_week="1"),
        "options": {"expires": 1800},
    },
    # Informational only (board, after the last pick run at 18:00): no pick sees it.
    # 18:15, not 18:00, so it never runs alongside the 18:00 pick run.
    "nfl-gameday-availability-mon": {
        "task": "app.tasks.etl_pipeline.run_nfl_gameday_availability",
        "schedule": crontab(hour=18, minute=15, day_of_week="1"),
        "options": {"expires": 7200},
    },
    "nfl-gameday-availability-thu-am": {
        "task": "app.tasks.etl_pipeline.run_nfl_gameday_availability",
        "schedule": crontab(hour=10, minute=0, day_of_week="4"),
        "options": {"expires": 7200},
    },
    "nfl-gameday-availability-thu-pre-pick": {
        "task": "app.tasks.etl_pipeline.run_nfl_gameday_availability",
        "schedule": crontab(hour=17, minute=0, day_of_week="4"),
        "options": {"expires": 1800},
    },
    # Informational only (board, after the last pick run at 18:00): no pick sees it.
    "nfl-gameday-availability-thu-pm": {
        "task": "app.tasks.etl_pipeline.run_nfl_gameday_availability",
        "schedule": crontab(hour=19, minute=0, day_of_week="4"),
        "options": {"expires": 7200},
    },
    "nfl-gameday-availability-sat": {
        "task": "app.tasks.etl_pipeline.run_nfl_gameday_availability",
        "schedule": crontab(hour=11, minute=30, day_of_week="6"),
        "options": {"expires": 7200},
    },
    # NFL Streak Finder board (no Odds API credits); NFL_STREAK_FINDER_ENABLED gates it
    # inside run(), like the other NFL beat entries there is no beat-level season gate.
    "nfl-streak-finder": {
        "task": "app.tasks.etl_pipeline.nfl.streak_finder",
        "schedule": crontab(hour=11, minute=30, day_of_week="2-6"),  # ET (celery tz)
        "options": {"expires": 3600},
    },
    # Midweek anytime-TD refresh (Tue–Fri 11:00 ET) — Odds + board without full NFL run.
    "nfl-anytime-td-pipeline-midweek": {
        "task": "app.tasks.etl_pipeline.run_nfl_anytime_td_pipeline",
        "schedule": crontab(hour=11, minute=0, day_of_week="2-5"),
    },
    "nhl-update-pipeline-daily": {
        "task": "app.tasks.etl_pipeline.run_nhl_update_pipeline",
        "schedule": crontab(hour=5, minute=0),
    },
    # Fantasy player analytics — Tuesday morning after MNF (Sep–Jan)
    "fantasy-player-analytics-weekly": {
        "task": "app.tasks.etl_pipeline.fantasy.sync_player_analytics",
        "schedule": crontab(hour=6, minute=30, day_of_week=2),
        "options": {"expires": 86400},
    },
    # League Vault — re-ingest public pilots + force-recompute (Tue after analytics).
    # Disable with LEAGUE_VAULT_AUTO_SYNC=false. ESPN sites need ESPN_S2 + ESPN_SWID.
    "league-vault-weekly-sync": {
        "task": "app.tasks.league_vault_sync.sync_all_vault_sites",
        "schedule": crontab(hour=7, minute=15, day_of_week=2),
        "options": {"expires": 86400},
    },
}


# === Seasonal sports (off-season: disabled) ===
# The MLB and WNBA seasons are over, so their beat entries are only registered
# when explicitly enabled. Set MLB_JOBS_ENABLED=true / WNBA_JOBS_ENABLED=true
# (and restart beat) when the next season starts.
_WNBA_BEAT_SCHEDULE = {
    # === WNBA ETL pipeline (Phase 1) — added 2026-05-21 ===
    # All entries are season-gated within the task body (May 1 – October 31).
    "wnba-update-pipeline-daily": {
        "task": "app.tasks.etl_pipeline.run_wnba_update_pipeline",
        "schedule": crontab(hour=3, minute=0),
    },
    "wnba-update-game-lines-thrice-daily": {
        "task": "app.tasks.etl_pipeline.wnba.update_game_lines",
        "schedule": crontab(hour=[6, 14, 22], minute=10),
        "options": {"expires": 10800},
    },
    "wnba-update-injuries-every-2h": {
        "task": "app.tasks.etl_pipeline.wnba.update_injury_status",
        "schedule": crontab(minute=0, hour="*/2"),
        "options": {"expires": 6600},
    },
    # Slow stats.wnba.com dashboards — not in hourly pregame orchestrator.
    "wnba-update-team-stats-daily": {
        "task": "app.tasks.etl_pipeline.run_wnba_team_stats_daily",
        "schedule": crontab(hour=4, minute=30),
        "options": {"expires": 14400},
    },
    "wnba-projectors-pregame-hourly": {
        "task": "app.tasks.etl_pipeline.run_wnba_update_pipeline",
        "schedule": crontab(minute=0, hour="9-22"),
        "options": {"expires": 7200},
    },
    "wnba-store-actuals-morning": {
        "task": "app.tasks.etl_pipeline.wnba.store_actuals",
        "schedule": crontab(hour=4, minute=0),
    },
    "wnba-totals-accuracy-morning": {
        "task": "app.tasks.etl_pipeline.wnba.totals_accuracy",
        "schedule": crontab(hour=5, minute=0),
    },
    "wnba-spreads-accuracy-morning": {
        "task": "app.tasks.etl_pipeline.wnba.spreads_accuracy",
        "schedule": crontab(hour=5, minute=10),
    },
}

_MLB_BEAT_SCHEDULE = {
    # First run at 10 AM ET — MLB probable starters are usually complete by
    # then. Safety net at 2 PM ET catches anything that wasn't posted earlier
    # (the pipeline preserves existing rows when the schedule API is empty,
    # so the later run effectively retries).
    "mlb-statcast-incremental": {
        "task": "app.tasks.etl_pipeline.mlb.statcast_incremental",
        "schedule": crontab(hour=9, minute=30),
    },
    # Overnight so ~3h rebuild finishes before morning statcast + projections.
    "mlb-profile-rebuild": {
        "task": "app.tasks.etl_pipeline.mlb.rebuild_profiles",
        "schedule": crontab(hour=5, minute=0),
        "options": {"expires": 21600},
    },
    "mlb-projections-daily": {
        "task": "app.tasks.etl_pipeline.run_mlb_update_pipeline",
        "schedule": crontab(hour=14, minute=0),
    },
    "mlb-projections-safety-net": {
        "task": "app.tasks.etl_pipeline.run_mlb_update_pipeline",
        "schedule": crontab(hour=18, minute=0),
    },
    "mlb-actuals-daily": {
        "task": "app.tasks.etl_pipeline.run_mlb_store_actuals",
        "schedule": crontab(hour=4, minute=30),
    },
}


import os

# Register Celery signal handlers for admin pipeline notifications. Import
# side effect: @task_prerun / @task_postrun / @task_failure decorators run.
from app.core import celery_signals  # noqa: E402,F401

if os.getenv("WNBA_JOBS_ENABLED", "false").lower() == "true":
    celery_app.conf.beat_schedule.update(_WNBA_BEAT_SCHEDULE)

if os.getenv("MLB_JOBS_ENABLED", "false").lower() == "true":
    celery_app.conf.beat_schedule.update(_MLB_BEAT_SCHEDULE)


from app.services.auto_pick.candidate import (  # noqa: E402
    EVENING_RUN_ET,
    MORNING_RUN_ET,
)


def auto_picks_enabled() -> bool:
    """Default on; AUTO_YETAI_PICKS_ENABLED=false/0/no/off is the kill switch."""
    return os.getenv("AUTO_YETAI_PICKS_ENABLED", "true").strip().lower() not in (
        "false",
        "0",
        "no",
        "off",
    )


# Daily model review email, 09:45 ET: after overnight pipelines, accuracy grading
# (03:30-05:10) and the 09:30 scorecard. Kill switch is read by the task itself.
celery_app.conf.beat_schedule["model_review_daily"] = {
    "task": "model_review.daily",
    "schedule": crontab(hour=9, minute=45),
}

# Daily 09:40 ET, just before the model review: run-out alert from the Odds API bill.
celery_app.conf.beat_schedule["odds_credits_runout_alert"] = {
    "task": "odds_credits.runout_alert",
    "schedule": crontab(hour=9, minute=40),
}

# Arbitrage poll+scan; the task is a no-op unless ARBITRAGE_ENABLED is set.
_ARB_INTERVAL = float(os.getenv("ARB_POLL_INTERVAL_SECONDS", "300"))
celery_app.conf.beat_schedule["arbitrage-poll-and-scan"] = {
    "task": "arbitrage.poll_and_scan",
    "schedule": _ARB_INTERVAL,
    "options": {"expires": _ARB_INTERVAL},
}

if auto_picks_enabled():
    # Celery timezone is America/New_York: these are ET wall times. Each run follows an NBA
    # refresh (11:00 and 17:00) by enough time for it to finish, so picks use fresh prices.
    # The morning run is 12:30 ET so 13:00 NFL kickoffs and afternoon NBA tips are included.
    # The morning run leaves one slot for the evening run, which fills the day to the cap.
    celery_app.conf.beat_schedule["auto_pick_yetai_bets_daily"] = {
        "task": "auto_pick.yetai_bets",
        "schedule": crontab(hour=MORNING_RUN_ET.hour, minute=MORNING_RUN_ET.minute),
        "kwargs": {"reserve_slots": 1},
        # Drops a copy redelivered ~24h later (visibility_timeout) after a worker
        # was killed mid-run, while still allowing a run that starts a little late.
        "options": {"expires": 10800},
    }
    celery_app.conf.beat_schedule["auto_pick_yetai_bets_topup"] = {
        "task": "auto_pick.yetai_bets",
        "schedule": crontab(hour=EVENING_RUN_ET.hour, minute=EVENING_RUN_ET.minute),
        "options": {"expires": 10800},
    }
    celery_app.conf.beat_schedule["expire_pending_yetai_picks"] = {
        "task": "auto_pick.expire_pending",
        "schedule": crontab(minute="*/5"),
        "options": {"expires": 240},
    }


# Every beat entry gets an `expires`: with task_acks_late and a 24 h visibility_timeout,
# a message left unacked by a killed worker is redelivered ~24 h later and would run a
# day late. 6 h is longer than any slot's tolerable lateness (the longest explicit
# expiry in this file is 6 h, MLB profile rebuild); entries that set their own keep it.
DEFAULT_BEAT_EXPIRES_S = 21600


def apply_default_expires(schedule: dict) -> None:
    for entry in schedule.values():
        entry.setdefault("options", {}).setdefault("expires", DEFAULT_BEAT_EXPIRES_S)


# Last, after every conditional entry (WNBA/MLB/auto-pick) is registered.
apply_default_expires(celery_app.conf.beat_schedule)
