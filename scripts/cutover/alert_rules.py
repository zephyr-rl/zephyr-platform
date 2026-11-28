"""Owner's request: send the important alerts of Zephyr to the "Zephyr chat" Discord channel."""
import asyncio

from sqlalchemy import select

from app.core.audit import Actor
from app.core.config import get_settings
from app.core.platform import build_platform
from app.notifications import service
from app.notifications.catalog import PRESETS_BY_KEY
from app.notifications.models import NotificationChannel, NotificationRule
from app.stores.models import Store

WANTED = [("failed", "Delivery needs you (Zephyr)"), ("error", "System error (Zephyr)"),
          ("resale", "Resale alert (Zephyr)")]


async def main() -> None:
    platform = build_platform(get_settings())
    actor = Actor.system("claude:owner-asked-alert-rules")
    try:
        async with platform.db.sessionmaker() as s:
            store = await s.scalar(select(Store).where(Store.slug == "zephyr"))
            channel = await s.scalar(select(NotificationChannel).where(NotificationChannel.name == "Zephyr chat"))
            assert store and channel
            for key, name in WANTED:
                preset = PRESETS_BY_KEY[key]
                exists = await s.scalar(select(NotificationRule).where(
                    NotificationRule.store_id == store.id, NotificationRule.event_type == preset.event_type))
                if exists:
                    print("already:", exists.name); continue
                r = await service.create_rule(s, actor, name=name, event_type=preset.event_type,
                                              channel_id=channel.id, store_id=store.id,
                                              template=dict(preset.template))
                print("created:", r.name, "->", channel.name)
            await s.commit()
    finally:
        await platform.db.dispose()

asyncio.run(main())
