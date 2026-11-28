"""resale: buy each sale on FunPay and send on what it delivers

Revision ID: f2c7d9a1b3e6
Revises: e8b3c1f6a2d4
Create Date: 2026-11-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f2c7d9a1b3e6"
down_revision = "e8b3c1f6a2d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE delivery_mode ADD VALUE IF NOT EXISTS 'resale'")
    op.add_column("listings", sa.Column("resale_offer_id", sa.String(40)))
    op.add_column("listings", sa.Column("resale_max_price", sa.Numeric(10, 2)))
    op.add_column("listings", sa.Column("resale_price", sa.Numeric(12, 4)))
    op.add_column("listings", sa.Column("resale_price_at", sa.DateTime(timezone=True)))
    op.add_column(
        "listings",
        sa.Column("resale_price_alerted", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_table(
        "funpay_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("golden_key_encrypted", sa.Text(), nullable=False),
        sa.Column("key_hint", sa.String(20), nullable=False),
        sa.Column("username", sa.String(80)),
        sa.Column("balance", sa.Numeric(12, 2)),
        sa.Column("checked_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    state = sa.Enum("buying", "bought", "failed", "unclear", name="resale_purchase_state")
    op.create_table(
        "resale_purchases",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "store_id",
            sa.Integer(),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "fulfilment_id",
            sa.BigInteger(),
            sa.ForeignKey("fulfilments.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column("listing_id", sa.Integer(), sa.ForeignKey("listings.id", ondelete="SET NULL")),
        sa.Column("offer_id", sa.String(40), nullable=False),
        sa.Column("state", state, nullable=False),
        sa.Column("funpay_order", sa.String(20)),
        sa.Column("price", sa.Numeric(12, 2)),
        sa.Column("delivered_encrypted", sa.Text()),
        sa.Column("error", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_resale_purchases_store_id", "resale_purchases", ["store_id"])


def downgrade() -> None:
    op.drop_table("resale_purchases")
    op.drop_table("funpay_accounts")
    sa.Enum(name="resale_purchase_state").drop(op.get_bind(), checkfirst=True)
    for name in (
        "resale_price_alerted",
        "resale_price_at",
        "resale_price",
        "resale_max_price",
        "resale_offer_id",
    ):
        op.drop_column("listings", name)
