"""Remove Terraform bindings, resource index, IaC remediation, and execution_mode.

Revision ID: 0018
Revises: 0017
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: Union[str, None] = "0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_table("iac_remediation_runs")
    op.drop_table("terraform_resource_index")
    op.drop_table("terraform_bindings")
    op.drop_column("approval_requests", "execution_mode")


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade not supported: Terraform/IaC tables were removed intentionally."
    )
