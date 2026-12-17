"""退款关联取消标记与统计复合索引（测评报告 S1/S2、O1）

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-17

变更：
- transactions.refund_link_suppressed：人工取消退款关联后不再自动配对
- transactions(deleted_at, occurred_at, direction) 复合索引：优化统计全量加载与按月过滤
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "transactions",
        sa.Column(
            "refund_link_suppressed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_index(
        "ix_transactions_deleted_occurred_direction",
        "transactions",
        ["deleted_at", "occurred_at", "direction"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_transactions_deleted_occurred_direction", table_name="transactions")
    op.drop_column("transactions", "refund_link_suppressed")
