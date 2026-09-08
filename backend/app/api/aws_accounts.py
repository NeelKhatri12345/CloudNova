"""
AWS account management API endpoints.
"""
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, Path, Query, status

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.schemas.aws_account import (
    AWSAccountConnect,
    AWSAccountConnectResponse,
    AWSAccountListResponse,
    AWSAccountResponse,
)
from app.schemas.inventory import InventoryResponse, ResourceType
from app.services.aws_account_service import AWSAccountService
from app.services.inventory_service import InventoryService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/aws",
    tags=["AWS Accounts"],
    dependencies=[Depends(get_current_active_user)],
)


async def get_aws_account_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AWSAccountService:
    """Get AWS account service dependency."""
    return AWSAccountService(session)


async def get_inventory_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> InventoryService:
    """Get inventory service dependency."""
    return InventoryService(session)


@router.post(
    "/connect",
    response_model=AWSAccountConnectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Connect AWS account",
    description="Connect an AWS account using IAM role assumption. Tests AssumeRole, retrieves account details, and saves to database.",
)
async def connect_aws_account(
    connection_data: AWSAccountConnect,
    current_user: ActiveUserDep,
    aws_service: Annotated[AWSAccountService, Depends(get_aws_account_service)],
) -> AWSAccountConnectResponse:
    """
    Connect an AWS account to the current user.
    
    This endpoint:
    1. Validates the provided IAM role ARN
    2. Tests AssumeRole to ensure access
    3. Calls GetCallerIdentity to retrieve the account ID
    4. Attempts to retrieve the account alias
    5. Checks for duplicate accounts
    6. Saves the account to the database
    
    The role ARN must allow AssumeRole and have permissions for:
    - sts:GetCallerIdentity (required)
    - iam:ListAccountAliases (optional, for account alias)
    """
    return await aws_service.connect_aws_account(current_user, connection_data)


@router.get(
    "/accounts",
    response_model=AWSAccountListResponse,
    summary="List connected AWS accounts",
    description="List all AWS accounts connected by the current user.",
)
async def list_aws_accounts(
    current_user: ActiveUserDep,
    aws_service: Annotated[AWSAccountService, Depends(get_aws_account_service)],
) -> AWSAccountListResponse:
    """
    List all AWS accounts connected by the current user.
    
    Returns only active accounts that belong to the authenticated user.
    """
    accounts = await aws_service.list_aws_accounts(current_user)
    
    return AWSAccountListResponse(
        accounts=[AWSAccountResponse.model_validate(account) for account in accounts],
        total=len(accounts),
    )


@router.delete(
    "/accounts/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Disconnect AWS account",
    description="Disconnect (deactivate) an AWS account connection owned by the current user.",
)
async def disconnect_aws_account(
    account_id: Annotated[int, Path(alias="id", ge=1, description="AWS account database ID")],
    current_user: ActiveUserDep,
    aws_service: Annotated[AWSAccountService, Depends(get_aws_account_service)],
) -> None:
    """
    Disconnect an AWS account.
    
    This deactivates the account connection and clears any cached AWS sessions.
    The account record is preserved in the database but marked as inactive.
    """
    await aws_service.disconnect_aws_account(current_user, account_id)


@router.get(
    "/accounts/{id}/inventory",
    response_model=InventoryResponse,
    summary="Collect resource inventory",
    description=(
        "Scan a connected AWS account and return EC2 instances, "
        "RDS instances, S3 buckets, Lambda functions, and EBS volumes."
    ),
)
async def collect_inventory(
    account_id: Annotated[
        int, Path(alias="id", ge=1, description="AWS account database ID")
    ],
    current_user: ActiveUserDep,
    inventory_service: Annotated[InventoryService, Depends(get_inventory_service)],
    resource_types: Annotated[
        Optional[List[ResourceType]],
        Query(description="Filter by resource type (repeat for multiple)"),
    ] = None,
    region: Annotated[
        Optional[str],
        Query(max_length=32, description="Override the account's default region"),
    ] = None,
) -> InventoryResponse:
    """
    Collect a resource inventory snapshot for the given AWS account.

    By default every supported resource type is scanned.  Use the
    ``resource_types`` query parameter to limit the scan, e.g.
    ``?resource_types=ec2:instance&resource_types=ebs:volume``.
    """
    return await inventory_service.collect_inventory(
        user=current_user,
        account_id=account_id,
        resource_types=resource_types,
        region_override=region,
    )