"""
Maps AWS Cost Explorer service names and regions to CloudNova inventory dimensions.

Cost Explorer exposes SERVICE × REGION granularity only.  This module provides
the normalization layer needed to join CE rows with ``CloudResource`` records
without falsely claiming resource-level billing data.
"""
from __future__ import annotations

from typing import Dict, FrozenSet, List, Optional, Tuple

# Inventory services whose CE rows commonly carry an empty / global region.
GLOBAL_INVENTORY_SERVICES: FrozenSet[str] = frozenset({"cloudfront", "route53", "s3"})

# CE service_name → inventory service (semantic short name used in cloud_resources)
CE_SERVICE_TO_INVENTORY: Dict[str, str] = {
    "Amazon Elastic Compute Cloud - Compute": "ec2",
    "Amazon EC2": "ec2",
    "Amazon Elastic Block Store": "ebs",
    "Amazon EC2 - Other": "ebs",
    "EC2 - Other": "ebs",
    "EC2-Other": "ebs",
    "Amazon Simple Storage Service": "s3",
    "Amazon S3": "s3",
    "AWS Lambda": "lambda",
    "Amazon Relational Database Service": "rds",
    "Amazon DynamoDB": "dynamodb",
    "Amazon ElastiCache": "elasticache",
    "Amazon CloudFront": "cloudfront",
    "Amazon Route 53": "route53",
    "Amazon Elastic Load Balancing": "networking",
    "Elastic Load Balancing": "networking",
    "Amazon Virtual Private Cloud": "networking",
    "Amazon Elastic Container Service": "ecs",
    "Amazon Elastic Kubernetes Service": "eks",
    "Amazon Simple Notification Service": "sns",
    "Amazon Simple Queue Service": "sqs",
    "Amazon Kinesis": "kinesis",
    "AWS Secrets Manager": "secretsmanager",
    "AWS Key Management Service": "kms",
    # ECR
    "Amazon Elastic Container Registry": "ecr",
    "Amazon ECR": "ecr",
    # OpenSearch
    "Amazon OpenSearch Service": "opensearch",
    "Amazon Elasticsearch Service": "opensearch",
    "Amazon ES": "opensearch",
    # CloudWatch
    "Amazon CloudWatch": "cloudwatch",
    "AmazonCloudWatch": "cloudwatch",
}

# Fallback substring rules evaluated when no exact CE name match exists.
_CE_SUBSTRING_RULES: Tuple[Tuple[str, str], ...] = (
    ("elastic compute cloud", "ec2"),
    ("simple storage service", "s3"),
    ("relational database service", "rds"),
    ("elastic load balancing", "networking"),
    ("route 53", "route53"),
    ("cloudfront", "cloudfront"),
    ("lambda", "lambda"),
    ("dynamodb", "dynamodb"),
    ("elasticache", "elasticache"),
    ("elastic block store", "ebs"),
    ("ec2 - other", "ebs"),
    ("ec2-other", "ebs"),
    ("elastic kubernetes service", "eks"),
    ("elastic container service", "ecs"),
    ("simple notification service", "sns"),
    ("simple queue service", "sqs"),
    ("kinesis", "kinesis"),
    ("secrets manager", "secretsmanager"),
    ("key management service", "kms"),
    ("elastic container registry", "ecr"),
    ("opensearch", "opensearch"),
    ("elasticsearch", "opensearch"),
    ("cloudwatch", "cloudwatch"),
)


def map_ce_service_to_inventory(ce_service_name: str) -> Optional[str]:
    """Return the inventory ``service`` label for a CE ``service_name``, if known."""
    if ce_service_name in CE_SERVICE_TO_INVENTORY:
        return CE_SERVICE_TO_INVENTORY[ce_service_name]

    lowered = ce_service_name.lower()
    for needle, inventory_service in _CE_SUBSTRING_RULES:
        if needle in lowered:
            return inventory_service
    return None


def normalize_ce_region(ce_region: str, inventory_service: str) -> str:
    """Normalize a CE region string to an inventory region key."""
    if ce_region in ("", "NoRegion", "global"):
        if inventory_service in GLOBAL_INVENTORY_SERVICES:
            return "global"
        return ce_region or ""
    return ce_region


def normalize_inventory_region(region: str) -> str:
    """Normalize an inventory region for correlation matching."""
    if region in ("", "NoRegion"):
        return "global"
    return region


def regions_match(ce_region: str, inventory_region: str, inventory_service: str) -> bool:
    """Return True when a CE region aligns with an inventory resource region."""
    inv_norm = normalize_inventory_region(inventory_region)
    ce_norm = normalize_ce_region(ce_region, inventory_service)

    if inventory_service in GLOBAL_INVENTORY_SERVICES:
        if ce_norm in ("", "global"):
            return True
        return inv_norm == ce_norm or inv_norm == "global"

    if inv_norm == "global":
        return ce_norm in ("", "global")

    return ce_norm == inv_norm


def correlation_bucket_key(inventory_service: str, inventory_region: str) -> Tuple[str, str]:
    """Build the canonical (service, region) bucket key for inventory resources."""
    return inventory_service, normalize_inventory_region(inventory_region)


def cost_bucket_key(inventory_service: str, ce_region: str) -> Tuple[str, str]:
    """Build the canonical (service, region) bucket key for aggregated CE cost."""
    return inventory_service, normalize_ce_region(ce_region, inventory_service)
