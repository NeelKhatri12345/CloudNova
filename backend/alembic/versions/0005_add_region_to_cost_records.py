"""Add region column to cost_records and update unique constraint.

Changes:
  1. Add ``region`` column (VARCHAR 32, NOT NULL, default '' during backfill)
  2. Drop old unique constraint ``uq_cost_record_account_service_date_granularity``
  3. Create new unique constraint ``uq_cost_record_account_service_date_region_granularity``
  4. Create index ``ix_cost_records_region``

Revision ID: 0005
Revises: 0004
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = "cost_records"
_OLD_UQ = "uq_cost_record_account_service_date_granularity"
_NEW_UQ = "uq_cost_record_account_service_date_region_granularity"
_REGION_IDX = "ix_cost_records_region"


def upgrade() -> None:
    # ------------------------------------------------------------------
    # Step 1 – Add region as nullable so existing rows are not rejected
    # ------------------------------------------------------------------
    op.add_column(
        _TABLE,
        sa.Column("region", sa.String(32), nullable=True),
    )

    # ------------------------------------------------------------------
    # Step 2 – Back-fill region with an empty string for existing rows
    # ------------------------------------------------------------------
    op.execute(sa.text(f"UPDATE {_TABLE} SET region = '' WHERE region IS NULL"))

    # ------------------------------------------------------------------
    # Step 3 – Tighten to NOT NULL
    # ------------------------------------------------------------------
    op.alter_column(_TABLE, "region", nullable=False)

    # ------------------------------------------------------------------
    # Step 4 – Drop the old unique constraint
    # ------------------------------------------------------------------
    op.drop_constraint(_OLD_UQ, _TABLE, type_="unique")

    # ------------------------------------------------------------------
    # Step 5 – Create the new unique constraint (includes region)
    # ------------------------------------------------------------------
    op.create_unique_constraint(
        _NEW_UQ,
        _TABLE,
        ["aws_account_id", "service_name", "usage_date", "region", "granularity"],
    )

    # ------------------------------------------------------------------
    # Step 6 – Add index on region for fast filtering
    # ------------------------------------------------------------------
    op.create_index(_REGION_IDX, _TABLE, ["region"])


def downgrade() -> None:
    # Remove index
    op.drop_index(_REGION_IDX, table_name=_TABLE)

    # Swap unique constraints back
    op.drop_constraint(_NEW_UQ, _TABLE, type_="unique")
    op.create_unique_constraint(
        _OLD_UQ,
        _TABLE,
        ["aws_account_id", "service_name", "usage_date", "granularity"],
    )

    # Drop region column
    op.drop_column(_TABLE, "region")
