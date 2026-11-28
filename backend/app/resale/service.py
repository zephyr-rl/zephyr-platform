"""Resale: buy the FunPay lot of a listing for each sale and hand on what it delivers.

Never buys twice for one order: a ``ResalePurchase`` row (unique per fulfilment) is written as
"buying" and committed right before the payment is sent. If anything is unclear after that,
the row stays "unclear" and the order waits for a person; it is never bought again by itself.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, events
from app.core.crypto import mask
from app.core.db import utcnow
from app.core.platform import Platform
from app.listings.models import DeliveryMode, Listing
from app.orders.models import Fulfilment
from app.resale import funpay
from app.resale.models import FunPayAccount, PurchaseState, ResalePurchase

log = logging.getLogger(__name__)

KEY_CONTEXT = "funpay:golden_key"
DELIVERED_CONTEXT = "resale:delivered"
PRICE_JOB = "resale.prices"

# Tests swap this to talk to a fake FunPay.
client_factory: Callable[[str], funpay.FunPayClient] = lambda key: funpay.FunPayClient(key)  # noqa: E731


class ResaleError(Exception):
    """The order cannot be bought now; it waits for a person (message says why)."""


async def account(session: AsyncSession) -> FunPayAccount | None:
    return await session.scalar(select(FunPayAccount).limit(1))


async def set_key(
    session: AsyncSession, platform: Platform, actor: audit.Actor, golden_key: str
) -> FunPayAccount:
    key = golden_key.strip()
    if len(key) < 16:
        raise ResaleError("That does not look like a FunPay golden_key.")
    async with client_factory(key) as client:
        try:
            username, balance = await client.account()
        except funpay.FunPayError as exc:
            raise ResaleError(str(exc)) from None
    row = await account(session) or FunPayAccount(golden_key_encrypted="", key_hint="")
    row.golden_key_encrypted = platform.secrets.encrypt(key, context=KEY_CONTEXT)
    row.key_hint = mask(key)
    row.username, row.balance, row.checked_at, row.last_error = username, balance, utcnow(), None
    session.add(row)
    audit.record(
        session,
        actor,
        "resale.funpay_key_set",
        entity_type="funpay_account",
        entity_id=username or "?",
        after={"username": username, "key": row.key_hint},
    )
    await session.commit()
    return row


async def remove_key(session: AsyncSession, actor: audit.Actor) -> None:
    row = await account(session)
    if row is not None:
        await session.delete(row)
        audit.record(
            session,
            actor,
            "resale.funpay_key_removed",
            entity_type="funpay_account",
            entity_id=row.username or "?",
        )
        await session.commit()


async def _client(session: AsyncSession, platform: Platform) -> funpay.FunPayClient:
    row = await account(session)
    if row is None:
        raise ResaleError("No FunPay account is connected (Settings → FunPay).")
    return client_factory(platform.secrets.decrypt(row.golden_key_encrypted, context=KEY_CONTEXT))


async def refresh_account(session: AsyncSession, platform: Platform) -> FunPayAccount:
    row = await account(session)
    if row is None:
        raise ResaleError("No FunPay account is connected (Settings → FunPay).")
    async with await _client(session, platform) as client:
        try:
            row.username, row.balance = await client.account()
            row.last_error = None
        except funpay.FunPayError as exc:
            row.last_error = str(exc)
    row.checked_at = utcnow()
    await session.commit()
    return row


def _alert(session: AsyncSession, store_id: int, message: str) -> None:
    events.publish(session, "resale.alert", {"message": message}, store_id=store_id)


async def delivered_lines(platform: Platform, purchase: ResalePurchase) -> list[str]:
    if not purchase.delivered_encrypted:
        return []
    value = platform.secrets.decrypt_json(purchase.delivered_encrypted, context=DELIVERED_CONTEXT)
    return [str(x) for x in value]


async def purchase_for(
    session: AsyncSession, platform: Platform, fulfilment: Fulfilment, listing: Listing
) -> tuple[ResalePurchase, list[str]]:
    """Buy (once) for this order and return what FunPay delivered. Raises ResaleError when
    the order must wait for a person; an alert is published then."""
    row = await session.scalar(
        select(ResalePurchase).where(ResalePurchase.fulfilment_id == fulfilment.id)
    )
    if row is not None and row.state is PurchaseState.bought:
        lines = await delivered_lines(platform, row)
        if lines:
            return row, lines
        raise ResaleError(
            f"FunPay order {row.funpay_order} was paid but nothing delivered was read: "
            "check it on FunPay and deliver by hand."
        )
    if row is not None and row.state in (PurchaseState.buying, PurchaseState.unclear):
        raise ResaleError(
            "A FunPay payment for this order was sent and its result is unknown: check your "
            "FunPay purchases before doing anything (it is never bought twice by itself)."
        )
    if not listing.resale_offer_id or listing.resale_max_price is None:
        raise ResaleError("The listing has no FunPay lot or no price limit set.")
    if row is None:
        row = ResalePurchase(
            store_id=fulfilment.store_id,
            fulfilment_id=fulfilment.id,
            listing_id=listing.id,
            offer_id=listing.resale_offer_id,
            state=PurchaseState.failed,
        )
        session.add(row)
        await session.flush()
    row.offer_id = listing.resale_offer_id

    async def before_pay() -> None:
        row.state, row.error = PurchaseState.buying, None
        await session.commit()  # recorded before any money moves

    client = await _client(session, platform)
    try:
        result = await client.buy(
            listing.resale_offer_id, limit=listing.resale_max_price, before_pay=before_pay
        )
    except funpay.FunPayError as exc:
        row.state, row.error = PurchaseState.failed, str(exc)
        _alert(session, fulfilment.store_id, f"Resale not bought for “{listing.title[:60]}”: {exc}")
        await session.commit()
        raise ResaleError(str(exc)) from None
    except funpay.PurchaseUnclear as exc:
        row.state, row.error = PurchaseState.unclear, str(exc)
        _alert(
            session,
            fulfilment.store_id,
            f"Check your FunPay purchases: {exc} (order waits; it is not bought again).",
        )
        await session.commit()
        raise ResaleError(str(exc)) from None
    finally:
        await client.aclose()
    row.state = PurchaseState.bought
    row.funpay_order, row.price = result.order_id, result.charged
    row.delivered_encrypted = (
        platform.secrets.encrypt_json(result.delivered, context=DELIVERED_CONTEXT)
        if result.delivered
        else None
    )
    acct = await account(session)
    if acct is not None and result.balance_before is not None:
        acct.balance = result.balance_before - result.charged
        acct.checked_at = utcnow()
        if listing.resale_price is not None and acct.balance < listing.resale_price:
            _alert(
                session,
                fulfilment.store_id,
                f"FunPay balance is {acct.balance} USD after buying: not enough for the next sale "
                f"of “{listing.title[:60]}”. Top it up.",
            )
    audit.record(
        session,
        audit.Actor.system("resale"),
        "resale.bought",
        entity_type="fulfilment",
        entity_id=fulfilment.id,
        store_id=fulfilment.store_id,
        after={"funpay_order": result.order_id, "price": str(result.charged)},
    )
    await session.commit()
    if not result.delivered:
        raise ResaleError(
            f"FunPay order {result.order_id} was paid but nothing delivered was read yet: "
            "check it on FunPay."
        )
    return row, result.delivered


async def watch_prices(platform: Platform, store_id: int) -> int:
    """Read the price of every resale lot of a store; alert when it goes over the limit (once
    per crossing) and when it comes back. Returns how many lots were read."""
    read = 0
    async with platform.db.sessionmaker() as session:
        rows = list(
            await session.scalars(
                select(Listing).where(
                    Listing.store_id == store_id,
                    Listing.delivery_mode == DeliveryMode.resale,
                    Listing.resale_offer_id.is_not(None),
                    Listing.removed_remotely.is_(False),
                )
            )
        )
        if not rows:
            return 0
        acct = await account(session)
        key = (
            platform.secrets.decrypt(acct.golden_key_encrypted, context=KEY_CONTEXT) if acct else ""
        )
        async with client_factory(key) as client:
            for listing in rows:
                assert listing.resale_offer_id is not None
                try:
                    lot = await client.lot(listing.resale_offer_id)
                except funpay.FunPayError as exc:
                    log.warning("resale price of listing %s: %s", listing.id, exc)
                    continue
                read += 1
                listing.resale_price, listing.resale_price_at = lot.price_usd, utcnow()
                limit = listing.resale_max_price
                if limit is None:
                    continue
                over = lot.price_usd > limit
                if over and not listing.resale_price_alerted:
                    listing.resale_price_alerted = True
                    _alert(
                        session,
                        store_id,
                        f"FunPay price for “{listing.title[:60]}” went up to {lot.price_usd} USD, "
                        f"above your limit of {limit} USD. Sales are not bought until you raise "
                        "the limit or the price drops.",
                    )
                elif not over and listing.resale_price_alerted:
                    listing.resale_price_alerted = False
                    _alert(
                        session,
                        store_id,
                        f"FunPay price for “{listing.title[:60]}” is back to {lot.price_usd} USD "
                        f"(limit {limit} USD).",
                    )
        await session.commit()
    return read


def offer_id_from(text: str) -> str:
    """Accept a FunPay lot link or a bare id."""
    import re

    m = re.search(r"[?&]id=(\d+)", text) or re.fullmatch(r"\s*(\d{3,})\s*", text)
    if not m:
        raise ResaleError("Paste the FunPay lot link (…/lots/offer?id=…) or its number.")
    return m.group(1)
