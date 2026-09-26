"""Add execution_mode to approval_requests.

Revision ID: 0015
Revises: 0014
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: Union[str, None] = "0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "approval_requests",
        sa.Column(
            "execution_mode",
            sa.String(length=32),
            nullable=False,
            server_default="direct_aws",
        ),
    )


def downgrade() -> None:
    op.drop_column("approval_requests", "execution_mode")
