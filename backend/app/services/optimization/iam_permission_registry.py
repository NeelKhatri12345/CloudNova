"""
IAM Permission Registry for CloudNova optimization rules.

Maps each rule_id to:
  - required_read_permissions: IAM actions needed to discover/evaluate the finding
  - required_mutation_permissions: IAM actions needed for AWS API execution (if supported)
  - remediation_supported: whether CloudNova has an executor for this rule
  - remediation_action: human-readable description of the action

This registry is the single source of truth for IAM metadata.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class RuleIAMMetadata:
    """IAM and execution metadata for one optimization rule."""

    rule_id: str
    service: str
    display_name: str
    description: str
    required_read_permissions: List[str] = field(default_factory=list)
    required_mutation_permissions: List[str] = field(default_factory=list)
    remediation_supported: bool = False
    remediation_action: Optional[str] = None


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_REGISTRY: Dict[str, RuleIAMMetadata] = {
    # ── EC2 ──────────────────────────────────────────────────────────────
    "ec2_idle_underutilized": RuleIAMMetadata(
        rule_id="ec2_idle_underutilized",
        service="ec2",
        display_name="Underutilized EC2 Instance",
        description="Running EC2 instance with persistently low CPU utilization.",
        required_read_permissions=[
            "ec2:DescribeInstances",
            "cloudwatch:GetMetricStatistics",
        ],
        required_mutation_permissions=["ec2:StopInstances"],
        remediation_supported=True,
        remediation_action="Stop the EC2 instance (ec2:StopInstances)",
    ),
    "ec2_stopped_with_ebs": RuleIAMMetadata(
        rule_id="ec2_stopped_with_ebs",
        service="ec2",
        display_name="Stopped EC2 with Attached EBS",
        description=(
            "Stopped EC2 instance with EBS volumes still attached "
            "and incurring storage costs."
        ),
        required_read_permissions=["ec2:DescribeInstances", "ec2:DescribeVolumes"],
        required_mutation_permissions=[],
        remediation_supported=False,
        remediation_action=None,
    ),
    # ── EBS ──────────────────────────────────────────────────────────────
    "ebs_unattached": RuleIAMMetadata(
        rule_id="ebs_unattached",
        service="ebs",
        display_name="Unattached EBS Volume",
        description="EBS volume not attached to any EC2 instance.",
        required_read_permissions=["ec2:DescribeVolumes"],
        required_mutation_permissions=["ec2:CreateSnapshot", "ec2:DeleteVolume"],
        remediation_supported=True,
        remediation_action="Create snapshot then delete the unattached volume",
    ),
    "ebs_gp2_to_gp3": RuleIAMMetadata(
        rule_id="ebs_gp2_to_gp3",
        service="ebs",
        display_name="EBS gp2 → gp3 Upgrade",
        description=(
            "EBS gp2 volume that can be upgraded to gp3 for lower cost "
            "and higher performance."
        ),
        required_read_permissions=["ec2:DescribeVolumes"],
        required_mutation_permissions=["ec2:ModifyVolume"],
        remediation_supported=True,
        remediation_action="Modify volume type from gp2 to gp3 (ec2:ModifyVolume)",
    ),
    "ebs_old_snapshot": RuleIAMMetadata(
        rule_id="ebs_old_snapshot",
        service="ebs",
        display_name="Old EBS Snapshot",
        description="User-owned EBS snapshot older than the configured threshold.",
        required_read_permissions=["ec2:DescribeSnapshots"],
        required_mutation_permissions=["ec2:DeleteSnapshot"],
        remediation_supported=False,
        remediation_action=None,
    ),
    # ── S3 ───────────────────────────────────────────────────────────────
    "s3_lifecycle_opportunity": RuleIAMMetadata(
        rule_id="s3_lifecycle_opportunity",
        service="s3",
        display_name="S3 Missing Lifecycle Policy",
        description="S3 bucket without a lifecycle policy to transition or expire objects.",
        required_read_permissions=[
            "s3:ListAllMyBuckets",
            "s3:GetLifecycleConfiguration",
        ],
        required_mutation_permissions=["s3:PutLifecycleConfiguration"],
        remediation_supported=True,
        remediation_action="Apply a default lifecycle configuration (s3:PutLifecycleConfiguration)",
    ),
    # ── RDS / Aurora ─────────────────────────────────────────────────────
    "rds_idle": RuleIAMMetadata(
        rule_id="rds_idle",
        service="rds",
        display_name="Idle RDS Instance",
        description="RDS instance with near-zero CPU and connections over the observation window.",
        required_read_permissions=[
            "rds:DescribeDBInstances",
            "cloudwatch:GetMetricStatistics",
        ],
        required_mutation_permissions=["rds:StopDBInstance"],
        remediation_supported=False,
        remediation_action=None,
    ),
    "aurora_idle": RuleIAMMetadata(
        rule_id="aurora_idle",
        service="rds",
        display_name="Idle Aurora Cluster",
        description="Aurora cluster with near-zero CPU and connections.",
        required_read_permissions=[
            "rds:DescribeDBClusters",
            "cloudwatch:GetMetricStatistics",
        ],
        required_mutation_permissions=[],
        remediation_supported=False,
        remediation_action=None,
    ),
    # ── Lambda ───────────────────────────────────────────────────────────
    "lambda_low_invocation_rate": RuleIAMMetadata(
        rule_id="lambda_low_invocation_rate",
        service="lambda",
        display_name="Lambda Low Invocation Rate",
        description="Lambda function rarely invoked over the observation window.",
        required_read_permissions=[
            "lambda:ListFunctions",
            "cloudwatch:GetMetricStatistics",
        ],
        required_mutation_permissions=[],
        remediation_supported=False,
        remediation_action=None,
    ),
    "lambda_memory_rightsizing": RuleIAMMetadata(
        rule_id="lambda_memory_rightsizing",
        service="lambda",
        display_name="Lambda Memory Right-Sizing Opportunity",
        description=(
            "Lambda function with high memory allocation and very short "
            "execution duration."
        ),
        required_read_permissions=[
            "lambda:ListFunctions",
            "lambda:GetFunctionConfiguration",
            "cloudwatch:GetMetricStatistics",
        ],
        required_mutation_permissions=["lambda:UpdateFunctionConfiguration"],
        remediation_supported=False,
        remediation_action=None,
    ),
    # ── DynamoDB ─────────────────────────────────────────────────────────
    "dynamodb_overprovisioned_capacity": RuleIAMMetadata(
        rule_id="dynamodb_overprovisioned_capacity",
        service="dynamodb",
        display_name="DynamoDB Over-Provisioned Capacity",
        description="DynamoDB PROVISIONED table with capacity significantly above consumed.",
        required_read_permissions=[
            "dynamodb:ListTables",
            "dynamodb:DescribeTable",
            "cloudwatch:GetMetricStatistics",
        ],
        required_mutation_permissions=["dynamodb:UpdateTable"],
        remediation_supported=False,
        remediation_action=None,
    ),
    # ── Networking ───────────────────────────────────────────────────────
    "elastic_ip_unassociated": RuleIAMMetadata(
        rule_id="elastic_ip_unassociated",
        service="networking",
        display_name="Unassociated Elastic IP",
        description=(
            "Elastic IP allocated but not associated with any instance "
            "or network interface."
        ),
        required_read_permissions=["ec2:DescribeAddresses"],
        required_mutation_permissions=["ec2:ReleaseAddress"],
        remediation_supported=True,
        remediation_action="Release the unassociated Elastic IP (ec2:ReleaseAddress)",
    ),
    "nat_gateway_low_utilization": RuleIAMMetadata(
        rule_id="nat_gateway_low_utilization",
        service="networking",
        display_name="NAT Gateway Cost Review",
        description="NAT Gateway incurring fixed hourly cost; utilization review recommended.",
        required_read_permissions=[
            "ec2:DescribeNatGateways",
            # Future enhancement: add cloudwatch:GetMetricStatistics for BytesInFromSource /
            # BytesOutToDestination metrics to provide stronger utilization evidence.
        ],
        required_mutation_permissions=[],
        remediation_supported=False,
        remediation_action=None,
    ),
    "elb_low_utilization": RuleIAMMetadata(
        rule_id="elb_low_utilization",
        service="networking",
        display_name="Load Balancer Utilization Review",
        description="Load balancer active with potentially low traffic.",
        required_read_permissions=[
            "elasticloadbalancing:DescribeLoadBalancers",
            "elasticloadbalancing:DescribeTargetGroups",
            # Future enhancement: add cloudwatch:GetMetricStatistics for RequestCount /
            # ProcessedBytes metrics to provide stronger utilization evidence.
        ],
        required_mutation_permissions=[],
        remediation_supported=False,
        remediation_action=None,
    ),
    # ── ECR ──────────────────────────────────────────────────────────────
    "ecr_old_untagged_images": RuleIAMMetadata(
        rule_id="ecr_old_untagged_images",
        service="ecr",
        display_name="ECR Old Untagged Images",
        description="ECR repository with old untagged images consuming storage.",
        required_read_permissions=[
            "ecr:DescribeRepositories",
            "ecr:ListImages",
            "ecr:DescribeImages",
        ],
        required_mutation_permissions=["ecr:BatchDeleteImage"],
        remediation_supported=False,
        remediation_action=None,
    ),
    # ── CloudWatch Logs ──────────────────────────────────────────────────
    "cloudwatch_log_retention_not_set": RuleIAMMetadata(
        rule_id="cloudwatch_log_retention_not_set",
        service="cloudwatch",
        display_name="CloudWatch Log Group — No Retention Policy",
        description=(
            "Log group with no retention policy (Never Expire), "
            "accumulating logs indefinitely."
        ),
        required_read_permissions=["logs:DescribeLogGroups", "logs:ListTagsLogGroup"],
        required_mutation_permissions=["logs:PutRetentionPolicy"],
        remediation_supported=True,
        remediation_action="Set a retention policy on the log group (logs:PutRetentionPolicy)",
    ),
    "cloudwatch_log_retention_excessive": RuleIAMMetadata(
        rule_id="cloudwatch_log_retention_excessive",
        service="cloudwatch",
        display_name="CloudWatch Log Group — Excessive Retention",
        description=(
            "Log group with a very long retention period that may exceed "
            "operational needs."
        ),
        required_read_permissions=["logs:DescribeLogGroups", "logs:ListTagsLogGroup"],
        required_mutation_permissions=["logs:PutRetentionPolicy"],
        remediation_supported=False,
        remediation_action=None,
    ),
    # ── OpenSearch ───────────────────────────────────────────────────────
    "opensearch_low_utilization": RuleIAMMetadata(
        rule_id="opensearch_low_utilization",
        service="opensearch",
        display_name="OpenSearch Domain Utilization Review",
        description=(
            "OpenSearch domain with multi-node configuration; "
            "utilization review recommended."
        ),
        required_read_permissions=[
            "es:ListDomainNames",
            "es:DescribeDomains",
            "es:ListTags",
            # Future enhancement: add cloudwatch:GetMetricStatistics for CPUUtilization /
            # JVMMemoryPressure / SearchRate to provide stronger utilization evidence.
        ],
        required_mutation_permissions=[],
        remediation_supported=False,
        remediation_action=None,
    ),
}


def get_rule_iam_metadata(rule_id: str) -> Optional[RuleIAMMetadata]:
    """Return IAM metadata for a rule, or None if not registered."""
    return _REGISTRY.get(rule_id)


def get_all_rules() -> List[RuleIAMMetadata]:
    """Return all registered rules ordered by service then rule_id."""
    return sorted(_REGISTRY.values(), key=lambda r: (r.service, r.rule_id))


def is_remediation_supported(rule_id: str) -> bool:
    """Return True if this rule has an implemented executor."""
    meta = _REGISTRY.get(rule_id)
    return meta.remediation_supported if meta else False


def get_required_permissions(rule_id: str) -> List[str]:
    """Return required mutation IAM permissions for a rule."""
    meta = _REGISTRY.get(rule_id)
    return list(meta.required_mutation_permissions) if meta else []


def get_capability_matrix() -> List[Dict]:
    """Return the full capability matrix for the API/frontend."""
    result = []
    for rule in get_all_rules():
        result.append(
            {
                "rule_id": rule.rule_id,
                "service": rule.service,
                "display_name": rule.display_name,
                "description": rule.description,
                "remediation_supported": rule.remediation_supported,
                "remediation_action": rule.remediation_action,
                "required_read_permissions": rule.required_read_permissions,
                "required_mutation_permissions": rule.required_mutation_permissions,
            }
        )
    return result
