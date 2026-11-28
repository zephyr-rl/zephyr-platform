"""FunPay client for resale: read a lot's price, buy one unit with the account balance, read
what the seller delivered.

FunPay has no official API. This client uses the website itself, signed in with the account's
``golden_key`` cookie, the same way the browser does:

1. ``GET /en/lots/offer?id=…``: the lot page. Its order form carries ``csrf_token`` and
   ``price_guard`` (base64 of "rub:…|usd:…|eur:…", the price paying with the balance).
2. ``POST /en/orders/new`` with ``preview=1``: the confirmation page. Its payment form
   (``form.js-form-payment``) has the final fields (method, gate, offer, price_guard, amount)
   and the page says how much is charged to the balance and the price left to pay.
3. ``POST`` that payment form: the order is created and paid; FunPay answers with the order
   page ``/en/orders/<ID>/`` (redirect, or a JSON/HTML pointing to it).
4. The order page lists what was delivered under "Paid product" (``.order-secrets-list``).

Safety: nothing is paid unless the balance covers the whole price (price left to pay is 0) and
the price is at or under the caller's limit. The caller records the purchase *before* step 3 so
an unclear outcome is never bought twice.
"""

from __future__ import annotations

import asyncio
import base64
import html as htmllib
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

BASE = "https://funpay.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
# Litecoin: with enough balance FunPay charges it all to the balance (nothing left to pay) and
# the balance discount applies. Checked by hand on 2026-11-28.
BALANCE_METHOD = "30"
ORDER_URL = re.compile(r"/orders/([A-Z0-9]{6,12})/")


class FunPayError(Exception):
    """Something failed before any money moved (safe to try again)."""


class NotSignedIn(FunPayError):
    pass


class PriceAboveLimit(FunPayError):
    def __init__(self, price: Decimal, limit: Decimal) -> None:
        super().__init__(f"FunPay price {price} USD is above your limit {limit} USD.")
        self.price, self.limit = price, limit


class NotEnoughBalance(FunPayError):
    def __init__(self, balance: Decimal | None, price: Decimal) -> None:
        shown = f"{balance} USD" if balance is not None else "unknown"
        super().__init__(f"FunPay balance ({shown}) does not cover {price} USD. Top it up.")
        self.balance, self.price = balance, price


class PurchaseUnclear(Exception):
    """The payment was sent but the result is unknown: a person must check FunPay."""


@dataclass
class Lot:
    offer_id: str
    price_usd: Decimal
    form: dict[str, str]
    signed_in: bool
    title: str


@dataclass
class Purchase:
    order_id: str
    charged: Decimal
    balance_before: Decimal | None
    delivered: list[str]


def _decimal(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", ".").replace(" ", ""))
    except (InvalidOperation, AttributeError):
        return None


def parse_price_guard(value: str) -> dict[str, Decimal]:
    raw = base64.b64decode(value + "=" * (-len(value) % 4)).decode()
    out: dict[str, Decimal] = {}
    for part in raw.split("|"):
        cur, _, amount = part.partition(":")
        if (d := _decimal(amount)) is not None:
            out[cur.strip()] = d
    return out


def _forms(page: str) -> list[tuple[dict[str, str], str]]:
    """(attributes, inner html) of every <form> in the page."""
    out = []
    for m in re.finditer(r"<form\b([^>]*)>(.*?)</form>", page, re.S | re.I):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        out.append((attrs, m.group(2)))
    return out


def _inputs(inner: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for tag in re.findall(r"<input\b[^>]*>", inner, re.I):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
        if attrs.get("name"):
            fields[attrs["name"]] = htmllib.unescape(attrs.get("value", ""))
    for m in re.finditer(r'<select\b[^>]*name="([^"]+)"', inner, re.I):
        fields.setdefault(m.group(1), "")
    return fields


def parse_lot(page: str, offer_id: str) -> Lot:
    form = next(
        (
            _inputs(inner)
            for attrs, inner in _forms(page)
            if attrs.get("action", "").endswith("/orders/new")
        ),
        None,
    )
    if form is None or "price_guard" not in form:
        raise FunPayError("The FunPay lot page has no order form (lot closed or removed?).")
    prices = parse_price_guard(form["price_guard"])
    if "usd" not in prices:
        raise FunPayError("The FunPay lot page has no price in USD.")
    title = re.search(r"<title>(.*?)</title>", page, re.S)
    signed_in = bool(form.get("csrf_token")) and "/account/logout" in page
    return Lot(
        offer_id=offer_id,
        price_usd=prices["usd"],
        form=form,
        signed_in=signed_in,
        title=htmllib.unescape(title.group(1).strip()) if title else "",
    )


def _amount_after(label: str, page: str) -> Decimal | None:
    text = re.sub(r"<[^>]+>", " ", page)
    text = re.sub(r"\s+", " ", htmllib.unescape(text))
    m = re.search(re.escape(label) + r"\s*\??\s*([\d.,]+)\s*\$", text, re.I)
    return _decimal(m.group(1)) if m else None


@dataclass
class Confirmation:
    form: dict[str, str]
    charged: Decimal | None
    balance: Decimal | None
    remaining: Decimal | None


def parse_confirmation(page: str) -> Confirmation:
    form = next(
        (
            _inputs(inner)
            for attrs, inner in _forms(page)
            if "js-form-payment" in attrs.get("class", "")
        ),
        None,
    )
    if form is None:
        raise FunPayError("FunPay did not show the payment confirmation.")
    text = re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", page)))
    m = re.search(r"charged for\s*\??\s*([\d.,]+)\s*\$\s*from\s*([\d.,]+)\s*\$", text, re.I)
    return Confirmation(
        form=form,
        charged=_decimal(m.group(1)) if m else None,
        balance=_decimal(m.group(2)) if m else None,
        remaining=_amount_after("Remaining price", page),
    )


def parse_delivered(page: str) -> list[str]:
    """The lines under "Paid product" on an order page."""
    box = re.search(r'class="order-secrets-list"(.*?)</ul>', page, re.S)
    if not box:
        return []
    lines = []
    for item in re.findall(
        r'class="secret-placeholder"[^>]*>(.*?)(?:<a\b|</span>|</li>)', box.group(1), re.S
    ):
        text = htmllib.unescape(re.sub(r"<[^>]+>", "", item)).strip()
        if text:
            lines.append(text)
    return lines


@dataclass
class Account:
    login: str
    password: str


_LOGIN = re.compile(r"login\)?\s*[:=]\s*([^\s☑️✅|;,]+)", re.I)
_PASSWORD = re.compile(r"(?:password|pass)\)?\s*[:=]\s*([^\s☑️✅|;,]+)", re.I)


def parse_accounts(lines: list[str]) -> list[Account]:
    """Login and password out of what the seller delivered, e.g.
    "Twitch☑️Логин(login): abc☑️ Пароль(password): Xyz123☑️". Lines without both are skipped."""
    out = []
    for line in lines:
        login, password = _LOGIN.search(line), _PASSWORD.search(line)
        if login and password:
            out.append(Account(login.group(1).strip("☑️✅ "), password.group(1).strip("☑️✅ ")))
    return out


def parse_balance(page: str) -> Decimal | None:
    text = re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", page)))
    m = re.search(r"Balance\s*·?\s*([\d.,]+)\s*\$", text)
    return _decimal(m.group(1)) if m else None


def parse_username(page: str) -> str | None:
    m = re.search(r'class="user-link-name"[^>]*>([^<]+)<', page)
    return htmllib.unescape(m.group(1)).strip() if m else None


def order_id_from(response: httpx.Response) -> str | None:
    for candidate in (str(response.url), response.headers.get("location", "")):
        if m := ORDER_URL.search(candidate):
            return m.group(1)
    body = response.text
    try:
        data: Any = json.loads(body)
        if isinstance(data, dict):
            for key in ("url", "redirect", "location"):
                if isinstance(data.get(key), str) and (m := ORDER_URL.search(data[key])):
                    return m.group(1)
    except ValueError:
        pass
    if m := ORDER_URL.search(body):
        return m.group(1)
    return None


class FunPayClient:
    def __init__(
        self,
        golden_key: str,
        *,
        user_agent: str = USER_AGENT,
        transport: httpx.AsyncBaseTransport | None = None,
        delivery_wait: float = 3.0,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=BASE,
            cookies={"golden_key": golden_key, "cookie_prefs": "1"},
            headers={"User-Agent": user_agent, "Accept-Language": "en"},
            follow_redirects=True,
            timeout=httpx.Timeout(30.0),
            transport=transport,
        )
        self._delivery_wait = delivery_wait

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> FunPayClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def _get(self, path: str, **params: str) -> str:
        try:
            r = await self._http.get(path, params=params or None)
        except httpx.HTTPError as exc:
            raise FunPayError(f"FunPay did not answer: {type(exc).__name__}") from None
        if r.status_code != 200:
            raise FunPayError(f"FunPay GET {path}: HTTP {r.status_code}")
        return r.text

    async def account(self) -> tuple[str | None, Decimal | None]:
        """(username, balance in USD). Raises NotSignedIn if the key does not sign in."""
        page = await self._get("/en/account/balance")
        if "/account/logout" not in page:
            raise NotSignedIn("The FunPay key does not sign in (expired or wrong golden_key).")
        return parse_username(page), parse_balance(page)

    async def lot(self, offer_id: str) -> Lot:
        return parse_lot(await self._get("/en/lots/offer", id=offer_id), offer_id)

    async def buy(self, offer_id: str, *, limit: Decimal, before_pay: Any = None) -> Purchase:
        """Buy one unit paid with the balance. ``before_pay`` (async, no arguments) runs right
        before the payment is sent: the caller records the attempt there."""
        lot = await self.lot(offer_id)
        if not lot.signed_in:
            raise NotSignedIn("The FunPay key does not sign in (expired or wrong golden_key).")
        if lot.price_usd > limit:
            raise PriceAboveLimit(lot.price_usd, limit)
        preview = {
            **{k: v for k, v in lot.form.items() if k != "method"},
            "method": BALANCE_METHOD,
            "amount": "1",
            "preview": "1",
            "username": "",
            "sum": "",
        }
        try:
            r = await self._http.post("/en/orders/new", data=preview)
        except httpx.HTTPError as exc:
            raise FunPayError(f"FunPay did not answer: {type(exc).__name__}") from None
        if r.status_code != 200:
            raise FunPayError(f"FunPay confirmation page: HTTP {r.status_code}")
        conf = parse_confirmation(r.text)
        if conf.remaining is None or conf.remaining != 0:
            raise NotEnoughBalance(conf.balance, conf.charged or lot.price_usd)
        if conf.charged is None or conf.charged > limit:
            raise PriceAboveLimit(conf.charged or lot.price_usd, limit)
        if before_pay is not None:
            await before_pay()
        # From here on money may move: any failure is "unclear", never retried by itself.
        try:
            paid = await self._http.post("/en/orders/new", data=conf.form)
        except httpx.HTTPError as exc:
            raise PurchaseUnclear(
                f"No answer from FunPay after paying: {type(exc).__name__}"
            ) from None
        order_id = order_id_from(paid)
        if order_id is None:
            raise PurchaseUnclear(
                f"FunPay answered HTTP {paid.status_code} to the payment without an order number."
            )
        delivered: list[str] = []
        for attempt in range(5):
            page = (
                paid.text
                if attempt == 0 and ORDER_URL.search(str(paid.url))
                else await self._get(f"/en/orders/{order_id}/")
            )
            delivered = parse_delivered(page)
            if delivered:
                break
            await asyncio.sleep(self._delivery_wait)
        return Purchase(
            order_id=order_id,
            charged=conf.charged,
            balance_before=conf.balance,
            delivered=delivered,
        )
