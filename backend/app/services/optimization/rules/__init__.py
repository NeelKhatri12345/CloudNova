"""Optimization rule analyzers."""

# ── EC2 ──────────────────────────────────────────────────────────────────────
from app.services.optimization.rules.ec2_idle import Ec2IdleRule
from app.services.optimization.rules.ec2_stopped_ebs import Ec2StoppedWithEbsRule

# ── EBS ──────────────────────────────────────────────────────────────────────
from app.services.optimization.rules.ebs_gp2_to_gp3 import EbsGp2ToGp3Rule
from app.services.optimization.rules.ebs_unattached import EbsUnattachedRule
from app.services.optimization.rules.ebs_old_snapshot import EBSOldSnapshotRule

# ── S3 ───────────────────────────────────────────────────────────────────────
from app.services.optimization.rules.s3_lifecycle import S3LifecycleRule

# ── RDS / Aurora ─────────────────────────────────────────────────────────────
from app.services.optimization.rules.rds_idle import RdsIdleRule
from app.services.optimization.rules.aurora_idle import AuroraIdleRule

# ── Lambda ───────────────────────────────────────────────────────────────────
from app.services.optimization.rules.lambda_utilization import (
    LambdaLowInvocationRule,
    LambdaMemoryRightsizingRule,
)

# ── DynamoDB ─────────────────────────────────────────────────────────────────
from app.services.optimization.rules.dynamodb_overprovisioned import (
    DynamoDBOverprovisionedRule,
)

# ── Networking ───────────────────────────────────────────────────────────────
from app.services.optimization.rules.eip_unassociated import EIPUnassociatedRule
from app.services.optimization.rules.nat_low_utilization import NatLowUtilizationRule
from app.services.optimization.rules.elb_low_utilization import ELBLowUtilizationRule

# ── ECR ──────────────────────────────────────────────────────────────────────
from app.services.optimization.rules.ecr_old_images import ECROldImagesRule

# ── CloudWatch Logs ──────────────────────────────────────────────────────────
from app.services.optimization.rules.cloudwatch_log_retention import (
    CloudWatchLogRetentionNotSetRule,
    CloudWatchLogRetentionExcessiveRule,
)

# ── OpenSearch ───────────────────────────────────────────────────────────────
from app.services.optimization.rules.opensearch_low_utilization import (
    OpenSearchLowUtilizationRule,
)

__all__ = [
    # EC2
    "Ec2IdleRule",
    "Ec2StoppedWithEbsRule",
    # EBS
    "EbsUnattachedRule",
    "EbsGp2ToGp3Rule",
    "EBSOldSnapshotRule",
    # S3
    "S3LifecycleRule",
    # RDS / Aurora
    "RdsIdleRule",
    "AuroraIdleRule",
    # Lambda
    "LambdaLowInvocationRule",
    "LambdaMemoryRightsizingRule",
    # DynamoDB
    "DynamoDBOverprovisionedRule",
    # Networking
    "EIPUnassociatedRule",
    "NatLowUtilizationRule",
    "ELBLowUtilizationRule",
    # ECR
    "ECROldImagesRule",
    # CloudWatch Logs
    "CloudWatchLogRetentionNotSetRule",
    "CloudWatchLogRetentionExcessiveRule",
    # OpenSearch
    "OpenSearchLowUtilizationRule",
]
