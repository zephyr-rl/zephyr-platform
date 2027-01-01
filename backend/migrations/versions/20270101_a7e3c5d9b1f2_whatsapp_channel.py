"""notification channels: WhatsApp through CallMeBot

Revision ID: a7e3c5d9b1f2
Revises: d6a8b0c2e4f5
Create Date: 2027-01-01
"""

from __future__ import annotations

from alembic import op

revision = "a7e3c5d9b1f2"
down_revision = "d6a8b0c2e4f5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE channel_kind ADD VALUE IF NOT EXISTS 'whatsapp_callmebot'")


def downgrade() -> None:
    pass  # PostgreSQL cannot drop an enum value; an unused one does no harm
