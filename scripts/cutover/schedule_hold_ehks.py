"""Owner's request (2026-12-10): do not turn the Credits top-ups on while ehks is selling, and
send the "turn-on held" alert to the "Zephyr chat" Discord channel."""
import asyncio

from sqlalchemy import select

from app.core.audit import Actor
from app.core.config import get_settings
from app.core.platform import build_platform
from app.listings import schedule
from app.listings.models import Listing
from app.notifications import service
from app.notifications.catalog import PRESETS_BY_KEY
from app.notifications.models import NotificationChannel, NotificationRule
from app.stores.models import Store

OFFERS = ("a8c92a95-c094-4743-6761-08df1a2add47", "b8458191-61ea-441b-ca62-08df1973a9d3")


async def main() -> None:
    platform = build_platform(get_settings())
    actor = Actor.system("claude:owner-asked-hold-for-ehks")
    try:
        async with platform.db.sessionmaker() as s:
            store = await s.scalar(select(Store).where(Store.slug == "zephyr"))
            assert store is not None
            for listing in await s.scalars(
                select(Listing).where(Listing.store_id == store.id, Listing.remote_offer_id.in_(OFFERS))
            ):
                schedule.set_hold_sellers(s, actor, listing, ["ehks"])
                print("hold:", listing.id, listing.title, listing.platform, listing.kind,
                      f"{listing.schedule_off}-{listing.schedule_on}", "->", listing.schedule_hold_sellers)
            channel = await s.scalar(
                select(NotificationChannel).where(NotificationChannel.name == "Zephyr chat")
            )
            preset = PRESETS_BY_KEY["schedule-held"]
            exists = await s.scalar(select(NotificationRule).where(
                NotificationRule.store_id == store.id, NotificationRule.event_type == preset.event_type))
            if exists:
                print("rule already:", exists.name)
            elif channel is not None:
                r = await service.create_rule(s, actor, name="Scheduled turn-on held (Zephyr)",
                                              event_type=preset.event_type, channel_id=channel.id,
                                              store_id=store.id, template=dict(preset.template))
                print("rule created:", r.name, "->", channel.name)
            await s.commit()
    finally:
        await platform.db.dispose()


asyncio.run(main())
