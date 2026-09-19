"""
Inventory resource schemas.
"""
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


# --------------------------------------------------------------------------
# Enums
# --------------------------------------------------------------------------
class ResourceType(str, Enum):
    # Compute
    EC2_INSTANCE = "ec2:instance"
    EBS_VOLUME = "ebs:volume"
    # Database
    RDS_INSTANCE = "rds:instance"
    RDS_CLUSTER = "rds:cluster"
    ELASTICACHE_CLUSTER = "elasticache:cluster"
    DYNAMODB_TABLE = "dynamodb:table"
    # Serverless / Containers
    LAMBDA_FUNCTION = "lambda:function"
    ECS_CLUSTER = "ecs:cluster"
    ECS_SERVICE = "ecs:service"
    EKS_CLUSTER = "eks:cluster"
    # Messaging / Streaming
    SNS_TOPIC = "sns:topic"
    SQS_QUEUE = "sqs:queue"
    KINESIS_STREAM = "kinesis:stream"
    # Networking
    VPC = "ec2:vpc"
    SUBNET = "ec2:subnet"
    SECURITY_GROUP = "ec2:security-group"
    ELASTIC_IP = "ec2:eip"
    NAT_GATEWAY = "ec2:nat-gateway"
    LOAD_BALANCER = "elbv2:load-balancer"
    # CDN / DNS
    CLOUDFRONT_DISTRIBUTION = "cloudfront:distribution"
    ROUTE53_HOSTED_ZONE = "route53:hosted-zone"
    # Security / Compliance
    SECRETS_MANAGER_SECRET = "secretsmanager:secret"
    ACM_CERTIFICATE = "acm:certificate"
    KMS_KEY = "kms:key"
    # Storage
    S3_BUCKET = "s3:bucket"
    EBS_SNAPSHOT = "ebs:snapshot"
    # Container Registry
    ECR_REPOSITORY = "ecr:repository"
    # Observability
    CLOUDWATCH_LOG_GROUP = "logs:log-group"
    # Search / Analytics
    OPENSEARCH_DOMAIN = "opensearch:domain"


# ---------------------------------------------------------------------------
# Classification lookup tables
#
# These are the single source of truth for how a resource_type.value maps to:
#   service          – human-readable service label used in the API + UI
#   resource_category – broad category for filtering / optimization tagging
#   billable          – whether the resource type can directly incur AWS charges
#
# IMPORTANT: Resources that use the EC2 API internally (VPC, Subnet, SG, EIP,
# NAT Gateway) must NOT inherit "ec2" as their service name.  The prefix of
# the resource_type string (e.g. "ec2:vpc") reflects the AWS API used, not the
# semantic service that owns the resource.
# ---------------------------------------------------------------------------

# Maps ResourceType.value → semantic service name (shown in UI / API response)
RESOURCE_TYPE_SERVICE_MAP: Dict[str, str] = {
    # Compute
    ResourceType.EC2_INSTANCE.value:            "ec2",
    ResourceType.EBS_VOLUME.value:              "ebs",
    # Database
    ResourceType.RDS_INSTANCE.value:            "rds",
    ResourceType.RDS_CLUSTER.value:             "rds",
    ResourceType.ELASTICACHE_CLUSTER.value:     "elasticache",
    ResourceType.DYNAMODB_TABLE.value:          "dynamodb",
    # Serverless / Containers
    ResourceType.LAMBDA_FUNCTION.value:         "lambda",
    ResourceType.ECS_CLUSTER.value:             "ecs",
    ResourceType.ECS_SERVICE.value:             "ecs",
    ResourceType.EKS_CLUSTER.value:             "eks",
    # Messaging / Streaming
    ResourceType.SNS_TOPIC.value:               "sns",
    ResourceType.SQS_QUEUE.value:               "sqs",
    ResourceType.KINESIS_STREAM.value:          "kinesis",
    # Networking — uses EC2 API internally but are NOT EC2 resources
    ResourceType.VPC.value:                     "vpc",
    ResourceType.SUBNET.value:                  "vpc",
    ResourceType.SECURITY_GROUP.value:          "security-group",
    ResourceType.ELASTIC_IP.value:              "networking",
    ResourceType.NAT_GATEWAY.value:             "networking",
    ResourceType.LOAD_BALANCER.value:           "networking",
    # Storage
    ResourceType.S3_BUCKET.value:               "s3",
    ResourceType.EBS_SNAPSHOT.value:            "ebs",
    # Container Registry
    ResourceType.ECR_REPOSITORY.value:          "ecr",
    # Observability
    ResourceType.CLOUDWATCH_LOG_GROUP.value:    "cloudwatch",
    # Search / Analytics
    ResourceType.OPENSEARCH_DOMAIN.value:       "opensearch",
    # CDN / DNS
    ResourceType.CLOUDFRONT_DISTRIBUTION.value: "cloudfront",
    ResourceType.ROUTE53_HOSTED_ZONE.value:     "route53",
    # Security / Compliance
    ResourceType.SECRETS_MANAGER_SECRET.value:  "secretsmanager",
    ResourceType.ACM_CERTIFICATE.value:         "acm",
    ResourceType.KMS_KEY.value:                 "kms",
}

# Maps ResourceType.value → broad resource category
RESOURCE_TYPE_CATEGORY_MAP: Dict[str, str] = {
    ResourceType.EC2_INSTANCE.value:            "compute",
    ResourceType.EBS_VOLUME.value:              "storage",
    ResourceType.RDS_INSTANCE.value:            "database",
    ResourceType.RDS_CLUSTER.value:             "database",
    ResourceType.ELASTICACHE_CLUSTER.value:     "database",
    ResourceType.DYNAMODB_TABLE.value:          "database",
    ResourceType.LAMBDA_FUNCTION.value:         "compute",
    ResourceType.ECS_CLUSTER.value:             "compute",
    ResourceType.ECS_SERVICE.value:             "compute",
    ResourceType.EKS_CLUSTER.value:             "compute",
    ResourceType.SNS_TOPIC.value:               "messaging",
    ResourceType.SQS_QUEUE.value:               "messaging",
    ResourceType.KINESIS_STREAM.value:          "messaging",
    ResourceType.VPC.value:                     "networking",
    ResourceType.SUBNET.value:                  "networking",
    ResourceType.SECURITY_GROUP.value:          "networking",
    ResourceType.ELASTIC_IP.value:              "networking",
    ResourceType.NAT_GATEWAY.value:             "networking",
    ResourceType.LOAD_BALANCER.value:           "networking",
    ResourceType.S3_BUCKET.value:               "storage",
    ResourceType.EBS_SNAPSHOT.value:            "storage",
    ResourceType.ECR_REPOSITORY.value:          "container",
    ResourceType.CLOUDWATCH_LOG_GROUP.value:    "observability",
    ResourceType.OPENSEARCH_DOMAIN.value:       "analytics",
    ResourceType.CLOUDFRONT_DISTRIBUTION.value: "cdn",
    ResourceType.ROUTE53_HOSTED_ZONE.value:     "dns",
    ResourceType.SECRETS_MANAGER_SECRET.value:  "security",
    ResourceType.ACM_CERTIFICATE.value:         "security",
    ResourceType.KMS_KEY.value:                 "security",
}

# Maps ResourceType.value → whether the resource type can directly incur cost
# Note: VPC, Subnet, SG are free AWS constructs.  Default instances of these
# are flagged is_default=True by their collectors, but both default and
# non-default ones are not directly billed by AWS.
RESOURCE_TYPE_BILLABLE_MAP: Dict[str, bool] = {
    ResourceType.EC2_INSTANCE.value:            True,
    ResourceType.EBS_VOLUME.value:              True,
    ResourceType.RDS_INSTANCE.value:            True,
    ResourceType.RDS_CLUSTER.value:             True,
    ResourceType.ELASTICACHE_CLUSTER.value:     True,
    ResourceType.DYNAMODB_TABLE.value:          True,
    ResourceType.LAMBDA_FUNCTION.value:         True,
    ResourceType.ECS_CLUSTER.value:             False,  # Fargate tasks are billed, not cluster
    ResourceType.ECS_SERVICE.value:             False,
    ResourceType.EKS_CLUSTER.value:             True,   # Control plane hourly charge
    ResourceType.SNS_TOPIC.value:               True,
    ResourceType.SQS_QUEUE.value:               True,
    ResourceType.KINESIS_STREAM.value:          True,
    ResourceType.VPC.value:                     False,  # VPCs are free
    ResourceType.SUBNET.value:                  False,  # Subnets are free
    ResourceType.SECURITY_GROUP.value:          False,  # SGs are free
    ResourceType.ELASTIC_IP.value:              True,   # Unassociated EIPs billed
    ResourceType.NAT_GATEWAY.value:             True,
    ResourceType.LOAD_BALANCER.value:           True,
    ResourceType.S3_BUCKET.value:               True,
    ResourceType.CLOUDFRONT_DISTRIBUTION.value: True,
    ResourceType.ROUTE53_HOSTED_ZONE.value:     True,
    ResourceType.SECRETS_MANAGER_SECRET.value:  True,
    ResourceType.ACM_CERTIFICATE.value:         False,  # Public certs are free
    ResourceType.KMS_KEY.value:                 True,
    ResourceType.EBS_SNAPSHOT.value:            True,
    ResourceType.ECR_REPOSITORY.value:          True,
    ResourceType.CLOUDWATCH_LOG_GROUP.value:    True,
    ResourceType.OPENSEARCH_DOMAIN.value:       True,
}


class InventoryResource(BaseModel):
    """Normalised representation of any AWS resource returned by a collector."""

    resource_id: str = Field(description="AWS resource identifier")
    resource_type: ResourceType = Field(description="Type of AWS resource")
    name: Optional[str] = Field(default=None, description="Human-readable name")
    region: str = Field(description="AWS region where the resource lives")
    status: Optional[str] = Field(default=None, description="Current resource status")
    arn: Optional[str] = Field(default=None, description="Full AWS ARN (if available)")
    tags: Dict[str, str] = Field(default_factory=dict, description="Resource tags")
    created_at: Optional[datetime] = Field(
        default=None,
        description="Resource creation time (UTC)",
    )
    extra: Dict[str, Any] = Field(
        default_factory=dict,
        description="Service-specific attributes stored as metadata",
    )


# --------------------------------------------------------------------------
# Persisted resource read schema (maps from CloudResource ORM model)
# --------------------------------------------------------------------------
class CloudResourceRead(BaseModel):
    """Persisted cloud resource returned by GET endpoints."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    aws_account_id: str = Field(description="12-digit AWS account ID")
    resource_id: str
    resource_type: str
    service: str = Field(description="Top-level AWS service name (e.g. ec2, s3)")
    region: str
    name: Optional[str] = None
    status: Optional[str] = None
    arn: Optional[str] = Field(default=None, description="Full AWS ARN")
    tags: Dict[str, Any] = Field(default_factory=dict)
    resource_metadata: Dict[str, Any] = Field(
        default_factory=dict,
        validation_alias="resource_metadata",
        serialization_alias="metadata",
        description="Service-specific attributes",
    )
    discovered_at: datetime
    updated_at: datetime


# Alias for backwards compatibility — existing API responses use InventoryItemRead
InventoryItemRead = CloudResourceRead


# --------------------------------------------------------------------------
# Collect (live scan — no persistence)
# --------------------------------------------------------------------------
class InventoryResponse(BaseModel):
    """Response for a full inventory scan of one AWS account."""

    aws_account_id: str
    region: str
    regions_scanned: int = Field(default=1)
    regions: List[str] = Field(default_factory=list)
    collected_at: datetime
    resources: List[InventoryResource] = Field(default_factory=list)
    total: int = Field(default=0)
    errors: List[str] = Field(
        default_factory=list,
        description="Non-fatal collector errors",
    )


# --------------------------------------------------------------------------
# POST /inventory/sync
# --------------------------------------------------------------------------
class InventorySyncRequest(BaseModel):
    """Request body for triggering an inventory sync."""

    account_id: int = Field(ge=1, description="Database ID of the AWS account to sync")
    resource_types: Optional[List[ResourceType]] = Field(
        default=None,
        description="Limit sync to these resource types (default: all)",
    )
    region: Optional[str] = Field(
        default=None,
        max_length=32,
        description="Override the account's default region",
    )


class ServiceSummary(BaseModel):
    """Per-service count returned inside the sync summary."""

    resource_type: str
    count: int


class InventorySyncResponse(BaseModel):
    """Summary returned after a sync completes."""

    aws_account_id: str
    region: str = Field(
        description="Account default/preferred region used for global collectors and region discovery.",
    )
    regions_scanned: int = Field(
        default=1,
        description="Number of AWS regions scanned by regional collectors.",
    )
    regions: List[str] = Field(
        default_factory=list,
        description="AWS regions scanned by regional collectors.",
    )
    synced_at: datetime
    total_resources: int
    created: int
    updated: int
    deleted: int
    by_service: List[ServiceSummary] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)


# --------------------------------------------------------------------------
# GET /inventory
# --------------------------------------------------------------------------
class ServiceGroup(BaseModel):
    """A group of resources belonging to one service type."""

    resource_type: str
    count: int
    resources: List[CloudResourceRead]


class GroupedInventoryResponse(BaseModel):
    """All discovered resources for the authenticated user, grouped by service."""

    total: int
    services: List[ServiceGroup] = Field(default_factory=list)
    hidden_default_count: int = Field(
        default=0,
        description="Number of default AWS resources hidden from the response when include_default=False",
    )

