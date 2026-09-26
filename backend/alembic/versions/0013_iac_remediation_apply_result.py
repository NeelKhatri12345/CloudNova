"""Add apply result columns to iac_remediation_runs.

Revision ID: 0013
Revises: 0012
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: Union[str, None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "iac_remediation_runs",
        sa.Column("apply_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "iac_remediation_runs",
        sa.Column("apply_completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "iac_remediation_runs",
        sa.Column("applied_commit_sha", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "iac_remediation_runs",
        sa.Column("apply_summary", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("iac_remediation_runs", "apply_summary")
    op.drop_column("iac_remediation_runs", "applied_commit_sha")
    op.drop_column("iac_remediation_runs", "apply_completed_at")
    op.drop_column("iac_remediation_runs", "apply_started_at")
