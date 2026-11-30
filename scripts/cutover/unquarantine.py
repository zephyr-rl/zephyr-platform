"""Put back on sale the accounts restock quarantined by mistake on 2026-11-30 (Eldorado refused
every Ranked Ready upload because the e-mail details were missing, not because of the accounts)."""
import asyncio
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.config import get_settings
from app.core.platform import build_platform
from app.stock.models import ItemState, StockItem, StockItemEvent

SINCE = datetime(2026, 11, 30, 16, 45, tzinfo=UTC)


async def main() -> None:
    platform = build_platform(get_settings())
    try:
        async with platform.db.sessionmaker() as s:
            ids = list(await s.scalars(
                select(StockItemEvent.item_id).where(
                    StockItemEvent.event == "quarantined", StockItemEvent.at >= SINCE,
                    StockItemEvent.actor_label == "system:restock",
                )
            ))
            items = list(await s.scalars(select(StockItem).where(
                StockItem.id.in_(ids), StockItem.state == ItemState.quarantined,
                StockItem.note.like("Refused by the marketplace:%"),
            )))
            for it in items:
                it.state, it.note = ItemState.available, None
                s.add(StockItemEvent(item_id=it.id, actor_label="system:claude:fix-ranked-ready",
                                     event="released", from_state="quarantined", to_state="available",
                                     batch="fix:2026-11-30",
                                     details={"reason": "quarantined by mistake: e-mail details were missing"}))
            await s.commit()
            print("put back on sale:", len(items))
    finally:
        await platform.db.dispose()

asyncio.run(main())
