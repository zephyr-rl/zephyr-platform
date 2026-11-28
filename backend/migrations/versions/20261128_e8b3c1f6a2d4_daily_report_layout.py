"""notification_rules: daily reports move to the new layout

Owner's request: short offer names added up across platforms, the right words per product
type, total stock only, no date/orders/accounts fields. Only rules still using a template the
platform generated are changed (their description has the old "Time zone:" line); a template
edited by hand is left as it is.

Revision ID: e8b3c1f6a2d4
Revises: d4f7a2c9e1b5
Create Date: 2026-11-28
"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

revision = "e8b3c1f6a2d4"
down_revision = "d4f7a2c9e1b5"
branch_labels = None
depends_on = None

NEW = json.loads(
    r"""{"title": "📊 Daily sales summary", "description": "Sales of **{date}** in {store}.", "color": "#F1C40F", "fields": [{"name": "💰 Revenue", "value": "**{revenue}**", "inline": true}, {"name": "⚠️ Cancelled", "value": "{cancelled}", "inline": true}, {"name": "📊 By product type", "value": "{by_type}", "inline": false}, {"name": "🏷️ By listing", "value": "{by_listing}", "inline": false}, {"name": "💾 Stock at closing", "value": "{stock_total}", "inline": true}, {"name": "⚡ Status", "value": "{status}", "inline": true}], "footer": "Zephyr Platform • Daily report"}"""
)


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "UPDATE notification_rules SET template = CAST(:t AS jsonb) "
            "WHERE event_type = 'report.daily_ready' "
            "AND template->>'footer' = 'Zephyr Platform • Daily report' "
            "AND template->>'description' LIKE '%Time zone:%'"
        ),
        {"t": json.dumps(NEW, ensure_ascii=False)},
    )


def downgrade() -> None:
    pass
