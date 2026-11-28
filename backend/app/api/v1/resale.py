"""Resale: the FunPay account purchases are paid from, and the purchases made."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import OwnerDep, PlatformDep, SessionDep
from app.core import audit
from app.core.crypto import CryptoError
from app.orders.models import Fulfilment, Order
from app.resale import service
from app.resale.models import FunPayAccount, PurchaseState, ResalePurchase

router = APIRouter(tags=["resale"])


class FunPayOut(BaseModel):
    connected: bool
    username: str | None = None
    balance: str | None = None
    key_hint: str | None = None
    checked_at: datetime | None = None
    last_error: str | None = None


class FunPayIn(BaseModel):
    golden_key: str = Field(..., min_length=16, max_length=200)


def _out(row: FunPayAccount | None) -> FunPayOut:
    if row is None:
        return FunPayOut(connected=False)
    return FunPayOut(
        connected=True,
        username=row.username,
        balance=f"{row.balance:.2f}" if row.balance is not None else None,
        key_hint=row.key_hint,
        checked_at=row.checked_at,
        last_error=row.last_error,
    )


@router.get("/resale/funpay", response_model=FunPayOut)
async def get_funpay(auth: OwnerDep, session: SessionDep) -> FunPayOut:
    return _out(await service.account(session))


@router.put("/resale/funpay", response_model=FunPayOut)
async def set_funpay(
    body: FunPayIn, auth: OwnerDep, platform: PlatformDep, session: SessionDep
) -> FunPayOut:
    """Connect the FunPay account (its golden_key cookie). It is checked before it is saved."""
    try:
        return _out(await service.set_key(session, platform, auth.actor, body.golden_key))
    except service.ResaleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except CryptoError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None


@router.post("/resale/funpay/refresh", response_model=FunPayOut)
async def refresh_funpay(auth: OwnerDep, platform: PlatformDep, session: SessionDep) -> FunPayOut:
    try:
        return _out(await service.refresh_account(session, platform))
    except service.ResaleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None


@router.delete("/resale/funpay", status_code=status.HTTP_204_NO_CONTENT)
async def remove_funpay(auth: OwnerDep, session: SessionDep) -> None:
    await service.remove_key(session, auth.actor)


class PurchaseOut(BaseModel):
    id: int
    order: str | None
    listing_id: int | None
    offer_id: str
    state: str
    funpay_order: str | None
    price: str | None
    error: str | None
    created_at: datetime


@router.get("/stores/{store_id}/resale/purchases", response_model=list[PurchaseOut])
async def purchases(store_id: int, auth: OwnerDep, session: SessionDep) -> list[PurchaseOut]:
    rows = await session.execute(
        select(ResalePurchase, Order.remote_id)
        .join(Fulfilment, Fulfilment.id == ResalePurchase.fulfilment_id)
        .join(Order, Order.id == Fulfilment.order_id)
        .where(ResalePurchase.store_id == store_id)
        .order_by(ResalePurchase.id.desc())
        .limit(100)
    )
    return [
        PurchaseOut(
            id=p.id,
            order=remote,
            listing_id=p.listing_id,
            offer_id=p.offer_id,
            state=p.state.value,
            funpay_order=p.funpay_order,
            price=f"{p.price:.2f}" if p.price is not None else None,
            error=p.error,
            created_at=p.created_at,
        )
        for p, remote in rows
    ]


@router.post(
    "/stores/{store_id}/resale/purchases/{purchase_id}/not-bought", response_model=PurchaseOut
)
async def mark_not_bought(
    store_id: int, purchase_id: int, auth: OwnerDep, session: SessionDep
) -> PurchaseOut:
    """After checking FunPay by hand: an unclear purchase did not go through, so retrying the
    order may buy it."""
    p = await session.get(ResalePurchase, purchase_id)
    if p is None or p.store_id != store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Purchase not found")
    if p.state not in (PurchaseState.unclear, PurchaseState.buying):
        raise HTTPException(status.HTTP_409_CONFLICT, "Only an unclear purchase can be cleared.")
    p.state, p.error = PurchaseState.failed, "Checked by hand: not bought on FunPay."
    audit.record(
        session,
        auth.actor,
        "resale.marked_not_bought",
        entity_type="resale_purchase",
        entity_id=p.id,
        store_id=store_id,
    )
    await session.commit()
    order = await session.scalar(
        select(Order.remote_id)
        .join(Fulfilment, Fulfilment.order_id == Order.id)
        .where(Fulfilment.id == p.fulfilment_id)
    )
    return PurchaseOut(
        id=p.id,
        order=order,
        listing_id=p.listing_id,
        offer_id=p.offer_id,
        state=p.state.value,
        funpay_order=p.funpay_order,
        price=None,
        error=p.error,
        created_at=p.created_at,
    )
