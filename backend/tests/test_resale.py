"""Resale: an Eldorado sale buys one unit on FunPay (fake site below) and sends on what it gives."""

from __future__ import annotations

import base64
from decimal import Decimal
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import OutboxEvent
from app.core.platform import Platform
from app.listings.models import DeliveryMode, Listing
from app.modules.deliveries import service as deliveries
from app.orders.models import FulfilmentState
from app.resale import funpay
from app.resale import service as resale
from app.resale.models import PurchaseState, ResalePurchase
from tests.test_deliveries import ACTOR, Shop, market  # noqa: F401 (fixture)

KEY = "0123456789abcdef0123456789abcdef"
OFFER = "79230403"
LOGOUT = '<a href="https://funpay.com/en/account/logout?token=x">Log out</a>'


class FakeFunPay:
    """The pages FunPay serves, cut down to what the client reads (same markup as the site)."""

    def __init__(self) -> None:
        self.price = Decimal("2.915")
        self.balance = Decimal("4.95")
        self.paid: list[dict[str, list[str]]] = []
        self.signed_in = True
        self.pay_answer: str = "redirect"  # redirect | nothing | error
        self.delivered = "Twitch☑️Логин(login): mrlogin☑️ Пароль(password): Secr3t☑️"

    def guard(self) -> str:
        raw = f"rub:248.771|usd:{self.price}|eur:2.663"
        return base64.b64encode(raw.encode()).decode()

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        logout = LOGOUT if self.signed_in else ""
        if path == "/en/account/balance":
            return httpx.Response(
                200,
                text=f'{logout}<div class="user-link-name">ZephyrSTR</div>'
                f"<span>Balance</span>·<span>{self.balance} $</span>",
            )
        if path == "/en/lots/offer":
            return httpx.Response(
                200,
                text=f"<title>Ordering / FunPay</title>{logout}"
                '<form action="https://funpay.com/en/orders/new" method="post">'
                f'<input type="hidden" name="csrf_token" value="{"tok" if self.signed_in else ""}">'
                '<input type="hidden" name="type" value="lot">'
                '<input type="hidden" name="preview" value="1">'
                f'<input type="hidden" name="offer_id" value="{OFFER}">'
                f'<input type="hidden" name="price_guard" value="{self.guard()}">'
                '<input type="text" name="username" value="">'
                '<select name="method"><option value="0"></option>'
                '<option value="30">Litecoin</option></select>'
                '<input type="text" name="amount" value="1"></form>',
            )
        if path == "/en/orders/new" and request.method == "POST":
            form = parse_qs(request.content.decode())
            if form.get("preview") == ["1"]:
                charged = (self.price - Decimal("0.1")).quantize(Decimal("0.01"))
                remaining = max(Decimal("0"), charged - self.balance)
                return httpx.Response(
                    200,
                    text='<form action="" method="post" class="margin-top js-form-payment">'
                    '<input type="hidden" name="csrf_token" value="tok">'
                    '<input type="hidden" name="type" value="lot">'
                    '<input type="hidden" name="method" value="30">'
                    '<input type="hidden" name="gate" value="45">'
                    f'<input type="hidden" name="offer_id" value="{OFFER}">'
                    '<input type="hidden" name="amount" value="1">'
                    '<button type="submit">Pay</button></form>'
                    "<h5>Your account will be charged for <i></i></h5>"
                    f"<span>{charged}</span> $ from {self.balance} $"
                    f"<h5>Remaining price</h5><span>{remaining}</span> $",
                )
            self.paid.append(form)
            if self.pay_answer == "error":
                raise httpx.ReadTimeout("timeout")
            if self.pay_answer == "nothing":
                return httpx.Response(200, text="<p>Something</p>")
            self.balance -= self.price - Decimal("0.1")
            return httpx.Response(302, headers={"location": "/en/orders/C327HLUN/"})
        if path == "/en/orders/C327HLUN/":
            return httpx.Response(
                200,
                text='<ul class="order-secrets-list"><li><span class="secret-placeholder">'
                f'{self.delivered} <a class="btn-copy" data-copy="x"></a></span></li></ul>',
            )
        return httpx.Response(404)


@pytest.fixture
def fp(monkeypatch: pytest.MonkeyPatch) -> FakeFunPay:
    site = FakeFunPay()
    monkeypatch.setattr(
        resale,
        "client_factory",
        lambda key: funpay.FunPayClient(
            key, transport=httpx.MockTransport(site.handler), delivery_wait=0
        ),
    )
    return site


@pytest.fixture
def shop(platform: Platform, market) -> Shop:  # type: ignore[no-untyped-def]  # noqa: F811
    return Shop(platform, market)


async def _resale_shop(
    session: AsyncSession, shop: Shop, platform: Platform, *, limit: str = "3.50"
) -> Listing:
    await shop.setup(session, mode=DeliveryMode.text, confirmation=True, template=None)
    listing = await session.get(Listing, shop.listing_id)
    assert listing is not None
    listing.delivery_mode = DeliveryMode.resale
    listing.resale_offer_id = OFFER
    listing.resale_max_price = Decimal(limit)
    await session.commit()
    await resale.set_key(session, platform, ACTOR, KEY)
    return listing


async def _confirmed_sale(shop: Shop, platform: Platform) -> None:
    shop.sell("A1")
    await shop.poll()
    await shop.run_jobs()
    shop.buyer_says("CONFIRM")
    await deliveries.check_replies(platform, shop.store_id)
    await shop.run_jobs()


async def _alerts(session: AsyncSession) -> list[str]:
    rows = await session.scalars(select(OutboxEvent).where(OutboxEvent.type == "resale.alert"))
    return [r.payload["message"] for r in rows]


def test_parsers_read_the_real_markup() -> None:
    site = FakeFunPay()
    lot = funpay.parse_lot(
        site.handler(httpx.Request("GET", "https://x/en/lots/offer")).text, OFFER
    )
    assert lot.price_usd == Decimal("2.915") and lot.signed_in
    assert funpay.parse_price_guard(site.guard())["usd"] == Decimal("2.915")
    page = site.handler(httpx.Request("GET", "https://x/en/orders/C327HLUN/")).text
    assert funpay.parse_delivered(page) == [site.delivered]
    assert resale.offer_id_from("https://funpay.com/en/lots/offer?id=79230403") == OFFER
    assert resale.offer_id_from("79230403") == OFFER
    with pytest.raises(resale.ResaleError):
        resale.offer_id_from("https://funpay.com/en/")


async def test_confirmed_sale_is_bought_once_and_sent(
    session: AsyncSession, shop: Shop, platform: Platform, fp: FakeFunPay
) -> None:
    await _resale_shop(session, shop, platform)
    shop.sell("A1")
    await shop.poll()
    await shop.run_jobs()
    assert fp.paid == []  # nothing bought before the buyer confirms
    shop.buyer_says("CONFIRM")
    await deliveries.check_replies(platform, shop.store_id)
    await shop.run_jobs()

    f = await shop.fulfilment(session)
    assert f.state is FulfilmentState.done
    assert len(fp.paid) == 1 and fp.paid[0]["gate"] == ["45"]
    sent = shop.seller_messages()[-1]
    # The store's default message, with the seller's login and password in the account block.
    assert "- User: mrlogin\n- Password: Secr3t" in sent
    assert "Логин" not in sent
    p = await session.scalar(select(ResalePurchase))
    assert p is not None and p.state is PurchaseState.bought and p.funpay_order == "C327HLUN"
    assert p.price == Decimal("2.82")
    assert "Secr3t" not in (p.delivered_encrypted or "")  # stored encrypted

    # Asking again (a crash after buying, a retry) returns the same purchase: nothing paid.
    listing = await session.get(Listing, shop.listing_id)
    assert listing is not None
    again, lines = await resale.purchase_for(session, platform, f, listing)
    assert again.id == p.id and lines == [fp.delivered]
    assert len(fp.paid) == 1


async def test_cancel_buys_nothing(
    session: AsyncSession, shop: Shop, platform: Platform, fp: FakeFunPay
) -> None:
    await _resale_shop(session, shop, platform)
    shop.sell("A1")
    await shop.poll()
    await shop.run_jobs()
    shop.buyer_says("CANCEL")
    await deliveries.check_replies(platform, shop.store_id)
    await shop.run_jobs()
    assert fp.paid == []


async def test_price_above_the_limit_is_not_bought(
    session: AsyncSession, shop: Shop, platform: Platform, fp: FakeFunPay
) -> None:
    await _resale_shop(session, shop, platform)
    fp.price = Decimal("3.80")
    await _confirmed_sale(shop, platform)
    f = await shop.fulfilment(session)
    assert f.state is FulfilmentState.needs_attention and "above your limit" in (f.last_error or "")
    assert fp.paid == []
    assert any("above your limit" in a for a in await _alerts(session))


async def test_balance_too_low_pays_nothing(
    session: AsyncSession, shop: Shop, platform: Platform, fp: FakeFunPay
) -> None:
    await _resale_shop(session, shop, platform)
    fp.balance = Decimal("1.00")
    await _confirmed_sale(shop, platform)
    f = await shop.fulfilment(session)
    assert f.state is FulfilmentState.needs_attention and "Top it up" in (f.last_error or "")
    assert fp.paid == []
    # After topping up, retrying buys it.
    fp.balance = Decimal("10")
    await deliveries.retry(session, ACTOR, f)
    await session.commit()
    await shop.run_jobs()
    assert (await shop.fulfilment(session)).state is FulfilmentState.done
    assert len(fp.paid) == 1


async def test_unclear_payment_is_never_bought_again(
    session: AsyncSession, shop: Shop, platform: Platform, fp: FakeFunPay
) -> None:
    await _resale_shop(session, shop, platform)
    fp.pay_answer = "error"
    await _confirmed_sale(shop, platform)
    f = await shop.fulfilment(session)
    assert f.state is FulfilmentState.needs_attention
    p = await session.scalar(select(ResalePurchase))
    assert p is not None and p.state is PurchaseState.unclear
    assert any("Check your FunPay purchases" in a for a in await _alerts(session))
    fp.pay_answer = "redirect"
    await deliveries.retry(session, ACTOR, f)
    await session.commit()
    await shop.run_jobs()
    assert len(fp.paid) == 1  # the unclear one only
    assert (await shop.fulfilment(session)).state is FulfilmentState.needs_attention


async def test_price_watch_alerts_once_and_when_back(
    session: AsyncSession, shop: Shop, platform: Platform, fp: FakeFunPay
) -> None:
    await _resale_shop(session, shop, platform)
    assert await resale.watch_prices(platform, shop.store_id) == 1
    assert await _alerts(session) == []
    fp.price = Decimal("3.80")
    await resale.watch_prices(platform, shop.store_id)
    await resale.watch_prices(platform, shop.store_id)
    alerts = await _alerts(session)
    assert len(alerts) == 1 and "3.80 USD" in alerts[0]
    fp.price = Decimal("2.90")
    await resale.watch_prices(platform, shop.store_id)
    assert "back to 2.90" in (await _alerts(session))[-1]


async def test_wrong_key_is_not_saved(
    session: AsyncSession, platform: Platform, fp: FakeFunPay
) -> None:
    fp.signed_in = False
    with pytest.raises(resale.ResaleError):
        await resale.set_key(session, platform, ACTOR, KEY)
    assert await resale.account(session) is None


async def test_unreadable_delivery_waits_for_a_person(
    session: AsyncSession, shop: Shop, platform: Platform, fp: FakeFunPay
) -> None:
    await _resale_shop(session, shop, platform)
    fp.delivered = "Your code: ABCD-1234"
    await _confirmed_sale(shop, platform)
    f = await shop.fulfilment(session)
    assert f.state is FulfilmentState.needs_attention
    assert "not a login and password" in (f.last_error or "")
    assert len(fp.paid) == 1
    assert not any("ABCD-1234" in m for m in shop.seller_messages())
