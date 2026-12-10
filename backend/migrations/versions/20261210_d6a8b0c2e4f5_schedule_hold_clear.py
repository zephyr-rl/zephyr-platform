"""listings: remember that the held sellers stopped selling (ask once)

Revision ID: d6a8b0c2e4f5
Revises: c5f7a9b1d3e4
Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d6a8b0c2e4f5"
down_revision = "c5f7a9b1d3e4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "listings",
        sa.Column("schedule_hold_clear", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("listings", "schedule_hold_clear")
