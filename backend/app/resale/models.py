"""Resale: the FunPay account used to buy, and one purchase per order."""

from __future__ import annotations

import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin


class FunPayAccount(TimestampMixin, Base):
    """The FunPay account purchases are paid from (one for the whole platform)."""

    __tablename__ = "funpay_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    golden_key_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(20), nullable=False)
    username: Mapped[str | None] = mapped_column(String(80))
    balance: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class PurchaseState(enum.StrEnum):
    buying = "buying"  # payment about to be sent / sent: the outcome may be unknown
    bought = "bought"  # paid; delivered text stored
    failed = "failed"  # nothing was paid (price, balance, sign-in): may be tried again
    unclear = "unclear"  # payment sent, result unknown: a person checks FunPay


class ResalePurchase(TimestampMixin, Base):
    __tablename__ = "resale_purchases"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    fulfilment_id: Mapped[int] = mapped_column(
        ForeignKey("fulfilments.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id", ondelete="SET NULL"))
    offer_id: Mapped[str] = mapped_column(String(40), nullable=False)
    state: Mapped[PurchaseState] = mapped_column(
        Enum(
            PurchaseState,
            name="resale_purchase_state",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    funpay_order: Mapped[str | None] = mapped_column(String(20))
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    delivered_encrypted: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
