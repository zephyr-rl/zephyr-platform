"""Owner's explicit request (2026-12-26): deliver order 52c335e3 (Zephyr), one account, once."""
import asyncio
from datetime import timedelta
from sqlalchemy import func, select, text
from app.connectors.base import OrderState
from app.connectors.runtime import open_connector
from app.core.audit import Actor
from app.core.config import get_settings
from app.core.platform import build_platform
from app.modules.deliveries import service
from app.orders.models import Fulfilment, FulfilmentState, Order, Reservation
from app.stores.models import MarketplaceConnection
OID = "52c335e3-87c7-4461-00df-08df602d6033"
def a(x): return str(x).encode("ascii", "replace").decode()
async def show(s, fid):
    f = await s.get(Fulfilment, fid, populate_existing=True)
    print("STATE", f.state.value, "| error:", a(f.last_error))
    for e in (await s.execute(text("select at,event,left(message,160) from fulfilment_events where fulfilment_id=:f order by at desc limit 7"), {"f": fid})).all()[::-1]: print("  ", e[0].strftime("%H:%M:%S"), a(e[1]), "|", a(e[2]))
    return f
async def main():
    p = build_platform(get_settings()); actor = Actor.system("claude:owner-asked-deliver-order")
    try:
        async with p.db.sessionmaker() as s:
            order = await s.scalar(select(Order).where(Order.remote_id == OID, Order.store_id == 1))
            f = await s.scalar(select(Fulfilment).where(Fulfilment.order_id == order.id).with_for_update())
            fid = f.id
            used = await s.scalar(select(func.count()).select_from(Reservation).where(Reservation.fulfilment_id == fid))
            if f.state is not FulfilmentState.needs_attention or f.shadow or used or f.units != 1:
                print("STOP: unexpected state", f.state.value, "reservations", used, "units", f.units); return
            conn = await s.scalar(select(MarketplaceConnection).where(MarketplaceConnection.id == order.connection_id))
            c = await open_connector(s, p, conn)
            try:
                live = await c.get_order(OID)
                chat = await c.chat_list_messages(order.conversation_id, order.remote_created_at - timedelta(minutes=5))
            finally: await c.aclose()
            if live.state is not OrderState.paid: print("STOP: order is", live.state); return
            for m in chat: print("  CHAT", m.sent_at.strftime("%H:%M:%S"), f"SELLER [{len(m.text)} chars]" if m.from_seller else "BUYER " + repr(a(m.text[:160])))
            mine = [m for m in chat if m.from_seller][1:]  # after the automatic question
            if any(len(m.text) > 120 or "password" in m.text.lower() or ("@" in m.text and ":" in m.text) for m in mine):
                print("STOP: the seller may already have sent an account"); return
            if [m for m in chat if not m.from_seller][-1:] and "cancel" in [m for m in chat if not m.from_seller][-1].text.lower():
                print("STOP: the buyer's last message mentions cancel"); return
            f.buyer_confirmed_at = service.utcnow()
            service.note(s, f, "confirmed", "Confirmed by the owner (asked for this delivery in chat).", actor=actor)
            await service.retry(s, actor, f)
            await s.commit(); print("QUEUED")
        for _ in range(12):
            await asyncio.sleep(3)
            async with p.db.sessionmaker() as s:
                f = await s.get(Fulfilment, fid)
                if f.state in (FulfilmentState.done, FulfilmentState.needs_attention): break
        async with p.db.sessionmaker() as s:
            await show(s, fid)
            c = await open_connector(s, p, await s.get(MarketplaceConnection, conn.id))
            try: print("LIVE", (await c.get_order(OID)).state)
            finally: await c.aclose()
            print("available in pool:", (await s.execute(text("select p.name,count(*) from stock_items i join stock_pools p on p.id=i.pool_id where i.pool_id=46 and i.state='available' group by 1"))).all())
    finally: await p.db.dispose()
asyncio.run(main())
