"""Widen audit_logs.action to fit all AuditAction values.

Revision ID: 0017
Revises: 0016

The column was created as VARCHAR(16) from the original six audit_action enum
names (max length REQUEST_APPROVAL). Later AuditAction members such as
terraform_binding_updated exceed 16 characters and caused insert failures.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: Union[str, None] = "0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ACTION_LENGTH = 64


def upgrade() -> None:
    op.alter_column(
        "audit_logs",
        "action",
        existing_type=sa.String(length=16),
        type_=sa.String(length=_ACTION_LENGTH),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "audit_logs",
        "action",
        existing_type=sa.String(length=_ACTION_LENGTH),
        type_=sa.String(length=16),
        existing_nullable=False,
    )
