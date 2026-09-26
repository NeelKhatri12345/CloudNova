"""Add apply_role_arn to terraform_bindings for GitHub Actions OIDC.

Revision ID: 0012
Revises: 0011
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "terraform_bindings",
        sa.Column("apply_role_arn", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("terraform_bindings", "apply_role_arn")
