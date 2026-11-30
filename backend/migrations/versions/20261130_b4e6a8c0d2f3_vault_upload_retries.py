"""vault_uploads: failed attempts do not block a later upload of the same account

Found in production: an account whose upload failed went back to the pool and every later
attempt crashed on the one-row-per-account rule, stopping restock for the whole pool. I1 still
holds: one row per account that is not "failed".

Revision ID: b4e6a8c0d2f3
Revises: a3d5f7b9c2e1
Create Date: 2026-11-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b4e6a8c0d2f3"
down_revision = "a3d5f7b9c2e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_vault_uploads_item_id", "vault_uploads", type_="unique")
    op.create_index("ix_vault_uploads_item_id", "vault_uploads", ["item_id"])
    op.create_index(
        "uq_vault_uploads_item_live",
        "vault_uploads",
        ["item_id"],
        unique=True,
        postgresql_where=sa.text("state <> 'failed'"),
    )


def downgrade() -> None:
    op.drop_index("uq_vault_uploads_item_live", table_name="vault_uploads")
    op.drop_index("ix_vault_uploads_item_id", table_name="vault_uploads")
    op.create_unique_constraint("uq_vault_uploads_item_id", "vault_uploads", ["item_id"])
