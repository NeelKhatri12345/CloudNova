"""Replace service-specific resource tables with a single cloud_resources table.

This migration:
  1. Renames inventory_items → cloud_resources
  2. Renames column extra → metadata
  3. Renames column last_seen_at → discovered_at
  4. Adds columns: aws_account_id, service, arn
  5. Back-fills service from resource_type (e.g. "ec2:instance" → "ec2")
  6. Back-fills aws_account_id via join to aws_accounts
  7. Updates indexes
  8. Drops the five service-specific tables: ec2_resources, rds_resources,
     s3_buckets, lambda_resources, ebs_volumes

Revision ID: 0004
Revises: 0003
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# ======================================================================
# Helpers
# ======================================================================
_OLD_UQ_IDX = "uq_inventory_account_resource"
_NEW_UQ_IDX = "uq_cloud_resource_account_resource_type"
_OLD_TYPE_IDX = "ix_inventory_items_resource_type"
_NEW_TYPE_IDX = "ix_cloud_resources_resource_type"
_OLD_ACCT_IDX = "ix_inventory_items_aws_account_db_id"
_NEW_ACCT_IDX = "ix_cloud_resources_aws_account_db_id"

_SERVICE_TABLES = (
    "ebs_volumes",
    "lambda_resources",
    "s3_buckets",
    "rds_resources",
    "ec2_resources",
)

_SERVICE_UQ_INDEXES = {
    "ebs_volumes": "uq_ebs_account_volume",
    "lambda_resources": "uq_lambda_account_function",
    "s3_buckets": "uq_s3_account_bucket",
    "rds_resources": "uq_rds_account_instance",
    "ec2_resources": "uq_ec2_account_instance",
}

_SERVICE_FK_INDEXES = {
    "ebs_volumes": "ix_ebs_volumes_aws_account_db_id",
    "lambda_resources": "ix_lambda_resources_aws_account_db_id",
    "s3_buckets": "ix_s3_buckets_aws_account_db_id",
    "rds_resources": "ix_rds_resources_aws_account_db_id",
    "ec2_resources": "ix_ec2_resources_aws_account_db_id",
}


# ======================================================================
# upgrade
# ======================================================================
def upgrade() -> None:
    # ------------------------------------------------------------------
    # Step 1 – Rename the table
    # ------------------------------------------------------------------
    op.rename_table("inventory_items", "cloud_resources")

    # ------------------------------------------------------------------
    # Step 2 – Rename columns
    # ------------------------------------------------------------------
    op.alter_column("cloud_resources", "extra", new_column_name="resource_metadata")
    op.alter_column("cloud_resources", "last_seen_at", new_column_name="discovered_at")

    # ------------------------------------------------------------------
    # Step 3 – Add new columns (nullable first; we back-fill then tighten)
    # ------------------------------------------------------------------
    op.add_column(
        "cloud_resources",
        sa.Column("aws_account_id", sa.String(12), nullable=True),
    )
    op.add_column(
        "cloud_resources",
        sa.Column("service", sa.String(64), nullable=True),
    )
    op.add_column(
        "cloud_resources",
        sa.Column("arn", sa.String(2048), nullable=True),
    )

    # ------------------------------------------------------------------
    # Step 4 – Back-fill aws_account_id from the aws_accounts table
    # ------------------------------------------------------------------
    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
        UPDATE cloud_resources cr
        SET aws_account_id = a.aws_account_id
        FROM aws_accounts a
        WHERE a.id = cr.aws_account_db_id
        """
        )
    )

    # ------------------------------------------------------------------
    # Step 5 – Back-fill service from resource_type (split on ':')
    # ------------------------------------------------------------------
    bind.execute(
        sa.text(
            """
        UPDATE cloud_resources
        SET service = SPLIT_PART(resource_type, ':', 1)
        """
        )
    )

    # ------------------------------------------------------------------
    # Step 6 – Tighten NOT NULL constraints on the back-filled columns
    # ------------------------------------------------------------------
    op.alter_column("cloud_resources", "aws_account_id", nullable=False)
    op.alter_column("cloud_resources", "service", nullable=False)

    # ------------------------------------------------------------------
    # Step 7 – Update indexes
    # ------------------------------------------------------------------
    # Drop old indexes (renamed from inventory_items)
    op.drop_index(_OLD_UQ_IDX, table_name="cloud_resources")
    op.drop_index(_OLD_TYPE_IDX, table_name="cloud_resources")
    op.drop_index(_OLD_ACCT_IDX, table_name="cloud_resources")

    # Create new indexes
    op.create_index(
        _NEW_UQ_IDX,
        "cloud_resources",
        ["aws_account_db_id", "resource_id", "resource_type"],
        unique=True,
    )
    op.create_index(
        _NEW_TYPE_IDX,
        "cloud_resources",
        ["resource_type"],
    )
    op.create_index(
        _NEW_ACCT_IDX,
        "cloud_resources",
        ["aws_account_db_id"],
    )
    op.create_index(
        "ix_cloud_resources_aws_account_id",
        "cloud_resources",
        ["aws_account_id"],
    )
    op.create_index(
        "ix_cloud_resources_service",
        "cloud_resources",
        ["service"],
    )
    op.create_index(
        "ix_cloud_resources_region",
        "cloud_resources",
        ["region"],
    )

    # ------------------------------------------------------------------
    # Step 8 – Drop the five service-specific tables
    # ------------------------------------------------------------------
    for table in _SERVICE_TABLES:
        op.drop_index(_SERVICE_UQ_INDEXES[table], table_name=table)
        op.drop_index(_SERVICE_FK_INDEXES[table], table_name=table)
        op.drop_table(table)


# ======================================================================
# downgrade
# ======================================================================
def downgrade() -> None:
    # ------------------------------------------------------------------
    # Re-create the five service-specific tables
    # ------------------------------------------------------------------
    _TIMESTAMP_COLS = [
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
    ]

    def _fk_col():
        return sa.Column("aws_account_db_id", sa.Integer(), nullable=False)

    def _fk_constraint():
        return sa.ForeignKeyConstraint(
            ["aws_account_db_id"], ["aws_accounts.id"], ondelete="CASCADE"
        )

    def _tags_col():
        return sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        )

    def _last_seen():
        return sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False)

    # EC2
    op.create_table(
        "ec2_resources",
        *_TIMESTAMP_COLS,
        _fk_col(),
        sa.Column("instance_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("instance_type", sa.String(64), nullable=False),
        sa.Column("region", sa.String(32), nullable=False),
        sa.Column("availability_zone", sa.String(32), nullable=True),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("private_ip", sa.String(45), nullable=True),
        sa.Column("public_ip", sa.String(45), nullable=True),
        sa.Column("vpc_id", sa.String(64), nullable=True),
        sa.Column("subnet_id", sa.String(64), nullable=True),
        sa.Column("platform", sa.String(64), nullable=True),
        sa.Column("architecture", sa.String(32), nullable=True),
        _tags_col(),
        sa.Column("launch_time", sa.DateTime(timezone=True), nullable=True),
        _last_seen(),
        _fk_constraint(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ec2_resources_aws_account_db_id", "ec2_resources", ["aws_account_db_id"])
    op.create_index(
        "uq_ec2_account_instance",
        "ec2_resources",
        ["aws_account_db_id", "instance_id"],
        unique=True,
    )

    # RDS
    op.create_table(
        "rds_resources",
        *_TIMESTAMP_COLS,
        _fk_col(),
        sa.Column("db_instance_id", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("engine", sa.String(64), nullable=False),
        sa.Column("engine_version", sa.String(64), nullable=True),
        sa.Column("instance_class", sa.String(64), nullable=False),
        sa.Column("region", sa.String(32), nullable=False),
        sa.Column("availability_zone", sa.String(32), nullable=True),
        sa.Column("multi_az", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.String(64), nullable=False),
        sa.Column("storage_gb", sa.Integer(), nullable=True),
        sa.Column("storage_type", sa.String(32), nullable=True),
        sa.Column("vpc_id", sa.String(64), nullable=True),
        sa.Column("endpoint", sa.String(512), nullable=True),
        sa.Column("port", sa.Integer(), nullable=True),
        _tags_col(),
        sa.Column("instance_created_at", sa.DateTime(timezone=True), nullable=True),
        _last_seen(),
        _fk_constraint(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rds_resources_aws_account_db_id", "rds_resources", ["aws_account_db_id"])
    op.create_index(
        "uq_rds_account_instance",
        "rds_resources",
        ["aws_account_db_id", "db_instance_id"],
        unique=True,
    )

    # S3
    op.create_table(
        "s3_buckets",
        *_TIMESTAMP_COLS,
        _fk_col(),
        sa.Column("bucket_name", sa.String(255), nullable=False),
        sa.Column("region", sa.String(32), nullable=False),
        _tags_col(),
        sa.Column("bucket_created_at", sa.DateTime(timezone=True), nullable=True),
        _last_seen(),
        _fk_constraint(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_s3_buckets_aws_account_db_id", "s3_buckets", ["aws_account_db_id"])
    op.create_index(
        "uq_s3_account_bucket", "s3_buckets", ["aws_account_db_id", "bucket_name"], unique=True
    )

    # Lambda
    op.create_table(
        "lambda_resources",
        *_TIMESTAMP_COLS,
        _fk_col(),
        sa.Column("function_name", sa.String(255), nullable=False),
        sa.Column("runtime", sa.String(64), nullable=True),
        sa.Column("handler", sa.String(255), nullable=True),
        sa.Column("region", sa.String(32), nullable=False),
        sa.Column("state", sa.String(32), nullable=True),
        sa.Column("memory_mb", sa.Integer(), nullable=True),
        sa.Column("timeout_seconds", sa.Integer(), nullable=True),
        sa.Column("code_size_bytes", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(512), nullable=True),
        sa.Column("architectures", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        _tags_col(),
        sa.Column("last_modified_at", sa.DateTime(timezone=True), nullable=True),
        _last_seen(),
        _fk_constraint(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_lambda_resources_aws_account_db_id", "lambda_resources", ["aws_account_db_id"]
    )
    op.create_index(
        "uq_lambda_account_function",
        "lambda_resources",
        ["aws_account_db_id", "function_name"],
        unique=True,
    )

    # EBS
    op.create_table(
        "ebs_volumes",
        *_TIMESTAMP_COLS,
        _fk_col(),
        sa.Column("volume_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("volume_type", sa.String(32), nullable=False),
        sa.Column("size_gb", sa.Integer(), nullable=False),
        sa.Column("region", sa.String(32), nullable=False),
        sa.Column("availability_zone", sa.String(32), nullable=True),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("iops", sa.Integer(), nullable=True),
        sa.Column("throughput_mbps", sa.Integer(), nullable=True),
        sa.Column("encrypted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("snapshot_id", sa.String(64), nullable=True),
        sa.Column("attached_instance_id", sa.String(64), nullable=True),
        sa.Column("attachment_state", sa.String(32), nullable=True),
        _tags_col(),
        sa.Column("volume_created_at", sa.DateTime(timezone=True), nullable=True),
        _last_seen(),
        _fk_constraint(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ebs_volumes_aws_account_db_id", "ebs_volumes", ["aws_account_db_id"])
    op.create_index(
        "uq_ebs_account_volume", "ebs_volumes", ["aws_account_db_id", "volume_id"], unique=True
    )

    # ------------------------------------------------------------------
    # Revert cloud_resources → inventory_items
    # ------------------------------------------------------------------
    # Drop new indexes
    op.drop_index("ix_cloud_resources_region", table_name="cloud_resources")
    op.drop_index("ix_cloud_resources_service", table_name="cloud_resources")
    op.drop_index("ix_cloud_resources_aws_account_id", table_name="cloud_resources")
    op.drop_index(_NEW_ACCT_IDX, table_name="cloud_resources")
    op.drop_index(_NEW_TYPE_IDX, table_name="cloud_resources")
    op.drop_index(_NEW_UQ_IDX, table_name="cloud_resources")

    # Drop added columns
    op.drop_column("cloud_resources", "arn")
    op.drop_column("cloud_resources", "service")
    op.drop_column("cloud_resources", "aws_account_id")

    # Rename columns back
    op.alter_column("cloud_resources", "discovered_at", new_column_name="last_seen_at")
    op.alter_column("cloud_resources", "resource_metadata", new_column_name="extra")

    # Rename table back
    op.rename_table("cloud_resources", "inventory_items")

    # Re-create old indexes on inventory_items
    op.create_index(
        _OLD_UQ_IDX,
        "inventory_items",
        ["aws_account_db_id", "resource_id", "resource_type"],
        unique=True,
    )
    op.create_index(_OLD_TYPE_IDX, "inventory_items", ["resource_type"])
    op.create_index(_OLD_ACCT_IDX, "inventory_items", ["aws_account_db_id"])
