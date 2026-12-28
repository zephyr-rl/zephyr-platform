"""Offer schedule: paused at one time every day, turned back on at another."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import OfferState
from app.connectors.fake import FakeConnector, FakeMarketplace
from app.core.platform import Platform
from app.listings import schedule
from app.listings.models import Listing
from app.stores.models import Store
from tests.test_restock import ACTOR, OFFER, Vault


@pytest.fixture
def vault(platform: Platform) -> Vault:
    m = FakeMarketplace()
    platform.connectors.override("fake", lambda creds: FakeConnector(creds, m))
    return Vault(platform, m)


def test_wanted_window_inside_a_day_and_across_midnight() -> None:
    w = schedule.wanted
    assert w(time(1), time(9), time(0, 59)) == "on"
    assert w(time(1), time(9), time(1)) == "off"
    assert w(time(1), time(9), time(8, 59)) == "off"
    assert w(time(1), time(9), time(9)) == "on"
    assert w(time(23, 30), time(8), time(23, 30)) == "off"
    assert w(time(23, 30), time(8), time(3)) == "off"
    assert w(time(23, 30), time(8), time(8)) == "on"
    assert w(time(23, 30), time(8), time(12)) == "on"
    with pytest.raises(schedule.ScheduleError):
        w(time(1), time(1), time(1))


def at(hhmm: str) -> datetime:
    """A UTC instant whose Buenos Aires (UTC-3) time is hhmm on 2026-11-27."""
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 11, 27, (h + 3) % 24, m, tzinfo=UTC)


async def _setup(session: AsyncSession, vault: Vault, *, shadow: bool = False) -> Listing:
    await vault.setup(session, shadow=shadow)
    store = await session.get(Store, vault.store_id)
    assert store is not None
    store.timezone = "America/Argentina/Buenos_Aires"
    listing = await session.get(Listing, vault.listing_id)
    assert listing is not None
    await session.commit()
    return listing


async def _state(session: AsyncSession, vault: Vault) -> str:
    session.expire_all()
    listing = await session.get(Listing, vault.listing_id)
    assert listing is not None
    return listing.remote_state


async def test_pauses_and_turns_on_at_the_set_times(
    session: AsyncSession, platform: Platform, vault: Vault
) -> None:
    listing = await _setup(session, vault)
    schedule.set_schedule(session, ACTOR, listing, time(1), time(9))
    await session.commit()
    assert await schedule.run_store(platform, vault.store_id, at("23:00")) == 0  # on: nothing
    assert vault.market.offers[OFFER].state is OfferState.active
    assert await schedule.run_store(platform, vault.store_id, at("01:00")) == 1
    assert vault.market.offers[OFFER].state is OfferState.paused
    assert await _state(session, vault) == "paused"
    assert await schedule.run_store(platform, vault.store_id, at("05:00")) == 0  # once only
    assert await schedule.run_store(platform, vault.store_id, at("09:00")) == 1
    assert vault.market.offers[OFFER].state is OfferState.active


async def test_saved_inside_the_off_window_pauses_at_once(
    session: AsyncSession, platform: Platform, vault: Vault
) -> None:
    listing = await _setup(session, vault)
    schedule.set_schedule(session, ACTOR, listing, time(23, 30), time(8))
    await session.commit()
    assert await schedule.run_store(platform, vault.store_id, at("02:00")) == 1
    assert vault.market.offers[OFFER].state is OfferState.paused


async def test_a_change_by_hand_is_kept_until_the_next_time(
    session: AsyncSession, platform: Platform, vault: Vault
) -> None:
    listing = await _setup(session, vault)
    schedule.set_schedule(session, ACTOR, listing, time(1), time(9))
    await session.commit()
    await schedule.run_store(platform, vault.store_id, at("01:00"))
    # The owner turns it on at 03:00 by hand; the schedule does not pause it again.
    o = vault.market.offers[OFFER]
    vault.market.offers[OFFER] = o.model_copy(update={"state": OfferState.active})
    listing = await session.get(Listing, vault.listing_id)
    assert listing is not None
    listing.remote_state = "active"
    await session.commit()
    assert await schedule.run_store(platform, vault.store_id, at("04:00")) == 0
    assert vault.market.offers[OFFER].state is OfferState.active


async def test_shadow_mode_changes_nothing(
    session: AsyncSession, platform: Platform, vault: Vault
) -> None:
    listing = await _setup(session, vault, shadow=True)
    schedule.set_schedule(session, ACTOR, listing, time(1), time(9))
    await session.commit()
    assert await schedule.run_store(platform, vault.store_id, at("01:00")) == 1
    assert vault.market.offers[OFFER].state is OfferState.active
    assert await _state(session, vault) == "active"


async def test_api_set_and_remove(auth_client, session: AsyncSession, vault: Vault) -> None:  # type: ignore[no-untyped-def]
    await _setup(session, vault)
    url = f"/api/v1/stores/{vault.store_id}/listings/{vault.listing_id}/schedule"
    r = await auth_client.put(url, json={"off": "01:00", "on": "09:30"})
    assert r.status_code == 200, r.text
    assert (r.json()["schedule_off"], r.json()["schedule_on"]) == ("01:00", "09:30")
    assert (await auth_client.put(url, json={"off": "01:00"})).status_code == 409
    assert (await auth_client.put(url, json={"off": "01:00", "on": "01:00"})).status_code == 409
    r = await auth_client.put(url, json={})
    assert r.status_code == 200 and r.json()["schedule_off"] is None


async def test_reads_the_live_state_before_acting(
    session: AsyncSession, platform: Platform, vault: Vault
) -> None:
    """The saved state was old ("active") while the offer was paused on the marketplace:
    at the turn-on time it is turned on."""
    listing = await _setup(session, vault)
    schedule.set_schedule(session, ACTOR, listing, time(1), time(10))
    await session.commit()
    await schedule.run_store(platform, vault.store_id, at("23:00"))  # first run: "on" noted
    await schedule.run_store(platform, vault.store_id, at("01:00"))  # paused
    o = vault.market.offers[OFFER]
    listing = await session.get(Listing, vault.listing_id)
    assert listing is not None
    listing.remote_state = "active"  # stale
    await session.commit()
    vault.market.offers[OFFER] = o.model_copy(update={"state": OfferState.paused})
    assert await schedule.run_store(platform, vault.store_id, at("10:00")) == 1
    assert vault.market.offers[OFFER].state is OfferState.active


async def test_a_failed_state_read_alerts_once_and_retries(
    session: AsyncSession, platform: Platform, vault: Vault
) -> None:
    """2026-12-01: Eldorado's offer search answered 404 and the 10:00 turn-on never happened
    without anyone knowing. Now one alert is raised and the next minute tries again."""
    from sqlalchemy import select

    from app.connectors.base import ConnectorError
    from app.core.events import OutboxEvent

    listing = await _setup(session, vault)
    schedule.set_schedule(session, ACTOR, listing, time(1), time(10))
    await session.commit()
    await schedule.run_store(platform, vault.store_id, at("23:00"))
    await schedule.run_store(platform, vault.store_id, at("01:00"))  # paused
    for _ in range(2):
        vault.market.fail_next("list_offers", ConnectorError("HTTP 404", status=404))
    assert await schedule.run_store(platform, vault.store_id, at("10:00")) == 0
    assert await schedule.run_store(platform, vault.store_id, at("10:01")) == 0
    alerts = list(
        await session.scalars(select(OutboxEvent).where(OutboxEvent.type == "system.error"))
    )
    assert len(alerts) == 1 and "could not read the offer state" in alerts[0].payload["message"]
    assert vault.market.offers[OFFER].state is OfferState.paused
    assert await schedule.run_store(platform, vault.store_id, at("10:02")) == 1  # read works again
    assert vault.market.offers[OFFER].state is OfferState.active


# ---- hold while a named seller is selling ------------------------------------------------


@pytest.fixture
def fake_market(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    """Sellers active per platform; the schedule reads this instead of Eldorado."""
    from app.connectors.eldorado import market

    sellers: dict[str, list[str]] = {"PC": [], "PlayStation": []}
    reads: list[str] = []

    async def read(where: str) -> list[market.MarketOffer]:
        reads.append(where)
        return [
            market.MarketOffer(seller=s, offer_id=f"{s}-{where}", price=None, featured=i == 0)
            for i, s in enumerate(sellers[where])
        ]

    monkeypatch.setattr(schedule, "market_reader", read)
    sellers["_reads"] = reads  # type: ignore[assignment]
    return sellers


async def _held_setup(session: AsyncSession, vault: Vault) -> Listing:
    listing = await _setup(session, vault)
    listing.kind, listing.platform = "topup", "PC"
    schedule.set_schedule(session, ACTOR, listing, time(1), time(10))
    schedule.set_hold_sellers(session, ACTOR, listing, ["ehks"])
    await session.commit()
    await schedule.run_store(vault.platform, vault.store_id, at("23:00"))
    await schedule.run_store(vault.platform, vault.store_id, at("01:00"))  # paused
    return listing


async def _alerts(session: AsyncSession) -> list[str]:
    from sqlalchemy import select

    from app.core.events import OutboxEvent

    rows = await session.scalars(
        select(OutboxEvent)
        .where(OutboxEvent.type == "offer.schedule_held")
        .order_by(OutboxEvent.id)
    )
    return [r.payload["message"] for r in rows]


async def test_not_turned_on_while_the_named_seller_sells_on_that_platform(
    session: AsyncSession, platform: Platform, vault: Vault, fake_market: dict[str, list[str]]
) -> None:
    await _held_setup(session, vault)
    fake_market["PC"] = ["Wlanthy", "EHKS"]  # names compared without case
    assert await schedule.run_store(platform, vault.store_id, at("10:00")) == 0
    assert vault.market.offers[OFFER].state is OfferState.paused
    alerts = await _alerts(session)
    assert len(alerts) == 1 and "EHKS is selling on PC" in alerts[0]
    # Checked again only every 5 minutes, and no second alert.
    assert await schedule.run_store(platform, vault.store_id, at("10:03")) == 0
    assert fake_market["_reads"].count("PC") == 1  # type: ignore[attr-defined]
    assert await schedule.run_store(platform, vault.store_id, at("10:05")) == 0
    assert len(await _alerts(session)) == 1
    # ehks stops selling: still paused, one message asking for confirmation.
    fake_market["PC"] = ["Wlanthy"]
    assert await schedule.run_store(platform, vault.store_id, at("10:10")) == 0
    assert vault.market.offers[OFFER].state is OfferState.paused
    alerts = await _alerts(session)
    assert len(alerts) == 2 and "stopped selling" in alerts[-1] and "Turn on anyway" in alerts[-1]
    assert await schedule.run_store(platform, vault.store_id, at("10:15")) == 0
    assert len(await _alerts(session)) == 2  # asked once
    # Back for a while and gone again: asked again.
    fake_market["PC"] = ["ehks"]
    await schedule.run_store(platform, vault.store_id, at("10:20"))
    fake_market["PC"] = []
    await schedule.run_store(platform, vault.store_id, at("10:25"))
    assert len(await _alerts(session)) == 3
    assert vault.market.offers[OFFER].state is OfferState.paused
    # The owner confirms: turned on, hold state cleared.
    session.expire_all()
    listing = await session.get(Listing, vault.listing_id)
    assert listing is not None
    schedule.turn_on_anyway(session, ACTOR, listing)
    await session.commit()
    assert await schedule.run_store(platform, vault.store_id, at("10:26")) == 1
    assert vault.market.offers[OFFER].state is OfferState.active
    session.expire_all()
    listing = await session.get(Listing, vault.listing_id)
    assert listing is not None and listing.schedule_held_since is None
    assert not listing.schedule_hold_clear


async def test_not_selling_at_turn_on_time_turns_on_as_usual(
    session: AsyncSession, platform: Platform, vault: Vault, fake_market: dict[str, list[str]]
) -> None:
    await _held_setup(session, vault)
    fake_market["PC"] = ["Wlanthy"]
    assert await schedule.run_store(platform, vault.store_id, at("10:00")) == 1
    assert vault.market.offers[OFFER].state is OfferState.active
    assert await _alerts(session) == []


async def test_selling_on_another_platform_does_not_hold(
    session: AsyncSession, platform: Platform, vault: Vault, fake_market: dict[str, list[str]]
) -> None:
    await _held_setup(session, vault)
    fake_market["PlayStation"] = ["ehks"]
    assert await schedule.run_store(platform, vault.store_id, at("10:00")) == 1
    assert vault.market.offers[OFFER].state is OfferState.active
    assert await _alerts(session) == []


async def test_turn_on_anyway(
    session: AsyncSession, platform: Platform, vault: Vault, fake_market: dict[str, list[str]]
) -> None:
    await _held_setup(session, vault)
    fake_market["PC"] = ["ehks"]
    await schedule.run_store(platform, vault.store_id, at("10:00"))
    session.expire_all()
    listing = await session.get(Listing, vault.listing_id)
    assert listing is not None and listing.schedule_held_since is not None
    schedule.turn_on_anyway(session, ACTOR, listing)
    await session.commit()
    assert await schedule.run_store(platform, vault.store_id, at("10:01")) == 1
    assert vault.market.offers[OFFER].state is OfferState.active
    # Next day: held again (the confirmation is for that one time only).
    await schedule.run_store(platform, vault.store_id, at("01:00"))
    vault.market.offers[OFFER] = vault.market.offers[OFFER].model_copy(
        update={"state": OfferState.paused}
    )
    assert await schedule.run_store(platform, vault.store_id, at("10:00")) == 0
    assert vault.market.offers[OFFER].state is OfferState.paused


async def test_market_unreadable_holds_and_asks(
    session: AsyncSession, platform: Platform, vault: Vault, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.connectors.eldorado import market

    async def broken(where: str) -> list[market.MarketOffer]:
        raise market.MarketError("HTTP 503")

    monkeypatch.setattr(schedule, "market_reader", broken)
    await _held_setup(session, vault)
    assert await schedule.run_store(platform, vault.store_id, at("10:00")) == 0
    alerts = await _alerts(session)
    assert len(alerts) == 1 and "could not be read" in alerts[0]


async def test_already_on_by_hand_is_not_held(
    session: AsyncSession, platform: Platform, vault: Vault, fake_market: dict[str, list[str]]
) -> None:
    await _held_setup(session, vault)
    fake_market["PC"] = ["ehks"]
    vault.market.offers[OFFER] = vault.market.offers[OFFER].model_copy(
        update={"state": OfferState.active}
    )
    assert await schedule.run_store(platform, vault.store_id, at("10:00")) == 0
    assert await _alerts(session) == []


async def test_hold_only_for_one_platform_top_ups(session: AsyncSession, vault: Vault) -> None:
    listing = await _setup(session, vault)
    listing.kind, listing.platform = "topup", "PC, PlayStation"
    with pytest.raises(schedule.ScheduleError):
        schedule.set_hold_sellers(session, ACTOR, listing, ["ehks"])
    schedule.set_hold_sellers(session, ACTOR, listing, [])  # clearing is always allowed


async def test_api_hold_sellers_and_confirm(
    auth_client, session: AsyncSession, vault: Vault
) -> None:  # type: ignore[no-untyped-def]
    listing = await _setup(session, vault)
    listing.kind, listing.platform = "topup", "PlayStation"
    await session.commit()
    url = f"/api/v1/stores/{vault.store_id}/listings/{vault.listing_id}/schedule"
    r = await auth_client.put(
        url, json={"off": "01:00", "on": "10:00", "hold_sellers": ["ehks", " "]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["schedule_hold_sellers"] == ["ehks"] and r.json()["schedule_held"] is False
    r = await auth_client.post(f"{url}/turn-on-anyway")
    assert r.status_code == 409  # nothing is waiting


async def test_an_unconfirmed_hold_ends_with_the_day(
    session: AsyncSession, platform: Platform, vault: Vault, fake_market: dict[str, list[str]]
) -> None:
    """2026-12-28: held on the 27th, nobody confirmed, and the next day's turn-on never came."""
    await _held_setup(session, vault)
    day = timedelta(days=1)
    fake_market["PC"] = ["ehks"]
    assert await schedule.run_store(platform, vault.store_id, at("10:00")) == 0
    fake_market["PC"] = []
    assert await schedule.run_store(platform, vault.store_id, at("15:00")) == 0  # asks, waits
    assert len(await _alerts(session)) == 2
    # Next day, ehks not selling at the turn-on time: turned on, no question.
    assert await schedule.run_store(platform, vault.store_id, at("01:00") + day) == 0
    session.expire_all()
    listing = await session.get(Listing, vault.listing_id)
    assert listing is not None and listing.schedule_held_since is None
    assert await schedule.run_store(platform, vault.store_id, at("10:00") + day) == 1
    assert vault.market.offers[OFFER].state is OfferState.active
    assert len(await _alerts(session)) == 2


async def test_next_day_with_the_seller_there_asks_again(
    session: AsyncSession, platform: Platform, vault: Vault, fake_market: dict[str, list[str]]
) -> None:
    """Also when no run happened during the night (server off)."""
    await _held_setup(session, vault)
    day = timedelta(days=1)
    fake_market["PC"] = ["ehks"]
    await schedule.run_store(platform, vault.store_id, at("10:00"))
    assert await schedule.run_store(platform, vault.store_id, at("10:00") + day) == 0
    assert vault.market.offers[OFFER].state is OfferState.paused
    alerts = await _alerts(session)
    assert len(alerts) == 2 and "was not turned on" in alerts[1]
    # Same day: still held, not asked again.
    await schedule.run_store(platform, vault.store_id, at("10:06") + day)
    assert len(await _alerts(session)) == 2
