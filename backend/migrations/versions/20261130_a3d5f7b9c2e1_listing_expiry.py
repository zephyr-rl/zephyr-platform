"""listings: when the marketplace offer expires

Revision ID: a3d5f7b9c2e1
Revises: f2c7d9a1b3e6
Create Date: 2026-11-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a3d5f7b9c2e1"
down_revision = "f2c7d9a1b3e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("listings", sa.Column("remote_expires_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("listings", "remote_expires_at")
