"""Normalize legacy uppercase approval_requests.execution_mode values.

Revision ID: 0016
Revises: 0015

Rows backfilled by migration 0015 received lowercase server_default direct_aws.
ORM inserts before value-based enum binding could persist member names
(DIRECT_AWS / TERRAFORM_IAC). This migration normalizes only those legacy values.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0016"
down_revision: Union[str, None] = "0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE approval_requests
        SET execution_mode = 'direct_aws'
        WHERE execution_mode = 'DIRECT_AWS'
        """
    )
    op.execute(
        """
        UPDATE approval_requests
        SET execution_mode = 'terraform_iac'
        WHERE execution_mode = 'TERRAFORM_IAC'
        """
    )


def downgrade() -> None:
    # Data normalization is not reversed; lowercase values remain canonical.
    pass
