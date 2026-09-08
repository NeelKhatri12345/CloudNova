"""Add inventory_items table.

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "inventory_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("aws_account_db_id", sa.Integer(), nullable=False),
        sa.Column("resource_id", sa.String(length=512), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=512), nullable=True),
        sa.Column("region", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=True),
        sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("resource_created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "extra",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["aws_account_db_id"],
            ["aws_accounts.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_inventory_items_aws_account_db_id"),
        "inventory_items",
        ["aws_account_db_id"],
    )
    op.create_index(
        op.f("ix_inventory_items_resource_type"),
        "inventory_items",
        ["resource_type"],
    )
    op.create_index(
        "uq_inventory_account_resource",
        "inventory_items",
        ["aws_account_db_id", "resource_id", "resource_type"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "uq_inventory_account_resource", table_name="inventory_items"
    )
    op.drop_index(
        op.f("ix_inventory_items_resource_type"), table_name="inventory_items"
    )
    op.drop_index(
        op.f("ix_inventory_items_aws_account_db_id"),
        table_name="inventory_items",
    )
    op.drop_table("inventory_items")
