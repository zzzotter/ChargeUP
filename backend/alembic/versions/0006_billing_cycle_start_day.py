"""用户设置：账单起始日（BE-06）

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-15

变更：
- app_settings 增加 billing_cycle_start_day（1–28，默认 1 = 自然月）
- 只新增字段，不删不改现有结构，可平滑升级与回滚
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "app_settings",
        sa.Column(
            "billing_cycle_start_day",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
    )


def downgrade() -> None:
    op.drop_column("app_settings", "billing_cycle_start_day")