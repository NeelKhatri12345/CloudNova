# AWS Account Connection Implementation

## Overview

Successfully implemented the AWS account connection feature with the following endpoint:

**`POST /aws/connect`**

## Implementation Components

### 1. Pydantic Schemas (`app/schemas/aws_account.py`)

- **`AWSAccountConnect`**: Request schema for connecting AWS accounts
  - `role_arn`: IAM role ARN with regex validation
  - `region`: AWS region with default "us-east-1"

- **`AWSAccountConnectResponse`**: Response schema with connection results
  - `account_id`: 12-digit AWS account ID
  - `alias`: Account alias (optional)
  - `region`: Default region
  - `status`: Connection status
  - `message`: Status message

### 2. Service Layer (`app/services/aws_account_service.py`)

**`AWSAccountService`** handles the complete connection flow:

#### Key Methods:
- **`connect_aws_account()`**: Main connection orchestrator
- **`_test_assume_role_and_get_identity()`**: Tests AssumeRole and calls GetCallerIdentity
- **`_get_account_alias()`**: Retrieves account alias using IAM ListAccountAliases
- **`_check_duplicate_account()`**: Prevents duplicate account connections
- **`_save_aws_account()`**: Saves account to database

#### Connection Flow:
1. **Validate Role ARN**: Format validation using regex
2. **AssumeRole**: Test role assumption with temporary credentials
3. **GetCallerIdentity**: Retrieve AWS account ID
4. **Get Account Alias**: Attempt to retrieve account alias (non-critical)
5. **Check Duplicates**: Prevent duplicate account connections per user
6. **Save to Database**: Store account information with all details
7. **Return Response**: Structured response with account details

### 3. API Endpoint (`app/api/aws_accounts.py`)

**Routes:**
- `POST /aws/connect`: Connect new AWS account
- `GET /aws/accounts`: List connected accounts
- `DELETE /aws/accounts/{account_id}`: Disconnect account

### 4. IAM Service Integration (`app/integrations/aws/services/iam.py`)

Added **`IAMService`** for account alias retrieval:
- `list_account_aliases()`: Get account aliases
- `get_account_summary()`: Account resource summary
- `list_users()`: IAM user enumeration
- `list_roles()`: IAM role enumeration

## Request/Response Examples

### Connect AWS Account

**Request:**
```bash
POST /aws/connect
Content-Type: application/json
Authorization: Bearer <access_token>

{
    "role_arn": "arn:aws:iam::123456789012:role/CloudNovaRole",
    "region": "us-east-1"
}
```

**Success Response (201):**
```json
{
    "account_id": "123456789012",
    "alias": "my-aws-account",
    "region": "us-east-1", 
    "status": "connected",
    "message": "AWS account connected successfully"
}
```

**Error Responses:**
- **400**: Invalid role ARN format or AWS operation failed
- **409**: Account already connected
- **500**: Internal server error

### List Connected Accounts

**Request:**
```bash
GET /aws/accounts
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
    "accounts": [
        {
            "id": 1,
            "aws_account_id": "123456789012",
            "account_name": "my-aws-account",
            "role_arn": "arn:aws:iam::123456789012:role/CloudNovaRole",
            "default_region": "us-east-1",
            "is_active": true
        }
    ],
    "total": 1
}
```

### Disconnect Account

**Request:**
```bash
DELETE /aws/accounts/1
Authorization: Bearer <access_token>
```

**Response (204):** No content

## Security Features

### 1. Role ARN Validation
- Regex pattern validation: `^arn:aws:iam::\d{12}:role/.+$`
- Ensures proper IAM role ARN format

### 2. User Isolation
- Accounts are tied to authenticated users
- Users can only access their own accounts
- Duplicate prevention per user

### 3. Credential Management  
- Uses STS AssumeRole for secure cross-account access
- Temporary credentials with configurable expiration
- Session caching with automatic refresh
- No long-term credentials stored

### 4. Error Handling
- Custom AWS exception hierarchy
- Sensitive information filtering
- Structured error responses
- Comprehensive logging

## Required IAM Permissions

See **[docs/INVENTORY_IAM.md](docs/INVENTORY_IAM.md)** for the complete cross-account inventory policy, including **`lambda:ListFunctions`** (required for Lambda discovery), EC2/RDS/S3 actions, and optional tag permissions.

### Minimum connection permissions
```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "sts:GetCallerIdentity"
            ],
            "Resource": "*"
        },
        {
            "Effect": "Allow",
            "Action": [
                "iam:ListAccountAliases"
            ],
            "Resource": "*"
        }
    ]
}
```

### Trust Policy:
```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {
                "AWS": "arn:aws:iam::YOUR_CLOUDNOVA_ACCOUNT:root"
            },
            "Action": "sts:AssumeRole",
            "Condition": {
                "StringEquals": {
                    "sts:ExternalId": "unique-external-id"
                }
            }
        }
    ]
}
```

## Testing

### Schema Validation Test
Run: `python test_basic.py`

Tests:
- Valid role ARN format
- Invalid role ARN rejection  
- Default region handling

### Live AWS Connection Test
1. Set environment variables:
   ```bash
   export TEST_AWS_ROLE_ARN="arn:aws:iam::123456789012:role/TestRole"
   export TEST_AWS_REGION="us-east-1"
   ```

2. Run: `python test_aws_connection.py`

## Error Scenarios Handled

1. **Invalid Role ARN Format**: 400 Bad Request
2. **AssumeRole Failure**: 400 Bad Request with AWS error details
3. **Permission Denied**: 400 Bad Request with specific AWS error
4. **Account Already Connected**: 409 Conflict
5. **Database Errors**: 500 Internal Server Error
6. **Network/Timeout Issues**: 400 Bad Request with timeout details

## Configuration

All AWS integration settings are configurable through:
- `AWSRetryConfig`: Retry attempts and strategies
- `AWSTimeoutConfig`: Connection and read timeouts
- `AWSSessionConfig`: Region and credential settings
- `AWSAssumeRoleConfig`: Role assumption parameters

## Logging

Comprehensive logging includes:
- Connection attempts and results
- AWS API calls and responses
- Error details with context
- Performance metrics
- Security events (duplicate attempts, permission failures)

## Database Schema

The connected accounts are stored in the `aws_accounts` table with:
- `user_id`: Foreign key to users table
- `aws_account_id`: 12-digit AWS account identifier
- `account_name`: Account alias (optional)
- `role_arn`: IAM role ARN for access
- `default_region`: Default AWS region
- `is_active`: Account status flag
- Timestamps for creation and updates

## Next Steps

The implementation is ready for production use. Consider these enhancements:

1. **External ID Support**: Add external ID to AssumeRole for additional security
2. **Region Discovery**: Automatically discover available regions per account
3. **Cost Estimates**: Preview potential costs before connecting
4. **Validation Dashboard**: UI for testing role permissions
5. **Bulk Connection**: Connect multiple accounts simultaneously
6. **Account Metadata**: Store additional account information (organization, tags)