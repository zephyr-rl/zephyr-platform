"""Owner's request (2026-12-19): Kawai and Jewelry get the "Delivery needs you" and "System error"
Discord alerts, in the same channel as each store's buyer-message alerts."""
import asyncio

from sqlalchemy import select

from app.core.audit import Actor
from app.core.config import get_settings
from app.core.platform import build_platform
from app.notifications import service
from app.notifications.catalog import PRESETS_BY_KEY
from app.notifications.models import NotificationChannel, NotificationRule
from app.stores.models import Store

STORES = {"kawai": "Kawai", "jewelry": "Jewelry"}
WANTED = [("failed", "Delivery needs you"), ("error", "System error")]


async def main() -> None:
    platform = build_platform(get_settings())
    actor = Actor.system("claude:owner-asked-alert-rules")
    try:
        async with platform.db.sessionmaker() as s:
            print("channels:", [c.name for c in await s.scalars(select(NotificationChannel))])
            for slug, label in STORES.items():
                store = await s.scalar(select(Store).where(Store.slug == slug))
                assert store is not None
                chat_rule = await s.scalar(select(NotificationRule).where(
                    NotificationRule.store_id == store.id,
                    NotificationRule.event_type == "chat.message_received"))
                assert chat_rule is not None, f"{slug}: no buyer-message rule to copy the channel from"
                channel = await s.get(NotificationChannel, chat_rule.channel_id)
                for key, name in WANTED:
                    preset = PRESETS_BY_KEY[key]
                    exists = await s.scalar(select(NotificationRule).where(
                        NotificationRule.store_id == store.id,
                        NotificationRule.event_type == preset.event_type))
                    if exists:
                        print(slug, "already:", exists.name)
                        continue
                    r = await service.create_rule(s, actor, name=f"{name} ({label})",
                                                  event_type=preset.event_type, channel_id=channel.id,
                                                  store_id=store.id, template=dict(preset.template))
                    print(slug, "created:", r.name, "->", channel.name)
            await s.commit()
    finally:
        await platform.db.dispose()


asyncio.run(main())
