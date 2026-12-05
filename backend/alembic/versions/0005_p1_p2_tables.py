"""P1 物品档案与 P2 购买意图表

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-05

变更：
- wardrobe_items：物品名称/价格/购入与首次穿着时间/分类/图片哈希与地址/软删除
- purchase_intents：冷静期状态机所需字段
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wardrobe_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("price_cents", sa.BigInteger(), nullable=False),
        sa.Column("purchased_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_worn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("image_hash", sa.String(length=128), nullable=True),
        sa.Column("image_url", sa.String(length=1024), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_wardrobe_items_purchased_at", "wardrobe_items", ["purchased_at"])
    op.create_index("ix_wardrobe_items_image_hash", "wardrobe_items", ["image_hash"])
    op.create_index("ix_wardrobe_items_category_id", "wardrobe_items", ["category_id"])

    op.create_table(
        "purchase_intents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("item_name", sa.String(length=255), nullable=False),
        sa.Column("price_cents", sa.BigInteger(), nullable=False),
        sa.Column("image_url", sa.String(length=1024), nullable=True),
        sa.Column("link", sa.String(length=1024), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="CREATED", nullable=False),
        sa.Column("cooling_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision", sa.String(length=16), nullable=True),
        sa.Column(
            "deferred_once", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_purchase_intents_status", "purchase_intents", ["status"])
    op.create_index(
        "ix_purchase_intents_cooling_ends_at", "purchase_intents", ["cooling_ends_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_purchase_intents_cooling_ends_at", table_name="purchase_intents")
    op.drop_index("ix_purchase_intents_status", table_name="purchase_intents")
    op.drop_table("purchase_intents")
    op.drop_index("ix_wardrobe_items_category_id", table_name="wardrobe_items")
    op.drop_index("ix_wardrobe_items_image_hash", table_name="wardrobe_items")
    op.drop_index("ix_wardrobe_items_purchased_at", table_name="wardrobe_items")
    op.drop_table("wardrobe_items")
