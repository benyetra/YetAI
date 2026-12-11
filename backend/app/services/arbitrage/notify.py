"""Notify eligible users about NEW arbitrage rows (websocket + opted-in SMS), best effort.

The poller runs in a Celery worker, which holds no websockets: the websocket message is published
on Redis ARBITRAGE_WS_CHANNEL and the API process's AdminNotificationSubscriber relays it through
the shared ConnectionManager (app/core/admin_notification_subscriber.py).
"""

import asyncio
import json
import logging
import os

from app.models.database_models import User
from app.services import notification_router
from app.services.arbitrage import store

logger = logging.getLogger(__name__)

ARBITRAGE_WS_CHANNEL = "yetai.arbitrage"
SMS_MAX_PER_SCAN = 2


def _publish_ws(message: dict, user_ids: list) -> None:
    """One Redis publish per message; the API process fans it out to these users' sockets."""
    try:
        import redis

        from app.core.redis_broker import pick_redis_url

        redis.Redis.from_url(pick_redis_url()).publish(
            ARBITRAGE_WS_CHANNEL,
            json.dumps({"user_ids": user_ids, "message": message}, default=str),
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("arb ws publish failed: %s", exc)


def _min_edge() -> float:
    return float(os.getenv("ARB_NOTIFY_MIN_EDGE", "1.0"))


def _eligible_users(db) -> list:
    flag = store.arbitrage_flag()
    if flag == "off":
        return []
    from app.api.v1.predictions import ALLOWED_TIERS

    users = db.query(User).filter(User.is_active.is_(True)).all()
    out = []
    for u in users:
        tier = getattr(u.subscription_tier, "value", u.subscription_tier)
        if u.is_admin or (flag == "all" and tier in ALLOWED_TIERS):
            out.append(u)
    return out


def _sms_body(api: dict) -> str:
    legs = " / ".join(
        f"{lg['outcome'].title()} {lg['price_american']:+d} {lg['book']}"
        for lg in api["legs"]
    )
    line = f" {api['line']:g}" if api.get("line") is not None else ""
    return (
        f"[YetAI] Arb {api['edge_pct']:.2f}% {api['sport_key'].split('_')[-1].upper()} "
        f"{api['away_team']} @ {api['home_team']} {api['market']}{line}: {legs}"
    )[:300]


async def _notify(users: list, rows: list) -> None:
    # Texts cost money and one game can throw several book pairings at once: SMS the best few.
    sms_rows = sorted(rows, key=lambda r: -float(r.edge_pct))[:SMS_MAX_PER_SCAN]
    for row in rows:
        api = store.to_api(row)
        _publish_ws(
            {"type": "arbitrage_opportunity", "data": api}, [str(u.id) for u in users]
        )
        for u in users if row in sms_rows else ():
            try:
                ns = u.notification_settings or {}
                phone = (
                    ns.get("phone") or ns.get("phone_number") or ns.get("sms_number")
                )
                if ns.get("sms_enabled") and phone:
                    await notification_router._send_sms(str(phone), _sms_body(api))
            except Exception as exc:  # noqa: BLE001
                logger.warning("arb sms failed for user %s: %s", u.id, exc)


def notify_new(db, rows) -> int:
    """Notify for newly inserted rows at/above ARB_NOTIFY_MIN_EDGE; returns rows notified."""
    rows = [r for r in rows if float(r.edge_pct) >= _min_edge()]
    if not rows:
        return 0
    users = _eligible_users(db)
    if not users:
        return 0
    asyncio.run(_notify(users, rows))
    return len(rows)
