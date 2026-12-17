"""分类规则启用状态（BE-3 / 12.17 内置关键词规则停用）

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-17

变更：
- category_rules.is_active：规则启用状态，默认 true（启用）
- 只新增字段，不删不改现有结构，可平滑升级与回滚
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "category_rules",
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("category_rules", "is_active")
