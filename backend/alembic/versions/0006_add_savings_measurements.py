"""Add savings_measurements table for realized savings tracking.

Revision ID: 0006
Revises: d37bddf415af
Create Date: 2026-09-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: Union[str, None] = "d37bddf415af"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "savings_measurements",
        sa.Column("approval_request_id", sa.Integer(), nullable=False),
        sa.Column("aws_account_id", sa.Integer(), nullable=False),
        sa.Column("rule_id", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=512), nullable=False),
        sa.Column("resource_type", sa.String(length=128), nullable=False),
        sa.Column("service", sa.String(length=64), nullable=False),
        sa.Column("region", sa.String(length=32), nullable=False),
        sa.Column("execution_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("estimated_savings", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="USD"),
        sa.Column("baseline_start_date", sa.Date(), nullable=True),
        sa.Column("baseline_end_date", sa.Date(), nullable=True),
        sa.Column("observation_start_date", sa.Date(), nullable=True),
        sa.Column("observation_end_date", sa.Date(), nullable=True),
        sa.Column("baseline_cost", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("observation_cost", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("realized_savings", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("realized_savings_monthly", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column(
            "measurement_basis",
            sa.Enum(
                "service_region_allocated",
                "service_region_level",
                "insufficient_data",
                "not_applicable",
                name="savings_measurement_basis",
                native_enum=False,
            ),
            nullable=False,
            server_default="insufficient_data",
        ),
        sa.Column(
            "measurement_status",
            sa.Enum(
                "awaiting_data",
                "measuring",
                "measured",
                "insufficient_data",
                "failed",
                "not_applicable",
                name="savings_measurement_status",
                native_enum=False,
            ),
            nullable=False,
            server_default="awaiting_data",
        ),
        sa.Column(
            "details", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"
        ),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["approval_request_id"], ["approval_requests.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["aws_account_id"], ["aws_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("approval_request_id", name="uq_savings_measurement_approval_request"),
    )
    op.create_index(
        op.f("ix_savings_measurements_approval_request_id"),
        "savings_measurements",
        ["approval_request_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_savings_measurements_aws_account_id"),
        "savings_measurements",
        ["aws_account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_savings_measurements_rule_id"),
        "savings_measurements",
        ["rule_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_savings_measurements_measurement_status"),
        "savings_measurements",
        ["measurement_status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_savings_measurements_measurement_status"), table_name="savings_measurements"
    )
    op.drop_index(op.f("ix_savings_measurements_rule_id"), table_name="savings_measurements")
    op.drop_index(op.f("ix_savings_measurements_aws_account_id"), table_name="savings_measurements")
    op.drop_index(
        op.f("ix_savings_measurements_approval_request_id"), table_name="savings_measurements"
    )
    op.drop_table("savings_measurements")
    op.execute("DROP TYPE IF EXISTS savings_measurement_basis")
    op.execute("DROP TYPE IF EXISTS savings_measurement_status")
