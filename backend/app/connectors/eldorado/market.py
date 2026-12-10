"""Eldorado's public market for Rocket League top-ups (no seller credentials needed).

The same two reads the marketplace page makes: ``topOffer`` (the Featured Seller) and
``remainingOffers`` (everyone else), per platform ("PC", "PlayStation", "Xbox"). Only active
offers are listed there, so a seller who appears is selling right now.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.connectors.eldorado.http import DEFAULT_BASE_URL

# The Rocket Pass Premium top-up page (the product the Credits offers sell).
GAME_ID = "1"
CATEGORY = "TopUp"
ATTRIBUTE = {"rocket-league-credits": "rocket-pass-premium"}
PLATFORMS = ("PC", "PlayStation", "Xbox")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0 Safari/537.36",
    "Accept": "application/json",
}


class MarketError(Exception):
    pass


@dataclass(frozen=True)
class MarketOffer:
    seller: str
    offer_id: str
    price: Decimal | None
    featured: bool


def platform_for(listing_platform: str | None) -> str | None:
    """The market platform of a listing ("PC", "PlayStation", "Xbox"); None if unclear."""
    names = [p.strip().casefold() for p in (listing_platform or "").split(",") if p.strip()]
    found = [p for p in PLATFORMS if p.casefold() in names]
    return found[0] if len(found) == 1 else None


def _offer(item: Any, featured: bool) -> MarketOffer | None:
    if not isinstance(item, dict):
        return None
    user = item.get("user") or {}
    offer = item.get("offer") or {}
    name = str(user.get("username") or "").strip()
    if not name:
        return None
    price_obj = offer.get("pricePerUnitInUSD") or offer.get("pricePerUnit") or {}
    try:
        price = Decimal(str(price_obj.get("amount"))) if isinstance(price_obj, dict) else None
    except (InvalidOperation, ValueError):
        price = None
    return MarketOffer(
        seller=name, offer_id=str(offer.get("id") or ""), price=price, featured=featured
    )


async def read(http: httpx.AsyncClient, platform: str) -> list[MarketOffer]:
    """Every active Rocket Pass top-up offer on ``platform``, the Featured Seller first."""
    params = {
        "gameId": GAME_ID,
        "category": CATEGORY,
        "tradeEnvironmentValue0": platform,
        **ATTRIBUTE,
    }
    base = f"{DEFAULT_BASE_URL}/api/predefinedOffers/augmentedGame"
    try:
        top = await http.get(f"{base}/topOffer", params={**params, "pageSize": 1}, headers=HEADERS)
        rest = await http.get(
            f"{base}/remainingOffers",
            params={**params, "pageIndex": 1, "pageSize": 50},
            headers=HEADERS,
        )
    except httpx.HTTPError as exc:
        raise MarketError(f"Could not read the Eldorado market: {exc}") from exc
    offers: list[MarketOffer] = []
    if top.status_code == 200 and top.content:
        first = _offer(_json(top), featured=True)
        if first is not None:
            offers.append(first)
    elif top.status_code not in (204, 404):
        raise MarketError(f"Eldorado market answered HTTP {top.status_code}")
    if rest.status_code != 200:
        raise MarketError(f"Eldorado market answered HTTP {rest.status_code}")
    body = _json(rest)
    for item in body.get("results") or [] if isinstance(body, dict) else []:
        parsed = _offer(item, featured=False)
        if parsed is not None:
            offers.append(parsed)
    return offers


def selling(offers: list[MarketOffer], sellers: list[str]) -> list[MarketOffer]:
    """The offers of these sellers (names compared without case)."""
    wanted = {s.casefold() for s in sellers}
    return [o for o in offers if o.seller.casefold() in wanted]


def _json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return {}
