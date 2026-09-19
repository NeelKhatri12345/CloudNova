# CloudNova IAM Setup Guide

This document explains how to configure AWS IAM so that CloudNova can discover
resources, collect cost data, and (optionally) execute approved optimisation
actions in a target AWS account.

---

## Table of Contents

1. [Architecture overview](#1-architecture-overview)
2. [Create CloudNovaAccessRole](#2-create-cloudnovaaccessrole)
3. [Configure the trust relationship](#3-configure-the-trust-relationship)
4. [Attach CloudNovaDiscovery](#4-attach-cloudnovadiscovery)
5. [Attach CloudNovaExecution (optional)](#5-attach-cloudnovaexecution-optional)
6. [Configure the role ARN in CloudNova](#6-configure-the-role-arn-in-cloudnova)
7. [How STS AssumeRole works](#7-how-sts-assumerole-works)
8. [How to verify permissions](#8-how-to-verify-permissions)
9. [Troubleshooting AccessDenied errors](#9-troubleshooting-accessdenied-errors)
10. [Permissions required per service](#10-permissions-required-per-service)
11. [Rule capability matrix](#11-rule-capability-matrix)

---

## 1. Architecture overview

```
┌─────────────────────────────────────────────────────────────┐
│  CloudNova Server (your account, or CloudNova's account)    │
│                                                             │
│  IAM identity (EC2 instance role / ECS task role / etc.)   │
│  ┌───────────────────────────────────────────────────────┐  │
│  │ Inline or managed policy containing:                  │  │
│  │   sts:AssumeRole → arn:aws:iam::<CUSTOMER>:role/...   │  │
│  └──────────────────────────────┬────────────────────────┘  │
└─────────────────────────────────│───────────────────────────┘
                                  │  STS AssumeRole
                                  ▼
┌─────────────────────────────────────────────────────────────┐
│  Customer AWS Account                                       │
│                                                             │
│  IAM Role: CloudNovaAccessRole                              │
│  ┌──────────────────────────────────────────────────────┐   │
│  │ Trust policy allows CloudNova server to assume role  │   │
│  │                                                      │   │
│  │ Attached managed policies:                           │   │
│  │   CloudNovaDiscovery   ← read-only, always required  │   │
│  │   CloudNovaExecution   ← mutations, opt-in only      │   │
│  └──────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

### Key principle

`sts:AssumeRole` **belongs to the calling identity** (CloudNova's server),
not to `CloudNovaAccessRole` itself.
`CloudNovaAccessRole` carries only the service permissions it needs
(Discovery and/or Execution). The trust relationship on the role controls
which principals may assume it.

---

## 2. Create CloudNovaAccessRole

In the **customer's** AWS account:

```bash
aws iam create-role \
  --role-name CloudNovaAccessRole \
  --assume-role-policy-document file://trust-policy.json \
  --description "Role assumed by CloudNova for resource discovery and optimisation"
```

---

## 3. Configure the trust relationship

Create `trust-policy.json`. Replace `CLOUDNOVA_ACCOUNT_ID` with the
12-digit AWS account ID that runs the CloudNova server.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowCloudNovaServerToAssumeRole",
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::CLOUDNOVA_ACCOUNT_ID:role/CloudNovaServerRole"
      },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": {
          "sts:ExternalId": "YOUR_UNIQUE_EXTERNAL_ID"
        }
      }
    }
  ]
}
```

**Security notes**

* Replace `CloudNovaServerRole` with the exact IAM role name or ARN that runs
  the CloudNova process (e.g. an ECS task role or EC2 instance profile).
* Always use a unique, unguessable `ExternalId` per customer account to prevent
  the [confused deputy problem](https://docs.aws.amazon.com/IAM/latest/UserGuide/confused-deputy.html).
* Store `ExternalId` in CloudNova's configuration alongside the `role_arn`.

---

## 4. Attach CloudNovaDiscovery

This policy is **required** for all CloudNova features (inventory, metrics,
recommendations, cost analysis).

**Step 1 — Create the managed policy in the customer's account**

```bash
aws iam create-policy \
  --policy-name CloudNovaDiscovery \
  --policy-document file://CloudNovaDiscoveryPolicy.json \
  --description "Read-only discovery permissions for CloudNova"
```

**Step 2 — Attach it to the role**

```bash
aws iam attach-role-policy \
  --role-name CloudNovaAccessRole \
  --policy-arn arn:aws:iam::<CUSTOMER_ACCOUNT_ID>:policy/CloudNovaDiscovery
```

---

## 5. Attach CloudNovaExecution (optional)

This policy grants mutation permissions for **approved** optimisation actions.
**Only attach it when you intentionally want CloudNova to be able to execute
remediation steps** (e.g. stop EC2 instances, delete unattached EBS volumes).

To enable execution:

```bash
aws iam create-policy \
  --policy-name CloudNovaExecution \
  --policy-document file://CloudNovaExecutionPolicy.json \
  --description "Mutation permissions for CloudNova approved actions"

aws iam attach-role-policy \
  --role-name CloudNovaAccessRole \
  --policy-arn arn:aws:iam::<CUSTOMER_ACCOUNT_ID>:policy/CloudNovaExecution
```

To disable execution without deleting the policy:

```bash
aws iam detach-role-policy \
  --role-name CloudNovaAccessRole \
  --policy-arn arn:aws:iam::<CUSTOMER_ACCOUNT_ID>:policy/CloudNovaExecution
```

Detaching `CloudNovaExecution` makes the role read-only again. All
discovery features continue to work normally.

---

## 6. Configure the role ARN in CloudNova

In CloudNova, when you add a new AWS account, provide:

| Setting | Value |
|---|---|
| **AWS Account ID** | The 12-digit customer account ID |
| **Role ARN** | `arn:aws:iam::<CUSTOMER_ACCOUNT_ID>:role/CloudNovaAccessRole` |
| **External ID** | The unique string you set in the trust policy |
| **Regions** | Comma-separated list of regions to scan |

CloudNova stores the role ARN and uses it for every API call to that account.

---

## 7. How STS AssumeRole works

When CloudNova needs to interact with a customer account it:

1. Calls `sts:AssumeRole` using its own server identity, passing the customer
   role ARN and the pre-configured `ExternalId`.
2. STS validates that:
   - The calling principal matches the trust policy of `CloudNovaAccessRole`.
   - The `ExternalId` matches.
3. STS returns temporary credentials valid for up to 1 hour (default).
4. CloudNova creates boto3 sessions from those temporary credentials and uses
   them for all subsequent API calls in that account.
5. Credentials are cached in memory and automatically refreshed 5 minutes
   before expiry.

### What needs `sts:AssumeRole` where

| Policy | Account | Permission needed |
|---|---|---|
| CloudNova **server** identity | CloudNova's own account | `sts:AssumeRole` on `arn:aws:iam::<CUSTOMER>:role/CloudNovaAccessRole` |
| `CloudNovaAccessRole` trust policy | Customer's account | `sts:AssumeRole` is granted to CloudNova's server by the trust relationship — not listed as an IAM Action inside the role's own permissions |
| `CloudNovaAccessRole` permissions | Customer's account | Discovery and/or Execution actions (no `sts:AssumeRole` needed here) |

The calling identity policy for the CloudNova server should include:

```json
{
  "Effect": "Allow",
  "Action": "sts:AssumeRole",
  "Resource": "arn:aws:iam::*:role/CloudNovaAccessRole",
  "Condition": {
    "StringEquals": {
      "sts:ExternalId": "${aws:PrincipalTag/cloudnova-external-id}"
    }
  }
}
```

Alternatively, scope the `Resource` to the specific customer account ARN for
stronger least-privilege enforcement.

---

## 8. How to verify permissions

**Check which identity is being used**

```bash
aws sts get-caller-identity \
  --profile <profile-that-assumes-CloudNovaAccessRole>
```

**Simulate a specific action**

```bash
aws iam simulate-principal-policy \
  --policy-source-arn arn:aws:iam::<ACCOUNT>:role/CloudNovaAccessRole \
  --action-names ec2:DescribeInstances \
  --resource-arns '*'
```

**List currently attached policies**

```bash
aws iam list-attached-role-policies \
  --role-name CloudNovaAccessRole
```

**Check if a specific action is allowed**

```bash
aws iam simulate-custom-policy \
  --policy-input-list file://CloudNovaDiscoveryPolicy.json \
  --action-names cloudwatch:GetMetricStatistics \
  --resource-arns '*'
```

---

## 9. Troubleshooting AccessDenied errors

| Symptom | Likely cause | Fix |
|---|---|---|
| `sts:AssumeRole` denied when adding an account | `sts:AssumeRole` not in CloudNova server's policy, or role ARN is wrong | Verify CloudNova server's IAM policy includes `sts:AssumeRole` targeting the role ARN |
| `ExternalId` mismatch error | External ID in CloudNova config does not match the trust policy | Update trust policy or CloudNova account config so they match |
| `ec2:DescribeInstances` AccessDenied | `CloudNovaDiscovery` not attached to role | Attach `CloudNovaDiscovery` policy |
| `es:ListDomainNames` AccessDenied | OpenSearch collector permission missing | Confirm `CloudNovaDiscovery` includes `es:ListDomainNames`, `es:DescribeDomains`, `es:ListTags` |
| `ce:GetCostAndUsage` AccessDenied | Cost Explorer not enabled or permission missing | Enable Cost Explorer in the customer account; confirm `ce:GetCostAndUsage` is in `CloudNovaDiscovery` |
| `ec2:StopInstances` AccessDenied | `CloudNovaExecution` not attached | Attach `CloudNovaExecution` policy; confirm `ENABLE_AWS_MUTATIONS=true` in CloudNova config |
| `s3:PutLifecycleConfiguration` AccessDenied | Execution policy missing or using wrong action name | Confirm the policy uses `s3:PutLifecycleConfiguration` (not `s3:PutBucketLifecycleConfiguration`) |
| `logs:PutRetentionPolicy` AccessDenied | Execution policy missing | Attach `CloudNovaExecution` |
| Recommendations show but execution fails silently | `ENABLE_AWS_MUTATIONS` is `false` | Set `ENABLE_AWS_MUTATIONS=true` in CloudNova `.env` |

**General debugging steps**

1. Enable CloudTrail in the customer account and filter for `ErrorCode = AccessDenied`.
2. Use `aws iam simulate-principal-policy` to test actions before running CloudNova.
3. Verify the role ARN and external ID stored in CloudNova match what is configured in AWS.

---

## 10. Permissions required per service

All permissions listed here are in `CloudNovaDiscoveryPolicy.json`. No permission
from this section requires `CloudNovaExecution`.

| Service | boto3 client | API calls | IAM actions |
|---|---|---|---|
| EC2 instances | `ec2` | `DescribeInstances` | `ec2:DescribeInstances` |
| EBS volumes | `ec2` | `DescribeVolumes` | `ec2:DescribeVolumes` |
| EBS snapshots | `ec2` | `DescribeSnapshots` | `ec2:DescribeSnapshots` |
| Elastic IPs | `ec2` | `DescribeAddresses` | `ec2:DescribeAddresses` |
| NAT Gateways | `ec2` | `DescribeNatGateways` | `ec2:DescribeNatGateways` |
| VPCs | `ec2` | `DescribeVpcs` | `ec2:DescribeVpcs` |
| Subnets | `ec2` | `DescribeSubnets` | `ec2:DescribeSubnets` |
| Security Groups | `ec2` | `DescribeSecurityGroups` | `ec2:DescribeSecurityGroups` |
| Load Balancers | `elbv2` | `DescribeLoadBalancers`, `DescribeTags` | `elasticloadbalancing:DescribeLoadBalancers`, `elasticloadbalancing:DescribeTags` |
| RDS instances | `rds` | `DescribeDBInstances` | `rds:DescribeDBInstances` |
| Aurora/RDS clusters | `rds` | `DescribeDBClusters` | `rds:DescribeDBClusters` |
| Lambda functions | `lambda` | `ListFunctions`, `ListTags` | `lambda:ListFunctions`, `lambda:ListTags` |
| DynamoDB tables | `dynamodb` | `ListTables`, `DescribeTable`, `ListTagsOfResource` | `dynamodb:ListTables`, `dynamodb:DescribeTable`, `dynamodb:ListTagsOfResource` |
| S3 buckets | `s3` | `ListBuckets`, `GetBucketLocation`, `GetBucketTagging`, `GetBucketLifecycleConfiguration` | `s3:ListAllMyBuckets`, `s3:GetBucketLocation`, `s3:GetBucketTagging`, `s3:GetLifecycleConfiguration` |
| ECR repositories | `ecr` | `DescribeRepositories`, `ListImages`, `DescribeImages`, `ListTagsForResource` | `ecr:DescribeRepositories`, `ecr:ListImages`, `ecr:DescribeImages`, `ecr:ListTagsForResource` |
| ECS clusters | `ecs` | `ListClusters`, `DescribeClusters` | `ecs:ListClusters`, `ecs:DescribeClusters` |
| ECS services | `ecs` | `ListClusters`, `ListServices`, `DescribeServices` | `ecs:ListClusters`, `ecs:ListServices`, `ecs:DescribeServices` |
| EKS clusters | `eks` | `ListClusters`, `DescribeCluster` | `eks:ListClusters`, `eks:DescribeCluster` |
| ElastiCache | `elasticache` | `DescribeReplicationGroups`, `DescribeCacheClusters`, `ListTagsForResource` | `elasticache:DescribeReplicationGroups`, `elasticache:DescribeCacheClusters`, `elasticache:ListTagsForResource` |
| KMS keys | `kms` | `ListKeys`, `DescribeKey`, `ListResourceTags`, `GetKeyRotationStatus` | `kms:ListKeys`, `kms:DescribeKey`, `kms:ListResourceTags`, `kms:GetKeyRotationStatus` |
| SNS topics | `sns` | `ListTopics`, `GetTopicAttributes`, `ListTagsForResource` | `sns:ListTopics`, `sns:GetTopicAttributes`, `sns:ListTagsForResource` |
| SQS queues | `sqs` | `ListQueues`, `GetQueueAttributes`, `ListQueueTags` | `sqs:ListQueues`, `sqs:GetQueueAttributes`, `sqs:ListQueueTags` |
| Secrets Manager | `secretsmanager` | `ListSecrets` | `secretsmanager:ListSecrets` |
| CloudFront | `cloudfront` | `ListDistributions`, `ListTagsForResource` | `cloudfront:ListDistributions`, `cloudfront:ListTagsForResource` |
| Route 53 | `route53` | `ListHostedZones`, `ListTagsForResource` | `route53:ListHostedZones`, `route53:ListTagsForResource` |
| ACM certificates | `acm` | `ListCertificates`, `ListTagsForCertificate` | `acm:ListCertificates`, `acm:ListTagsForCertificate` |
| OpenSearch | `opensearch` (boto3) | `ListDomainNames`, `DescribeDomains`, `ListTags` | `es:ListDomainNames`, `es:DescribeDomains`, `es:ListTags` ¹ |
| CloudWatch Logs | `logs` | `DescribeLogGroups`, `ListTagsLogGroup` | `logs:DescribeLogGroups`, `logs:ListTagsLogGroup` |
| CloudWatch Metrics | `cloudwatch` | `GetMetricStatistics` | `cloudwatch:GetMetricStatistics` |
| Cost Explorer | `ce` | `GetCostAndUsage` | `ce:GetCostAndUsage` |
| STS | `sts` | `GetCallerIdentity` | `sts:GetCallerIdentity` |

¹ The boto3 client name for OpenSearch Service is `"opensearch"` but the IAM
  action namespace is `es:*` (not `opensearch:*`). AWS did not rename the IAM
  prefix when rebranding Elasticsearch Service to OpenSearch Service.

---

## 11. Rule capability matrix

| Rule ID | Display Name | Service | Required Read Permissions | Required Mutation Permissions | Executable? |
|---|---|---|---|---|---|
| `ec2_idle_underutilized` | Underutilized EC2 Instance | EC2 | `ec2:DescribeInstances`, `cloudwatch:GetMetricStatistics` | `ec2:StopInstances` | ✅ Yes |
| `ec2_stopped_with_ebs` | Stopped EC2 with Attached EBS | EC2 | `ec2:DescribeInstances`, `ec2:DescribeVolumes` | _(none)_ | ❌ Recommendation only |
| `ebs_unattached` | Unattached EBS Volume | EBS | `ec2:DescribeVolumes` | `ec2:CreateSnapshot`, `ec2:DeleteVolume` | ✅ Yes |
| `ebs_gp2_to_gp3` | EBS gp2 → gp3 Upgrade | EBS | `ec2:DescribeVolumes` | `ec2:ModifyVolume` | ✅ Yes |
| `ebs_old_snapshot` | Old EBS Snapshot | EBS | `ec2:DescribeSnapshots` | `ec2:DeleteSnapshot` ² | ❌ Recommendation only |
| `s3_lifecycle_opportunity` | S3 Missing Lifecycle Policy | S3 | `s3:ListAllMyBuckets`, `s3:GetLifecycleConfiguration` | `s3:PutLifecycleConfiguration` | ✅ Yes |
| `elastic_ip_unassociated` | Unassociated Elastic IP | Networking | `ec2:DescribeAddresses` | `ec2:ReleaseAddress` | ✅ Yes |
| `nat_gateway_low_utilization` | NAT Gateway Cost Review | Networking | `ec2:DescribeNatGateways` | _(none)_ | ❌ Recommendation only |
| `elb_low_utilization` | Load Balancer Utilization Review | Networking | `elasticloadbalancing:DescribeLoadBalancers`, `elasticloadbalancing:DescribeTags` | _(none)_ | ❌ Recommendation only |
| `rds_idle` | Idle RDS Instance | RDS | `rds:DescribeDBInstances`, `cloudwatch:GetMetricStatistics` | `rds:StopDBInstance` ² | ❌ Recommendation only |
| `aurora_idle` | Idle Aurora Cluster | RDS/Aurora | `rds:DescribeDBClusters`, `cloudwatch:GetMetricStatistics` | _(none)_ | ❌ Recommendation only |
| `lambda_low_invocation_rate` | Lambda Low Invocation Rate | Lambda | `lambda:ListFunctions`, `cloudwatch:GetMetricStatistics` | _(none)_ | ❌ Recommendation only |
| `lambda_memory_rightsizing` | Lambda Memory Right-Sizing | Lambda | `lambda:ListFunctions`, `lambda:GetFunctionConfiguration`, `cloudwatch:GetMetricStatistics` | `lambda:UpdateFunctionConfiguration` ² | ❌ Recommendation only |
| `dynamodb_overprovisioned_capacity` | DynamoDB Over-Provisioned Capacity | DynamoDB | `dynamodb:ListTables`, `dynamodb:DescribeTable`, `cloudwatch:GetMetricStatistics` | `dynamodb:UpdateTable` ² | ❌ Recommendation only |
| `ecr_old_untagged_images` | ECR Old Untagged Images | ECR | `ecr:DescribeRepositories`, `ecr:ListImages`, `ecr:DescribeImages` | `ecr:BatchDeleteImage` ² | ❌ Recommendation only |
| `cloudwatch_log_retention_not_set` | CloudWatch Log Group — No Retention | CloudWatch Logs | `logs:DescribeLogGroups`, `logs:ListTagsLogGroup` | `logs:PutRetentionPolicy` | ✅ Yes |
| `cloudwatch_log_retention_excessive` | CloudWatch Log Group — Excessive Retention | CloudWatch Logs | `logs:DescribeLogGroups`, `logs:ListTagsLogGroup` | `logs:PutRetentionPolicy` ² | ❌ Recommendation only |
| `opensearch_low_utilization` | OpenSearch Domain Utilization Review | OpenSearch | `es:ListDomainNames`, `es:DescribeDomains`, `es:ListTags` | _(none)_ | ❌ Recommendation only |

² Listed mutation permission is **not** in `CloudNovaExecution` because no
  executor is currently implemented for this rule. Do not add these to
  `CloudNovaExecution` until an executor is implemented and tested.

### Executable rules summary

The following six rules have production-ready executors and are the only rules
for which `CloudNovaExecution` is necessary:

1. `ec2_idle_underutilized` — stop a running EC2 instance
2. `ebs_unattached` — snapshot then delete an unattached EBS volume
3. `ebs_gp2_to_gp3` — modify EBS volume type from gp2 to gp3
4. `s3_lifecycle_opportunity` — apply a lifecycle configuration to an S3 bucket
5. `elastic_ip_unassociated` — release an unassociated Elastic IP
6. `cloudwatch_log_retention_not_set` — set a 90-day retention policy on a log group

All other rules generate **recommendation-only** findings. CloudNova will never
attempt to execute them regardless of the approval mode configured.

---

## Resource-level scoping notes

Most `Describe*` and `List*` actions require `Resource: "*"` because AWS does
not support resource-level filtering at the list/describe plane. The table
below documents where tighter scoping is possible if you want to restrict
CloudNova to specific subsets of your infrastructure.

| Action | Can scope to specific resources? | Scope example |
|---|---|---|
| `ec2:DescribeInstances` | No — must be `"*"` | N/A |
| `ec2:DescribeVolumes` | No — must be `"*"` | N/A |
| `s3:ListAllMyBuckets` | No — must be `"*"` | N/A |
| `s3:GetLifecycleConfiguration` | Yes | `arn:aws:s3:::my-bucket` |
| `s3:PutLifecycleConfiguration` | Yes | `arn:aws:s3:::my-bucket` |
| `logs:DescribeLogGroups` | Yes | `arn:aws:logs:*:*:log-group:/app/*` |
| `logs:PutRetentionPolicy` | Yes | `arn:aws:logs:*:*:log-group:/app/*` |
| `logs:ListTagsLogGroup` | Yes | `arn:aws:logs:*:*:log-group:/app/*` |
| `ecr:ListImages` | Yes | `arn:aws:ecr:*:*:repository/*` |
| `ecr:DescribeImages` | Yes | `arn:aws:ecr:*:*:repository/*` |
| `lambda:ListTags` | Yes | `arn:aws:lambda:*:*:function:*` |
| `dynamodb:DescribeTable` | Yes | `arn:aws:dynamodb:*:*:table/*` |
| `dynamodb:ListTagsOfResource` | Yes | `arn:aws:dynamodb:*:*:table/*` |
| `ec2:StopInstances` | Yes | Scope to specific instance IDs or use condition keys |
| `ec2:CreateSnapshot` | Yes | Scope to specific volume ARNs |
| `ec2:DeleteVolume` | Yes | Scope to specific volume ARNs |
| `ec2:ModifyVolume` | Yes | Scope to specific volume ARNs |
| `ec2:ReleaseAddress` | No — must be `"*"` | N/A |
| `cloudwatch:GetMetricStatistics` | No — must be `"*"` | N/A |
| `ce:GetCostAndUsage` | No — must be `"*"` | N/A |

For a shared-responsibility deployment where CloudNova only manages specific
workloads, applying resource-level restrictions on the mutation actions
(`ec2:StopInstances`, `ec2:DeleteVolume`, etc.) is strongly recommended.
