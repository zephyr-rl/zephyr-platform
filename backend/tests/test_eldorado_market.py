"""Eldorado's public Rocket Pass market (topOffer + remainingOffers), as the site answers."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest

from app.connectors.eldorado import market


def _item(name: str, offer_id: str, price: float) -> dict[str, object]:
    return {
        "offer": {"id": offer_id, "pricePerUnitInUSD": {"amount": price, "currency": "USD"}},
        "user": {"id": f"u-{name}", "username": name},
        "userOrderInfo": {"ratingCount": 10},
        "deliveryTime": {"expectedTime": "00:20:00"},
    }


async def test_reads_featured_and_the_rest() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/topOffer"):
            return httpx.Response(200, json=_item("ZephyrSTR", "b845", 4.91))
        return httpx.Response(
            200, json={"results": [_item("Wlanthy", "0e6c", 5.33), _item("ehks", "x1", 5.2)]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        offers = await market.read(http, "PC")
    assert [(o.seller, o.featured, o.price) for o in offers] == [
        ("ZephyrSTR", True, Decimal("4.91")),
        ("Wlanthy", False, Decimal("5.33")),
        ("ehks", False, Decimal("5.2")),
    ]
    assert seen[0].url.params["tradeEnvironmentValue0"] == "PC"
    assert seen[0].url.params["rocket-league-credits"] == "rocket-pass-premium"
    assert [o.seller for o in market.selling(offers, ["EHKS"])] == ["ehks"]


async def test_empty_market_and_errors() -> None:
    def empty(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/topOffer"):
            return httpx.Response(204)
        return httpx.Response(200, json={"results": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(empty)) as http:
        assert await market.read(http, "PlayStation") == []

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(503))
    ) as http:
        with pytest.raises(market.MarketError):
            await market.read(http, "PC")


def test_platform_for() -> None:
    assert market.platform_for("PC") == "PC"
    assert market.platform_for("playstation") == "PlayStation"
    assert market.platform_for("PC, PlayStation") is None
    assert market.platform_for(None) is None
