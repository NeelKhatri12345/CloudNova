"""Add merge lifecycle columns to iac_remediation_runs.

Revision ID: 0011
Revises: 0010
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: Union[str, None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "iac_remediation_runs",
        sa.Column("awaiting_merge_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "iac_remediation_runs",
        sa.Column("merged_commit_sha", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "iac_remediation_runs",
        sa.Column("applying_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("iac_remediation_runs", "applying_at")
    op.drop_column("iac_remediation_runs", "merged_commit_sha")
    op.drop_column("iac_remediation_runs", "awaiting_merge_at")
