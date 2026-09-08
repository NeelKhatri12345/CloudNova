# AWS Integration Layer

Comprehensive AWS integration with boto3, STS AssumeRole, centralized session management, and robust error handling.

## Features

- ✅ **Boto3 Integration** - Full AWS SDK support
- ✅ **STS AssumeRole** - Cross-account access with credential caching
- ✅ **Session Management** - Centralized AWS session lifecycle
- ✅ **Client Factory** - Reusable service client creation
- ✅ **Error Handling** - Typed exceptions with AWS error mapping
- ✅ **Timeout & Retry** - Configurable per-service settings
- ✅ **Service Integrations** - STS, EC2, Cost Explorer ready

## Architecture

```
AWSIntegrationService (Business Layer)
          ↓
    Service Classes (STS, EC2, Cost Explorer)
          ↓
    AWSClientFactory + AWSSessionManager
          ↓
         boto3
```

## Components

### 1. Session Management (`AWSSessionManager`)

Handles AWS credential lifecycle with STS AssumeRole support:

```python
from app.integrations.aws import AWSSessionManager, AWSAssumeRoleConfig

session_manager = AWSSessionManager()

# Basic session (uses default credentials)
session = session_manager.get_session()

# Assumed role session with caching
assume_role_config = AWSAssumeRoleConfig(
    role_arn="arn:aws:iam::123456789012:role/CloudNovaRole",
    role_session_name="CloudNova-Session",
    duration_seconds=3600,
)
session = session_manager.get_session(assume_role_config=assume_role_config)
```

**Features:**
- Automatic credential caching with expiration
- 5-minute buffer before credential refresh
- STS AssumeRole with external ID support
- Credential validation via STS GetCallerIdentity

### 2. Client Factory (`AWSClientFactory`)

Creates configured AWS service clients:

```python
from app.integrations.aws import AWSClientFactory

factory = AWSClientFactory(session_manager)

# Create clients with automatic configuration
ec2_client = factory.create_client("ec2", region_name="us-west-2")
s3_client = factory.create_client("s3", assume_role_config=assume_role_config)
```

**Features:**
- Service-specific timeout and retry configuration
- Automatic region handling
- Error handling with typed exceptions
- Support for both clients and resources

### 3. Service Integrations

#### STS Service
```python
from app.integrations.aws.services import STSService

sts_service = STSService(client_factory, assume_role_config=assume_role_config)

# Get caller identity
identity = sts_service.get_caller_identity()
# Returns: {"account": "123456789012", "user_id": "...", "arn": "..."}

# Get session token with MFA
token_data = sts_service.get_session_token(
    duration_seconds=3600,
    serial_number="arn:aws:iam::123456789012:mfa/user",
    token_code="123456"
)
```

#### EC2 Service
```python
from app.integrations.aws.services import EC2Service

ec2_service = EC2Service(client_factory, assume_role_config=assume_role_config)

# Get regions
regions = ec2_service.describe_regions()

# Get instances
instances = ec2_service.describe_instances(
    filters=[{"Name": "instance-state-name", "Values": ["running"]}],
    region_name="us-west-2"
)

# Get VPCs
vpcs = ec2_service.describe_vpcs(region_name="us-west-2")
```

#### Cost Explorer Service
```python
from app.integrations.aws.services import CostExplorerService
from datetime import date, timedelta

cost_service = CostExplorerService(client_factory, assume_role_config=assume_role_config)

# Get cost data
end_date = date.today()
start_date = end_date - timedelta(days=30)

cost_data = cost_service.get_cost_and_usage(
    start_date=start_date,
    end_date=end_date,
    granularity="DAILY",
    group_by=[{"Type": "DIMENSION", "Key": "SERVICE"}]
)

# Get rightsizing recommendations
recommendations = cost_service.get_rightsizing_recommendation(service="EC2-Instance")
```

## Configuration

### Session Configuration
```python
from app.integrations.aws import AWSSessionConfig, AWSRetryConfig, AWSTimeoutConfig

session_config = AWSSessionConfig(
    region_name="us-west-2",
    retry_config=AWSRetryConfig(max_attempts=5, mode="adaptive"),
    timeout_config=AWSTimeoutConfig(connect_timeout=15.0, read_timeout=120.0),
)
```

### Service-Specific Defaults

Pre-configured timeouts and settings for AWS services:

| Service | Connect Timeout | Read Timeout | Notes |
|---------|----------------|--------------|-------|
| STS | 5s | 30s | Fast authentication |
| EC2 | 10s | 120s | Standard compute |
| S3 | 10s | 300s | Large file operations |
| Cost Explorer | 15s | 300s | Complex queries, us-east-1 only |

## Error Handling

Typed exceptions with AWS error code mapping:

```python
from app.integrations.aws.exceptions import (
    AWSCredentialsError,
    AWSPermissionError, 
    AWSResourceNotFoundError,
    AWSServiceUnavailableError,
)

try:
    instances = ec2_service.describe_instances()
except AWSPermissionError as e:
    # Handle access denied, forbidden, etc.
    print(f"Permission error: {e.aws_error_code}")
except AWSResourceNotFoundError as e:
    # Handle resource not found
    print(f"Resource not found: {e.aws_error_code}")
except AWSServiceUnavailableError as e:
    # Handle throttling, service unavailable
    print(f"Service issue: {e.aws_error_code}")
```

**Error Types:**
- `AWSCredentialsError` - Authentication/credential issues
- `AWSPermissionError` - Access denied, forbidden operations
- `AWSResourceNotFoundError` - Resources not found
- `AWSServiceUnavailableError` - Throttling, service issues
- `AWSAssumeRoleError` - STS AssumeRole failures
- `AWSConfigurationError` - Configuration problems

## Business Layer Integration

### AWSIntegrationService

Service layer that orchestrates AWS operations:

```python
from app.services.aws_integration_service import AWSIntegrationService

# Initialize (with async database session)
aws_service = AWSIntegrationService(db_session)

# Validate AWS account access
result = await aws_service.validate_aws_account_access(aws_account_id=1)

# Get regions for account
regions = await aws_service.get_aws_regions(aws_account_id=1)

# Get EC2 instances
instances = await aws_service.get_ec2_instances(
    aws_account_id=1,
    region_name="us-west-2"
)

# Get cost data
cost_data = await aws_service.get_cost_data(
    aws_account_id=1,
    start_date="2024-01-01",
    end_date="2024-01-31",
    granularity="DAILY"
)
```

**Features:**
- Automatic AWS account model → configuration mapping
- Database integration with AWSAccount models
- Error handling with business context
- Session cache management

## Usage Examples

### Basic AWS Operations

```python
from app.integrations.aws import AWSSessionManager, AWSClientFactory
from app.integrations.aws.services import STSService, EC2Service

# Setup
session_manager = AWSSessionManager()
factory = AWSClientFactory(session_manager)

# Get caller identity
sts = STSService(factory)
identity = sts.get_caller_identity()
print(f"Account: {identity['account']}")

# List regions
ec2 = EC2Service(factory)
regions = ec2.describe_regions()
for region in regions[:3]:
    print(f"Region: {region['region_name']}")
```

### Cross-Account Access

```python
from app.integrations.aws import AWSAssumeRoleConfig

# Configure cross-account access
assume_role_config = AWSAssumeRoleConfig(
    role_arn="arn:aws:iam::TARGET-ACCOUNT:role/CloudNovaRole",
    role_session_name="CloudNova-CrossAccount",
    external_id="unique-external-id",  # Optional
    duration_seconds=3600,
)

# Use with any service
ec2_service = EC2Service(
    factory,
    assume_role_config=assume_role_config,
    session_config=AWSSessionConfig(region_name="eu-west-1")
)

instances = ec2_service.describe_instances()
```

### Error Handling Pattern

```python
from app.integrations.aws.exceptions import AWSIntegrationError
from app.integrations.aws.client_factory import AWSClientFactory

try:
    # AWS operation
    result = ec2_service.describe_instances()
except AWSIntegrationError as e:
    # Log structured error info
    logger.error(
        "AWS operation failed",
        service=e.service,
        operation=e.operation,
        aws_error_code=e.aws_error_code,
        aws_error_details=e.aws_error_details,
    )
    raise
```

## Testing

Test the integration layer:

```bash
cd backend
python app/integrations/aws/test_integration.py
```

This tests:
- Session management
- Client factory
- Service integrations
- Error handling
- Configuration validation

## Security Considerations

### Credential Management
- Never hardcode AWS credentials
- Use IAM roles with least privilege
- Implement credential rotation
- Use external IDs for cross-account roles

### AssumeRole Best Practices
```python
# Good: Short-lived sessions
assume_role_config = AWSAssumeRoleConfig(
    role_arn="arn:aws:iam::123456789012:role/CloudNovaRole",
    duration_seconds=3600,  # 1 hour max
    external_id="unique-external-id",  # For security
)

# Good: Clear session names for auditing
role_session_name="CloudNova-User123-CostAnalysis"
```

### IAM Policy Example
```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "ce:GetCostAndUsage",
                "ce:GetDimensionValues",
                "ce:GetRightsizingRecommendation",
                "ec2:DescribeInstances",
                "ec2:DescribeRegions"
            ],
            "Resource": "*"
        }
    ]
}
```

## Dependencies Added

```txt
boto3==1.34.0
botocore==1.34.0
```

## Files Created

### Core Integration
- `app/integrations/aws/session_manager.py` - Session lifecycle management
- `app/integrations/aws/client_factory.py` - Client creation and configuration
- `app/integrations/aws/config.py` - Configuration classes
- `app/integrations/aws/exceptions.py` - Typed exception hierarchy
- `app/integrations/aws/utils.py` - Helper utilities

### Service Integrations
- `app/integrations/aws/services/base.py` - Base service class
- `app/integrations/aws/services/sts.py` - STS operations
- `app/integrations/aws/services/ec2.py` - EC2 operations  
- `app/integrations/aws/services/cost_explorer.py` - Cost Explorer operations

### Business Layer
- `app/services/aws_integration_service.py` - Service orchestration

### Testing
- `app/integrations/aws/test_integration.py` - Integration tests

The AWS integration layer is production-ready with comprehensive error handling, security best practices, and clean separation of concerns.