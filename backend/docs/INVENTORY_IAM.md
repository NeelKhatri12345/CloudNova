# CloudNova Inventory IAM Permissions

The cross-account IAM role connected in CloudNova must allow CloudNova to **assume the role** and **read inventory metadata** across AWS regions. Inventory sync fails visibly (with permission errors in the sync summary) when required actions are missing — it does not silently succeed with zero resources for a service that returned `AccessDenied`.

## Trust policy (example)

CloudNova's AWS principal must be allowed to call `sts:AssumeRole` on the customer role. Use an `ExternalId` condition in production.

## Minimum inventory read policy

Attach a policy like the following to the **customer account role** referenced by `role_arn`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "CloudNovaConnectionValidation",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "iam:ListAccountAliases"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaRegionDiscovery",
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeRegions"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaComputeInventory",
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeInstances",
        "ec2:DescribeVolumes"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaDatabaseInventory",
      "Effect": "Allow",
      "Action": [
        "rds:DescribeDBInstances",
        "rds:DescribeDBClusters",
        "elasticache:DescribeReplicationGroups",
        "elasticache:DescribeCacheClusters",
        "dynamodb:ListTables",
        "dynamodb:DescribeTable"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaServerlessContainerInventory",
      "Effect": "Allow",
      "Action": [
        "lambda:ListFunctions",
        "ecs:ListClusters",
        "ecs:DescribeClusters",
        "ecs:ListServices",
        "ecs:DescribeServices",
        "eks:ListClusters",
        "eks:DescribeCluster"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaMessagingInventory",
      "Effect": "Allow",
      "Action": [
        "sns:ListTopics",
        "sns:GetTopicAttributes",
        "sqs:ListQueues",
        "sqs:GetQueueAttributes"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaNetworkingInventory",
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeVpcs",
        "ec2:DescribeSubnets",
        "ec2:DescribeSecurityGroups",
        "ec2:DescribeAddresses",
        "ec2:DescribeNatGateways",
        "elasticloadbalancing:DescribeLoadBalancers",
        "elasticloadbalancing:DescribeTags"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaStorageInventory",
      "Effect": "Allow",
      "Action": [
        "s3:ListAllMyBuckets",
        "s3:GetBucketLocation"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaCDNDNSInventory",
      "Effect": "Allow",
      "Action": [
        "cloudfront:ListDistributions",
        "route53:ListHostedZones"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaSecurityInventory",
      "Effect": "Allow",
      "Action": [
        "secretsmanager:ListSecrets",
        "acm:ListCertificates",
        "kms:ListKeys",
        "kms:DescribeKey",
        "kms:GetKeyRotationStatus"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaCostExplorer",
      "Effect": "Allow",
      "Action": [
        "ce:GetCostAndUsage"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaCloudWatchMetrics",
      "Effect": "Allow",
      "Action": [
        "cloudwatch:GetMetricStatistics"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudNovaTagsOptional",
      "Effect": "Allow",
      "Action": [
        "lambda:ListTags",
        "s3:GetBucketTagging",
        "s3:GetLifecycleConfiguration",
        "rds:ListTagsForResource",
        "ec2:DescribeTags",
        "elasticache:ListTagsForResource",
        "dynamodb:ListTagsOfResource",
        "ecs:ListTagsForResource",
        "sns:ListTagsForResource",
        "sqs:ListQueueTags",
        "cloudfront:ListTagsForResource",
        "route53:ListTagsForResource",
        "secretsmanager:ListSecretVersionIds",
        "acm:ListTagsForCertificate",
        "kms:ListResourceTags",
        "elasticloadbalancing:DescribeTags"
      ],
      "Resource": "*"
    }
  ]
}
```

## Action → collector mapping

| IAM action | Collector | Required / Optional |
|------------|-----------|---------------------|
| `ec2:DescribeRegions` | Region discovery | **Required** |
| `ec2:DescribeInstances` | EC2Collector | **Required** |
| `ec2:DescribeVolumes` | EBSCollector | **Required** |
| `rds:DescribeDBInstances` | RDSCollector | **Required** |
| `rds:DescribeDBClusters` | RDSClusterCollector (Aurora) | **Required** |
| `elasticache:DescribeReplicationGroups` | ElastiCacheClusterCollector (Redis) | **Required** |
| `elasticache:DescribeCacheClusters` | ElastiCacheClusterCollector (Memcached) | **Required** |
| `dynamodb:ListTables` | DynamoDBCollector | **Required** |
| `dynamodb:DescribeTable` | DynamoDBCollector | **Required** |
| `lambda:ListFunctions` | LambdaCollector | **Required** |
| `ecs:ListClusters` + `ecs:DescribeClusters` | ECSClusterCollector | **Required** |
| `ecs:ListServices` + `ecs:DescribeServices` | ECSServiceCollector | **Required** |
| `eks:ListClusters` + `eks:DescribeCluster` | EKSClusterCollector | **Required** |
| `sns:ListTopics` + `sns:GetTopicAttributes` | SNSTopicCollector | **Required** |
| `sqs:ListQueues` + `sqs:GetQueueAttributes` | SQSQueueCollector | **Required** |
| `ec2:DescribeVpcs` | VPCCollector | **Required** |
| `ec2:DescribeSubnets` | SubnetCollector | **Required** |
| `ec2:DescribeSecurityGroups` | SecurityGroupCollector | **Required** |
| `ec2:DescribeAddresses` | ElasticIPCollector | **Required** |
| `ec2:DescribeNatGateways` | NatGatewayCollector | **Required** |
| `elasticloadbalancing:DescribeLoadBalancers` | LoadBalancerCollector (ALB/NLB) | **Required** |
| `s3:ListAllMyBuckets` | S3Collector | **Required** |
| `s3:GetBucketLocation` | S3Collector | **Required** |
| `cloudfront:ListDistributions` | CloudFrontCollector | **Required** |
| `route53:ListHostedZones` | Route53Collector | **Required** |
| `secretsmanager:ListSecrets` | SecretsManagerCollector | **Required** |
| `acm:ListCertificates` | ACMCollector | **Required** |
| `kms:ListKeys` + `kms:DescribeKey` | KMSCollector | **Required** |
| `kms:GetKeyRotationStatus` | KMSCollector | **Required** |
| `ce:GetCostAndUsage` | CostExplorerService / CostExplorerCollector | **Required** (cost sync & Cost Analysis) |
| `cloudwatch:GetMetricStatistics` | EC2 / RDS / Aurora / Lambda / EBS CloudWatch metrics (`CloudWatchIntegration`) | **Required** (instance, database, function & volume metrics) |
| `lambda:ListTags` | LambdaCollector | Optional (tags) |
| `s3:GetBucketTagging` | S3Collector | Optional (tags) |
| `s3:GetLifecycleConfiguration` | S3Collector | Optional (lifecycle metadata; without it buckets still sync with `lifecycle_metadata_status: unavailable`) |
| `rds:ListTagsForResource` | RDS collectors | Optional (tags) |
| `elasticache:ListTagsForResource` | ElastiCacheClusterCollector | Optional (tags) |
| `dynamodb:ListTagsOfResource` | DynamoDBCollector | Optional (tags) |
| `sns:ListTagsForResource` | SNSTopicCollector | Optional (tags) |
| `sqs:ListQueueTags` | SQSQueueCollector | Optional (tags) |
| `cloudfront:ListTagsForResource` | CloudFrontCollector | Optional (tags) |
| `route53:ListTagsForResource` | Route53Collector | Optional (tags) |
| `acm:ListTagsForCertificate` | ACMCollector | Optional (tags) |
| `kms:ListResourceTags` | KMSCollector | Optional (tags) |
| `elasticloadbalancing:DescribeTags` | LoadBalancerCollector | Optional (tags) |

## Global vs Regional services

| Service | Scope | How handled |
|---------|-------|-------------|
| S3 | Global | Runs once; per-bucket region resolved via `GetBucketLocation` |
| CloudFront | Global | Runs once via `us-east-1` endpoint; resources stored with `region=global` |
| Route53 | Global | Runs once via `us-east-1` endpoint; resources stored with `region=global` |
| All others | Regional | Runs once per enabled region, concurrent (max 10 threads) |

## Error behavior

Missing permissions produce **explicit errors** in the sync summary `errors` list and backend logs. They do NOT silently produce zero resources. Each collector failure is isolated — a permission error for EKS does not block EC2 collection.

## Cost Explorer (separate from inventory)

Cost sync additionally requires:

- `ce:GetCostAndUsage`
- `ce:GetDimensionValues` (optional, for analytics helpers)

Cost Explorer is a **global** API endpoint (typically called via `us-east-1`); it is not the same as regional EC2/Lambda APIs.

## CloudWatch metrics (EC2, RDS, Aurora, Lambda, EBS)

Metrics use the **regional** CloudWatch endpoint in the same region as the resource (from inventory). Required permission:

- `cloudwatch:GetMetricStatistics`

| Resource type | CloudWatch namespace | Dimension |
|---------------|---------------------|-----------|
| EC2 instance (`ec2:instance`) | `AWS/EC2` | `InstanceId` |
| RDS DB instance (`rds:instance`) | `AWS/RDS` | `DBInstanceIdentifier` |
| Aurora/RDS cluster (`rds:cluster`) | `AWS/RDS` | `DBClusterIdentifier` |
| Lambda function (`lambda:function`) | `AWS/Lambda` | `FunctionName` |
| EBS volume (`ebs:volume`) | `AWS/EBS` | `VolumeId` |

Metrics with no datapoints in the requested window are returned as empty — CloudNova does **not** zero-fill missing metrics.

## Savings measurement (read-only)

Realized savings measurement compares **synced** `cost_records` baseline vs observation
windows after a verified execution. It reuses existing Cost Explorer data — no new AWS
permissions are required beyond cost sync (`ce:GetCostAndUsage`).

Important limitations:

- CE data is **service × region** granularity only — not per-resource billing.
- Allocated resource costs use equal-split `service_region_allocated` attribution.
- AWS billing data typically lags 24–48 hours; missing recent data is **not** treated as $0.
- S3 lifecycle optimizations are `not_applicable` for near-term realized savings.

Configurable settings (see `app/core/config.py`):

- `SAVINGS_BASELINE_DAYS` — pre-execution baseline window
- `SAVINGS_OBSERVATION_DAYS` — post-execution observation window
- `SAVINGS_MIN_OBSERVATION_DAYS` — minimum distinct days with CE data required
- `SAVINGS_CE_DELAY_DAYS` — buffer after execution before observation starts

## Terraform state read (read-only, optional)

CloudNova can index **sanitized** Terraform resource mappings from a customer-owned S3
state backend. This phase is read-only — CloudNova never writes, deletes, or locks
Terraform state.

Grant these permissions on the **state bucket** (and optionally a dedicated
cross-account `state_role_arn` if state lives outside the connected AWS account):

| IAM action | Purpose | Required / Optional |
|------------|---------|---------------------|
| `s3:GetObject` | Read Terraform state object | **Required** for S3 state indexing |
| `s3:ListBucket` | Validate bucket access (optional diagnostics) | Optional |

**Do not** grant `s3:PutObject`, `s3:DeleteObject`, or DynamoDB lock-table write
permissions to CloudNova for Terraform state.

If state is in a different AWS account, configure `state_role_arn` on the Terraform
binding and grant that role read-only access to the state bucket. CloudNova falls
back to the connected account `role_arn` when `state_role_arn` is not set.

CloudNova stores only non-sensitive mapping metadata (Terraform address, AWS resource
ID, resource type). Full state contents are never persisted or returned via API.

## Execution verification (read-only)

Post-execution verification confirms that approved mutations reached their intended
final AWS state. These read APIs are used **after** mutation; they do not modify
resources.

| IAM action | Used by | Required / Optional |
|------------|---------|---------------------|
| `ec2:DescribeInstances` | EC2 idle verification | **Required** (also used by inventory) |
| `ec2:DescribeVolumes` | EBS gp2→gp3 verification | **Required** (also used by inventory) |
| `ec2:DescribeVolumesModifications` | EBS gp2→gp3 verification | **Required** for live gp2→gp3 executions |
| `ec2:DescribeSnapshots` | EBS unattached verification | **Required** for live unattached-volume executions |
| `s3:GetLifecycleConfiguration` | S3 lifecycle verification | Optional (same as inventory; without it verification reports access failure) |

Add these to the customer role policy when live execution (`ENABLE_AWS_MUTATIONS=true`)
is enabled. Verification failures transition the approval request to `failed` even when
the mutation API call succeeded.

## Troubleshooting

1. Re-run **Sync Inventory** and inspect the sync summary **errors** list.
2. If you see `<CollectorName> permission denied … <action>`, add the action to the customer role policy.
3. Check backend logs for `<Collector> list_X returned 0 Y(s) in <region>` — zero resources may mean no resources exist or an AccessDenied was silently absorbed by the tags-optional block.

## Least privilege

Do **not** attach `AdministratorAccess` to the CloudNova cross-account role. Grant only the actions listed above (plus Cost Explorer actions if cost sync is used).
