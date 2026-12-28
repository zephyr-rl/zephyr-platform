"""Offer schedule: pause an offer every day at one time and turn it back on at another.

Times are in the store's time zone. The window may cross midnight (off 01:00, on 09:00, or
off 23:30, on 08:00). The scheduler acts only when the wanted state changes, so pausing or
resuming an offer by hand in between is respected until the next scheduled time.

When a schedule is first saved inside the "off" window the offer is paused at once; inside the
"on" window nothing is done until the next off time (an offer you paused for another reason is
not turned on by saving a schedule).

In shadow mode the change is only recorded (the connector is the shadow one).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import ConnectorError, OfferState
from app.connectors.eldorado import market
from app.connectors.runtime import open_connector
from app.core import audit, events
from app.core.db import utcnow
from app.core.platform import Platform
from app.listings.models import Listing
from app.stores.models import MarketplaceConnection, Store

log = logging.getLogger(__name__)

RUN_JOB = "listings.schedule"
ACTOR = audit.Actor.system("offer-schedule")

Wanted = Literal["off", "on"]

READ_FAILED = "Could not read the offer state"
HOLD_RECHECK = timedelta(minutes=5)  # while held, the market is read again this often

MarketReader = Callable[[str], Awaitable[list[market.MarketOffer]]]


async def _read_market(platform_name: str) -> list[market.MarketOffer]:
    async with httpx.AsyncClient(timeout=15) as http:
        return await market.read(http, platform_name)


# Looked up on every use, so tests can swap in a fake market.
market_reader: MarketReader = _read_market


def hold_sellers(listing: Listing) -> list[str]:
    return [s.strip() for s in (listing.schedule_hold_sellers or "").split(",") if s.strip()]


def set_hold_sellers(
    session: AsyncSession, actor: audit.Actor, listing: Listing, sellers: list[str]
) -> None:
    """Sellers whose active offer stops the scheduled turn-on (empty: never held)."""
    names = list(dict.fromkeys(s.strip() for s in sellers if s.strip()))
    if names and (listing.kind != "topup" or market.platform_for(listing.platform) is None):
        raise ScheduleError(
            "Holding for other sellers works only for Rocket Pass top-up offers of one platform."
        )
    before = listing.schedule_hold_sellers
    listing.schedule_hold_sellers = ", ".join(names) or None
    if not names:
        listing.schedule_held_since = None
        listing.schedule_hold_override = False
        listing.schedule_hold_clear = False
    if before != listing.schedule_hold_sellers:
        audit.record(
            session,
            actor,
            "listing.schedule_hold_set",
            entity_type="listing",
            entity_id=listing.id,
            store_id=listing.store_id,
            before={"hold_sellers": before},
            after={"hold_sellers": listing.schedule_hold_sellers},
        )


def turn_on_anyway(session: AsyncSession, actor: audit.Actor, listing: Listing) -> None:
    """The owner confirms turning on a held offer: the next schedule run turns it on."""
    if listing.schedule_held_since is None:
        raise ScheduleError("This offer is not waiting for confirmation.")
    listing.schedule_hold_override = True
    listing.schedule_hold_checked_at = None
    audit.record(
        session,
        actor,
        "listing.schedule_hold_confirmed",
        entity_type="listing",
        entity_id=listing.id,
        store_id=listing.store_id,
        reason=listing.schedule_note,
    )


class ScheduleError(Exception):
    pass


def wanted(off: time, on: time, now: time) -> Wanted:
    """The state the schedule asks for at local time ``now``."""
    if off == on:
        raise ScheduleError("The pause and the turn-on times must differ.")
    if off < on:
        return "off" if off <= now < on else "on"
    return "off" if now >= off or now < on else "on"


def last_turn_on(on: time, local: datetime) -> datetime:
    """The most recent turn-on moment at or before local time ``local``."""
    moment = local.replace(hour=on.hour, minute=on.minute, second=0, microsecond=0)
    return moment if moment <= local else moment - timedelta(days=1)


def _end_hold(listing: Listing) -> None:
    listing.schedule_held_since = None
    listing.schedule_hold_checked_at = None
    listing.schedule_hold_override = False
    listing.schedule_hold_clear = False


def describe(off: time | None, on: time | None) -> str | None:
    if off is None or on is None:
        return None
    return f"Paused from {off:%H:%M} to {on:%H:%M} every day"


def set_schedule(
    session: AsyncSession,
    actor: audit.Actor,
    listing: Listing,
    off: time | None,
    on: time | None,
) -> None:
    if (off is None) != (on is None):
        raise ScheduleError("Set both times, or neither to remove the schedule.")
    if off is not None and on is not None:
        wanted(off, on, off)  # validates
    if listing.removed_remotely and off is not None:
        raise ScheduleError("This offer no longer exists on the marketplace.")
    before = describe(listing.schedule_off, listing.schedule_on)
    listing.schedule_off, listing.schedule_on = off, on
    listing.schedule_applied = None  # the next run decides from scratch
    listing.schedule_note = None
    audit.record(
        session,
        actor,
        "listing.schedule_set" if off is not None else "listing.schedule_removed",
        entity_type="listing",
        entity_id=listing.id,
        store_id=listing.store_id,
        before={"schedule": before},
        after={"schedule": describe(off, on)},
    )


async def run_store(platform: Platform, store_id: int, now: datetime | None = None) -> int:
    """Apply every due schedule of a store. Returns how many offers changed state."""
    now = now or utcnow()
    changed = 0
    async with platform.db.sessionmaker() as session:
        store = await session.get(Store, store_id)
        if store is None or not store.is_active:
            return 0
        local_now = now.astimezone(ZoneInfo(store.timezone))
        local = local_now.time().replace(second=0, microsecond=0)
        rows = list(
            await session.scalars(
                select(Listing).where(
                    Listing.store_id == store_id,
                    Listing.schedule_off.is_not(None),
                    Listing.schedule_on.is_not(None),
                    Listing.removed_remotely.is_(False),
                )
            )
        )
        due: list[tuple[Listing, Wanted]] = []
        for listing in rows:
            assert listing.schedule_off is not None and listing.schedule_on is not None
            want = wanted(listing.schedule_off, listing.schedule_on, local)
            # A hold belongs to one turn-on: it ends with the day, so the next turn-on decides
            # from scratch (an unconfirmed hold kept the offers off for days in December 2026).
            if listing.schedule_held_since is not None and (
                want == "off"
                or listing.schedule_held_since < last_turn_on(listing.schedule_on, local_now)
            ):
                _end_hold(listing)
                if want == "off":
                    listing.schedule_note = (
                        f"{local_now:%d/%m %H:%M}: stayed paused all day (nobody confirmed). "
                        f"Checked again at {listing.schedule_on:%H:%M}."
                    )
                await session.commit()
            if want == listing.schedule_applied:
                continue
            if listing.schedule_applied is None and want == "on":
                listing.schedule_applied = "on"
                listing.schedule_last_at = now
                await session.commit()
                continue
            if (
                want == "on"
                and listing.schedule_held_since is not None
                and not listing.schedule_hold_override
                and listing.schedule_hold_checked_at is not None
                and now - listing.schedule_hold_checked_at < HOLD_RECHECK
            ):
                continue  # held: the market is read again a few minutes later
            due.append((listing, want))
        if not due:
            return 0
        # The saved state can be old (it changes on Eldorado, by hand): read it live first.
        if not await _refresh_states(session, platform, [listing for listing, _ in due]):
            await session.commit()
            return 0  # tried again next minute
        for listing, want in due:
            if want == "on" and await _held(session, store, listing, now):
                await session.commit()
                continue
            if await _apply(session, platform, store, listing, want, now):
                changed += 1
            await session.commit()
    return changed


async def _refresh_states(
    session: AsyncSession, platform: Platform, listings: list[Listing]
) -> bool:
    """Update remote_state of these listings from the marketplace. False if it could not read."""
    by_connection: dict[int, list[Listing]] = {}
    for listing in listings:
        by_connection.setdefault(listing.connection_id, []).append(listing)
    for connection_id, group in by_connection.items():
        connection = await session.get(MarketplaceConnection, connection_id)
        assert connection is not None
        connector = await open_connector(session, platform, connection)
        try:
            live = {o.remote_id: o.state.value for o in await connector.list_offers()}
        except ConnectorError as exc:
            # Alert once per failure streak (it is retried every minute), not every minute.
            first_failure = not any(
                (listing.schedule_note or "").startswith(READ_FAILED) for listing in group
            )
            for listing in group:
                listing.schedule_note = f"{READ_FAILED}: {exc}"
            log.warning("schedule: reading offers failed: %s", exc)
            if first_failure:
                titles = ", ".join(f'"{listing.title[:60]}"' for listing in group)
                events.publish(
                    session,
                    "system.error",
                    {
                        "message": (
                            f"Offer schedule: could not read the offer state from the "
                            f"marketplace, so {titles} was not changed. Retrying every "
                            f"minute. Error: {exc}"
                        )
                    },
                    store_id=group[0].store_id,
                )
            return False
        finally:
            await connector.aclose()
        for listing in group:
            if listing.remote_offer_id in live:
                listing.remote_state = live[listing.remote_offer_id]
    return True


async def _held(session: AsyncSession, store: Store, listing: Listing, now: datetime) -> bool:
    """True when the turn-on must wait. At the turn-on time: held when a named seller is selling
    on the same platform (or the market cannot be read), with one alert. Once held, it stays
    paused until the owner confirms "Turn on anyway"; when the sellers stop, a second alert asks
    for that confirmation (they may be back a few minutes later). The hold ends with the day:
    see ``run_store``."""
    sellers = hold_sellers(listing)
    if (
        not sellers
        or listing.schedule_hold_override
        or listing.remote_state == OfferState.active.value
    ):
        return False
    local = now.astimezone(ZoneInfo(store.timezone))
    where = market.platform_for(listing.platform)
    names = ", ".join(sellers)
    plural = len(sellers) != 1
    listing.schedule_hold_checked_at = now
    seen: list[str] = []
    if where is None:
        reason = "the offer's platform is not clear, so the market could not be checked"
        clear = False
    else:
        try:
            offers = market.selling(await market_reader(where), sellers)
        except market.MarketError as exc:
            log.warning("schedule: market read failed: %s", exc)
            reason, clear = f"the Eldorado market could not be read ({exc})", False
        else:
            seen = list(dict.fromkeys(o.seller for o in offers))
            clear = not seen
            reason = (
                f"{names} {'are' if plural else 'is'} not selling on {where} now"
                if clear
                else f"{', '.join(seen)} {'is' if len(seen) == 1 else 'are'} selling on {where}"
            )
    held_before = listing.schedule_held_since is not None
    if clear and not held_before:
        return False  # nobody to wait for at the turn-on time: turn on as scheduled
    listing.schedule_held_since = listing.schedule_held_since or now
    listing.schedule_note = (
        f"{local:%d/%m %H:%M}: not turned on: {reason}. Waiting for your confirmation "
        "(“Turn on anyway”); the market is checked again every "
        f"{int(HOLD_RECHECK.total_seconds() // 60)} minutes."
    )
    if not held_before:
        _publish_hold(
            session,
            listing,
            where or listing.platform or "?",
            ", ".join(seen) or names,
            f"“{listing.title[:80]}” was not turned on at {local:%H:%M}: {reason}. "
            "It stays paused until you open Listings and press “Turn on anyway”. "
            f"You get another message if {names} stop{'' if plural else 's'} selling.",
        )
    elif clear and not listing.schedule_hold_clear:
        _publish_hold(
            session,
            listing,
            where or "?",
            names,
            f"{names} stopped selling on {where} ({local:%H:%M}). "
            f"“{listing.title[:80]}” is still paused: open Listings and press "
            "“Turn on anyway” if you want it on.",
        )
    listing.schedule_hold_clear = clear
    return True


def _publish_hold(
    session: AsyncSession, listing: Listing, where: str, sellers: str, message: str
) -> None:
    events.publish(
        session,
        "offer.schedule_held",
        {
            "listing_id": listing.id,
            "listing": listing.title,
            "platform": where,
            "sellers": sellers,
            "message": message,
        },
        store_id=listing.store_id,
    )


async def _apply(
    session: AsyncSession,
    platform: Platform,
    store: Store,
    listing: Listing,
    want: Wanted,
    now: datetime,
) -> bool:
    target = OfferState.paused if want == "off" else OfferState.active
    verb = "Paused" if want == "off" else "Turned on"
    local = now.astimezone(ZoneInfo(store.timezone))
    if listing.remote_state in (OfferState.closed.value, target.value):
        listing.schedule_held_since = None
        listing.schedule_hold_override = False
        listing.schedule_hold_clear = False
    if listing.remote_state == OfferState.closed.value:
        listing.schedule_applied = want
        listing.schedule_last_at = now
        listing.schedule_note = f"{local:%d/%m %H:%M}: closed on the marketplace, left as it is."
        return False
    if listing.remote_state == target.value:
        listing.schedule_applied = want
        listing.schedule_last_at = now
        listing.schedule_note = f"{local:%d/%m %H:%M}: already {target.value}."
        return False
    connection = await session.get(MarketplaceConnection, listing.connection_id)
    assert connection is not None
    connector = await open_connector(session, platform, connection)
    try:
        await connector.set_offer_state(listing.remote_offer_id, target)
    except ConnectorError as exc:
        listing.schedule_note = f"{local:%d/%m %H:%M}: could not change it: {exc}"
        if not exc.retryable:
            listing.schedule_applied = want  # do not retry every minute
            listing.schedule_last_at = now
        log.warning("schedule: listing %s -> %s failed: %s", listing.id, want, exc)
        events.publish(
            session,
            "system.error",
            {
                "message": (
                    f"Offer schedule: could not {'pause' if want == 'off' else 'turn on'} "
                    f'"{listing.title[:80]}": {exc}'
                )
            },
            store_id=listing.store_id,
        )
        return False
    finally:
        await connector.aclose()
    shadow = store.shadow_mode
    listing.schedule_applied = want
    listing.schedule_last_at = now
    listing.schedule_held_since = None
    listing.schedule_hold_override = False
    listing.schedule_hold_clear = False
    listing.schedule_note = (
        f"{local:%d/%m %H:%M}: {'would be ' + verb.lower() if shadow else verb.lower()} "
        "by the schedule."
    )
    if not shadow:
        listing.remote_state = target.value
        audit.record(
            session,
            ACTOR,
            "listing.paused" if want == "off" else "listing.resumed",
            entity_type="listing",
            entity_id=listing.id,
            store_id=listing.store_id,
            after={"state": target.value},
            reason=f"Schedule: {describe(listing.schedule_off, listing.schedule_on)}",
        )
    return True
