"""Initial schema: users, aws_accounts, cost_records, recommendations."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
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
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)
    op.create_index(op.f("ix_users_username"), "users", ["username"], unique=True)

    op.create_table(
        "aws_accounts",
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
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("aws_account_id", sa.String(length=12), nullable=False),
        sa.Column("account_name", sa.String(length=255), nullable=True),
        sa.Column("role_arn", sa.Text(), nullable=True),
        sa.Column(
            "default_region", sa.String(length=32), server_default="us-east-1", nullable=False
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_aws_accounts_aws_account_id"), "aws_accounts", ["aws_account_id"], unique=False
    )
    op.create_index(op.f("ix_aws_accounts_user_id"), "aws_accounts", ["user_id"], unique=False)

    op.create_table(
        "cost_records",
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
        sa.Column("aws_account_id", sa.Integer(), nullable=False),
        sa.Column("service_name", sa.String(length=128), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="USD", nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column(
            "granularity",
            sa.Enum("daily", "monthly", name="cost_granularity", native_enum=False),
            nullable=False,
        ),
        sa.Column("extra_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(["aws_account_id"], ["aws_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "aws_account_id",
            "service_name",
            "usage_date",
            "granularity",
            name="uq_cost_record_account_service_date_granularity",
        ),
    )
    op.create_index(
        op.f("ix_cost_records_aws_account_id"), "cost_records", ["aws_account_id"], unique=False
    )
    op.create_index(
        op.f("ix_cost_records_service_name"), "cost_records", ["service_name"], unique=False
    )
    op.create_index(
        op.f("ix_cost_records_usage_date"), "cost_records", ["usage_date"], unique=False
    )

    op.create_table(
        "recommendations",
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
        sa.Column("aws_account_id", sa.Integer(), nullable=False),
        sa.Column("recommendation_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("estimated_savings", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("currency", sa.String(length=3), server_default="USD", nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "acknowledged",
                "implemented",
                "dismissed",
                name="recommendation_status",
                native_enum=False,
            ),
            server_default="open",
            nullable=False,
        ),
        sa.Column("resource_id", sa.String(length=512), nullable=True),
        sa.ForeignKeyConstraint(["aws_account_id"], ["aws_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_recommendations_aws_account_id"),
        "recommendations",
        ["aws_account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_recommendations_recommendation_type"),
        "recommendations",
        ["recommendation_type"],
        unique=False,
    )
    op.create_index(op.f("ix_recommendations_status"), "recommendations", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_recommendations_status"), table_name="recommendations")
    op.drop_index(op.f("ix_recommendations_recommendation_type"), table_name="recommendations")
    op.drop_index(op.f("ix_recommendations_aws_account_id"), table_name="recommendations")
    op.drop_table("recommendations")

    op.drop_index(op.f("ix_cost_records_usage_date"), table_name="cost_records")
    op.drop_index(op.f("ix_cost_records_service_name"), table_name="cost_records")
    op.drop_index(op.f("ix_cost_records_aws_account_id"), table_name="cost_records")
    op.drop_table("cost_records")

    op.drop_index(op.f("ix_aws_accounts_user_id"), table_name="aws_accounts")
    op.drop_index(op.f("ix_aws_accounts_aws_account_id"), table_name="aws_accounts")
    op.drop_table("aws_accounts")

    op.drop_index(op.f("ix_users_username"), table_name="users")
    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")

    op.execute("DROP TYPE IF EXISTS cost_granularity")
    op.execute("DROP TYPE IF EXISTS recommendation_status")
