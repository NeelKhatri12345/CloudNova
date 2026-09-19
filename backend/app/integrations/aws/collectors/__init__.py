"""
AWS inventory resource collectors.

ALL_COLLECTORS    – every collector (regional + global)
REGIONAL_COLLECTORS – run once per enabled AWS region
GLOBAL_COLLECTORS   – run once per sync (global AWS services: S3, CloudFront, Route53)
"""
from app.integrations.aws.collectors.base import BaseCollector

# ── Compute ──────────────────────────────────────────────────────────────────
from app.integrations.aws.collectors.ec2 import EC2Collector
from app.integrations.aws.collectors.ebs import EBSCollector

# ── Database ─────────────────────────────────────────────────────────────────
from app.integrations.aws.collectors.rds import RDSCollector
from app.integrations.aws.collectors.rds_cluster import RDSClusterCollector
from app.integrations.aws.collectors.elasticache import ElastiCacheClusterCollector
from app.integrations.aws.collectors.dynamodb import DynamoDBCollector

# ── Serverless / Containers ───────────────────────────────────────────────────
from app.integrations.aws.collectors.lambda_fn import LambdaCollector
from app.integrations.aws.collectors.ecs import ECSClusterCollector, ECSServiceCollector
from app.integrations.aws.collectors.eks import EKSClusterCollector

# ── Messaging / Streaming ─────────────────────────────────────────────────────
from app.integrations.aws.collectors.sns import SNSTopicCollector
from app.integrations.aws.collectors.sqs import SQSQueueCollector

# ── Networking ────────────────────────────────────────────────────────────────
from app.integrations.aws.collectors.vpc import (
    VPCCollector,
    SubnetCollector,
    SecurityGroupCollector,
)
from app.integrations.aws.collectors.networking import (
    ElasticIPCollector,
    NatGatewayCollector,
    LoadBalancerCollector,
)

# ── Storage ───────────────────────────────────────────────────────────────────
from app.integrations.aws.collectors.s3 import S3Collector
from app.integrations.aws.collectors.ebs_snapshot import EBSSnapshotCollector

# ── Container Registry ────────────────────────────────────────────────────────
from app.integrations.aws.collectors.ecr import ECRCollector

# ── Observability ─────────────────────────────────────────────────────────────
from app.integrations.aws.collectors.cloudwatch_log_groups import CloudWatchLogGroupCollector

# ── Search / Analytics ────────────────────────────────────────────────────────
from app.integrations.aws.collectors.opensearch import OpenSearchCollector

# ── CDN / DNS (global) ────────────────────────────────────────────────────────
from app.integrations.aws.collectors.cloudfront import CloudFrontCollector
from app.integrations.aws.collectors.route53 import Route53Collector

# ── Security / Compliance ─────────────────────────────────────────────────────
from app.integrations.aws.collectors.secretsmanager import SecretsManagerCollector
from app.integrations.aws.collectors.acm import ACMCollector
from app.integrations.aws.collectors.kms import KMSCollector

# ---------------------------------------------------------------------------
# Global collectors — run once per sync (account-wide, not per region)
# ---------------------------------------------------------------------------
GLOBAL_COLLECTORS = [
    S3Collector,          # s3:ListBuckets is global
    CloudFrontCollector,  # CloudFront is a global service
    Route53Collector,     # Route53 is a global service
]

# ---------------------------------------------------------------------------
# Regional collectors — run once per enabled AWS region
# ---------------------------------------------------------------------------
REGIONAL_COLLECTORS = [
    # Compute
    EC2Collector,
    EBSCollector,
    # Database
    RDSCollector,
    RDSClusterCollector,
    ElastiCacheClusterCollector,
    DynamoDBCollector,
    # Serverless / Containers
    LambdaCollector,
    ECSClusterCollector,
    ECSServiceCollector,
    EKSClusterCollector,
    # Messaging
    SNSTopicCollector,
    SQSQueueCollector,
    # Networking
    VPCCollector,
    SubnetCollector,
    SecurityGroupCollector,
    ElasticIPCollector,
    NatGatewayCollector,
    LoadBalancerCollector,
    # Security / Compliance
    SecretsManagerCollector,
    ACMCollector,
    KMSCollector,
    # Storage (snapshots)
    EBSSnapshotCollector,
    # Container Registry
    ECRCollector,
    # Observability
    CloudWatchLogGroupCollector,
    # Search / Analytics
    OpenSearchCollector,
]

ALL_COLLECTORS = GLOBAL_COLLECTORS + REGIONAL_COLLECTORS

__all__ = [
    "BaseCollector",
    # Compute
    "EC2Collector",
    "EBSCollector",
    # Database
    "RDSCollector",
    "RDSClusterCollector",
    "ElastiCacheClusterCollector",
    "DynamoDBCollector",
    # Serverless / Containers
    "LambdaCollector",
    "ECSClusterCollector",
    "ECSServiceCollector",
    "EKSClusterCollector",
    # Messaging
    "SNSTopicCollector",
    "SQSQueueCollector",
    # Networking
    "VPCCollector",
    "SubnetCollector",
    "SecurityGroupCollector",
    "ElasticIPCollector",
    "NatGatewayCollector",
    "LoadBalancerCollector",
    # Storage
    "S3Collector",
    # CDN / DNS
    "CloudFrontCollector",
    "Route53Collector",
    # Security / Compliance
    "SecretsManagerCollector",
    "ACMCollector",
    "KMSCollector",
    # New collectors
    "EBSSnapshotCollector",
    "ECRCollector",
    "CloudWatchLogGroupCollector",
    "OpenSearchCollector",
    # Lists
    "ALL_COLLECTORS",
    "GLOBAL_COLLECTORS",
    "REGIONAL_COLLECTORS",
]
