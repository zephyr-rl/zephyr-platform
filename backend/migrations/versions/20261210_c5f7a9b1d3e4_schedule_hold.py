"""listings: hold the scheduled turn-on while named sellers are selling

Revision ID: c5f7a9b1d3e4
Revises: b4e6a8c0d2f3
Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c5f7a9b1d3e4"
down_revision = "b4e6a8c0d2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("listings", sa.Column("schedule_hold_sellers", sa.Text()))
    op.add_column("listings", sa.Column("schedule_held_since", sa.DateTime(timezone=True)))
    op.add_column("listings", sa.Column("schedule_hold_checked_at", sa.DateTime(timezone=True)))
    op.add_column(
        "listings",
        sa.Column(
            "schedule_hold_override", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade() -> None:
    for name in (
        "schedule_hold_override",
        "schedule_hold_checked_at",
        "schedule_held_since",
        "schedule_hold_sellers",
    ):
        op.drop_column("listings", name)
