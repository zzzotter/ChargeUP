"""预算事件增加触发时预算快照（终审 M-01）

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-17

变更：
- budget_events.budget_amount_cents：事件触发（或重新激活）那一刻的预算金额快照。
  预算金额随后被修改时，历史事件仍按触发时预算显示占比，避免用当前预算
  重算历史事件，出现“58% 跨过 100% 告警线”这类自相矛盾的文案。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "budget_events",
        sa.Column(
            "budget_amount_cents",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("budget_events", "budget_amount_cents")
