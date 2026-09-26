"""Add Terraform bindings and sanitized resource index tables.

Revision ID: 0007
Revises: 0006
Create Date: 2026-09-16
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "terraform_bindings",
        sa.Column("aws_account_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("repository_identifier", sa.String(length=512), nullable=True),
        sa.Column("default_branch", sa.String(length=128), server_default="main", nullable=False),
        sa.Column("terraform_root_path", sa.String(length=512), server_default="", nullable=False),
        sa.Column(
            "state_backend_type",
            sa.Enum("s3", name="terraform_state_backend_type", native_enum=False),
            server_default="s3",
            nullable=False,
        ),
        sa.Column("state_s3_bucket", sa.String(length=255), nullable=True),
        sa.Column("state_s3_key", sa.String(length=1024), nullable=True),
        sa.Column("state_s3_region", sa.String(length=32), nullable=True),
        sa.Column("state_role_arn", sa.Text(), nullable=True),
        sa.Column("workspace_name", sa.String(length=255), nullable=True),
        sa.Column(
            "index_status",
            sa.Enum(
                "idle",
                "refreshing",
                "succeeded",
                "failed",
                name="terraform_index_status",
                native_enum=False,
            ),
            server_default="idle",
            nullable=False,
        ),
        sa.Column("last_indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("index_error", sa.Text(), nullable=True),
        sa.Column("indexed_resource_count", sa.Integer(), server_default="0", nullable=False),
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
        sa.ForeignKeyConstraint(["aws_account_id"], ["aws_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("aws_account_id", "name", name="uq_terraform_binding_account_name"),
    )
    op.create_index(
        op.f("ix_terraform_bindings_aws_account_id"),
        "terraform_bindings",
        ["aws_account_id"],
        unique=False,
    )

    op.create_table(
        "terraform_resource_index",
        sa.Column("terraform_binding_id", sa.Integer(), nullable=False),
        sa.Column("aws_account_id", sa.Integer(), nullable=False),
        sa.Column("terraform_resource_type", sa.String(length=128), nullable=False),
        sa.Column("terraform_address", sa.String(length=1024), nullable=False),
        sa.Column("aws_resource_id", sa.String(length=512), nullable=False),
        sa.Column("cloud_resource_type", sa.String(length=64), nullable=True),
        sa.Column("region", sa.String(length=32), nullable=True),
        sa.Column("workspace_name", sa.String(length=255), nullable=True),
        sa.Column("source", sa.String(length=32), server_default="state", nullable=False),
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
        sa.ForeignKeyConstraint(["aws_account_id"], ["aws_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["terraform_binding_id"], ["terraform_bindings.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "terraform_binding_id",
            "terraform_address",
            name="uq_tf_index_binding_address",
        ),
    )
    op.create_index(
        op.f("ix_terraform_resource_index_terraform_binding_id"),
        "terraform_resource_index",
        ["terraform_binding_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_terraform_resource_index_aws_account_id"),
        "terraform_resource_index",
        ["aws_account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_terraform_resource_index_aws_resource_id"),
        "terraform_resource_index",
        ["aws_resource_id"],
        unique=False,
    )
    op.create_index(
        "ix_tf_index_account_resource",
        "terraform_resource_index",
        ["aws_account_id", "aws_resource_id", "cloud_resource_type"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_tf_index_account_resource", table_name="terraform_resource_index")
    op.drop_index(
        op.f("ix_terraform_resource_index_aws_resource_id"), table_name="terraform_resource_index"
    )
    op.drop_index(
        op.f("ix_terraform_resource_index_aws_account_id"), table_name="terraform_resource_index"
    )
    op.drop_index(
        op.f("ix_terraform_resource_index_terraform_binding_id"),
        table_name="terraform_resource_index",
    )
    op.drop_table("terraform_resource_index")
    op.drop_index(op.f("ix_terraform_bindings_aws_account_id"), table_name="terraform_bindings")
    op.drop_table("terraform_bindings")
    op.execute("DROP TYPE IF EXISTS terraform_state_backend_type")
    op.execute("DROP TYPE IF EXISTS terraform_index_status")
