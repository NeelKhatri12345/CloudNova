"""Add iac_remediation_runs table.

Revision ID: 0009
Revises: 0008
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "iac_remediation_runs",
        sa.Column("approval_request_id", sa.Integer(), nullable=False),
        sa.Column("aws_account_id", sa.Integer(), nullable=False),
        sa.Column("terraform_binding_id", sa.Integer(), nullable=False),
        sa.Column("initiated_by_user_id", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "generating",
                "pr_created",
                "plan_running",
                "plan_passed",
                "plan_failed",
                "awaiting_merge",
                "applying",
                "applied",
                "failed",
                name="iac_remediation_run_status",
                native_enum=False,
            ),
            server_default="generating",
            nullable=False,
        ),
        sa.Column("rule_id", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=512), nullable=False),
        sa.Column("resource_type", sa.String(length=128), nullable=False),
        sa.Column("terraform_address", sa.String(length=1024), nullable=True),
        sa.Column("terraform_resource_type", sa.String(length=128), nullable=True),
        sa.Column("repository_identifier", sa.String(length=512), nullable=True),
        sa.Column("default_branch", sa.String(length=128), server_default="main", nullable=False),
        sa.Column("remediation_branch", sa.String(length=255), nullable=True),
        sa.Column("pull_request_number", sa.Integer(), nullable=True),
        sa.Column("pull_request_url", sa.String(length=1024), nullable=True),
        sa.Column("commit_sha", sa.String(length=64), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["terraform_binding_id"], ["terraform_bindings.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["initiated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_iac_remediation_runs_approval_request_id"),
        "iac_remediation_runs",
        ["approval_request_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_iac_remediation_runs_aws_account_id"),
        "iac_remediation_runs",
        ["aws_account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_iac_remediation_runs_terraform_binding_id"),
        "iac_remediation_runs",
        ["terraform_binding_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_iac_remediation_runs_status"),
        "iac_remediation_runs",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_iac_remediation_runs_rule_id"),
        "iac_remediation_runs",
        ["rule_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_iac_remediation_runs_resource_id"),
        "iac_remediation_runs",
        ["resource_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_iac_remediation_runs_resource_id"), table_name="iac_remediation_runs")
    op.drop_index(op.f("ix_iac_remediation_runs_rule_id"), table_name="iac_remediation_runs")
    op.drop_index(op.f("ix_iac_remediation_runs_status"), table_name="iac_remediation_runs")
    op.drop_index(
        op.f("ix_iac_remediation_runs_terraform_binding_id"), table_name="iac_remediation_runs"
    )
    op.drop_index(op.f("ix_iac_remediation_runs_aws_account_id"), table_name="iac_remediation_runs")
    op.drop_index(
        op.f("ix_iac_remediation_runs_approval_request_id"), table_name="iac_remediation_runs"
    )
    op.drop_table("iac_remediation_runs")
