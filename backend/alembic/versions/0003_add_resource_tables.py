"""Add dedicated resource tables: ec2, rds, s3, lambda, ebs.

Revision ID: 0003
Revises: 0002
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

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
    return sa.ForeignKeyConstraint(["aws_account_db_id"], ["aws_accounts.id"], ondelete="CASCADE")


def _tags_col():
    return sa.Column(
        "tags",
        postgresql.JSONB(astext_type=sa.Text()),
        server_default="{}",
        nullable=False,
    )


def _last_seen():
    return sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False)


# ======================================================================
# EC2
# ======================================================================
def _create_ec2() -> None:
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
    op.create_index(
        op.f("ix_ec2_resources_aws_account_db_id"),
        "ec2_resources",
        ["aws_account_db_id"],
    )
    op.create_index(
        "uq_ec2_account_instance",
        "ec2_resources",
        ["aws_account_db_id", "instance_id"],
        unique=True,
    )


# ======================================================================
# RDS
# ======================================================================
def _create_rds() -> None:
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
    op.create_index(
        op.f("ix_rds_resources_aws_account_db_id"),
        "rds_resources",
        ["aws_account_db_id"],
    )
    op.create_index(
        "uq_rds_account_instance",
        "rds_resources",
        ["aws_account_db_id", "db_instance_id"],
        unique=True,
    )


# ======================================================================
# S3
# ======================================================================
def _create_s3() -> None:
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
    op.create_index(
        op.f("ix_s3_buckets_aws_account_db_id"),
        "s3_buckets",
        ["aws_account_db_id"],
    )
    op.create_index(
        "uq_s3_account_bucket",
        "s3_buckets",
        ["aws_account_db_id", "bucket_name"],
        unique=True,
    )


# ======================================================================
# Lambda
# ======================================================================
def _create_lambda() -> None:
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
        sa.Column(
            "architectures",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        _tags_col(),
        sa.Column("last_modified_at", sa.DateTime(timezone=True), nullable=True),
        _last_seen(),
        _fk_constraint(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_lambda_resources_aws_account_db_id"),
        "lambda_resources",
        ["aws_account_db_id"],
    )
    op.create_index(
        "uq_lambda_account_function",
        "lambda_resources",
        ["aws_account_db_id", "function_name"],
        unique=True,
    )


# ======================================================================
# EBS
# ======================================================================
def _create_ebs() -> None:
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
    op.create_index(
        op.f("ix_ebs_volumes_aws_account_db_id"),
        "ebs_volumes",
        ["aws_account_db_id"],
    )
    op.create_index(
        "uq_ebs_account_volume",
        "ebs_volumes",
        ["aws_account_db_id", "volume_id"],
        unique=True,
    )


# ======================================================================
# Entry points
# ======================================================================
def upgrade() -> None:
    _create_ec2()
    _create_rds()
    _create_s3()
    _create_lambda()
    _create_ebs()


def downgrade() -> None:
    for table in (
        "ebs_volumes",
        "lambda_resources",
        "s3_buckets",
        "rds_resources",
        "ec2_resources",
    ):
        # Drop unique indexes
        uq_map = {
            "ebs_volumes": "uq_ebs_account_volume",
            "lambda_resources": "uq_lambda_account_function",
            "s3_buckets": "uq_s3_account_bucket",
            "rds_resources": "uq_rds_account_instance",
            "ec2_resources": "uq_ec2_account_instance",
        }
        fk_idx_map = {
            "ebs_volumes": "ix_ebs_volumes_aws_account_db_id",
            "lambda_resources": "ix_lambda_resources_aws_account_db_id",
            "s3_buckets": "ix_s3_buckets_aws_account_db_id",
            "rds_resources": "ix_rds_resources_aws_account_db_id",
            "ec2_resources": "ix_ec2_resources_aws_account_db_id",
        }
        op.drop_index(uq_map[table], table_name=table)
        op.drop_index(fk_idx_map[table], table_name=table)
        op.drop_table(table)
