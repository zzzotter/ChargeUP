"""购买意图乐观锁版本号与交易疑似重复标记

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-15

变更：
- purchase_intents.version：乐观锁版本号，默认 0
- transactions.is_duplicate：弱指纹查重命中的疑似重复标记，默认 false
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "purchase_intents",
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "transactions",
        sa.Column(
            "is_duplicate",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("transactions", "is_duplicate")
    op.drop_column("purchase_intents", "version")
