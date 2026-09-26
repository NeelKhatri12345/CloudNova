"""Add plan metadata columns to iac_remediation_runs.

Revision ID: 0010
Revises: 0009
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: Union[str, None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "iac_remediation_runs",
        sa.Column("planned_commit_sha", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "iac_remediation_runs",
        sa.Column("plan_summary", sa.Text(), nullable=True),
    )
    op.add_column(
        "iac_remediation_runs",
        sa.Column("plan_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "iac_remediation_runs",
        sa.Column("plan_completed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("iac_remediation_runs", "plan_completed_at")
    op.drop_column("iac_remediation_runs", "plan_started_at")
    op.drop_column("iac_remediation_runs", "plan_summary")
    op.drop_column("iac_remediation_runs", "planned_commit_sha")
