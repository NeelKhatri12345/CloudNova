"""
Terraform/IaC foundation API (read-only detection and binding configuration).
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.schemas.terraform import (
    TerraformBindingCreate,
    TerraformBindingListResponse,
    TerraformBindingResponse,
    TerraformBindingUpdate,
    GitHubConnectionTestResponse,
    TerraformChangeGenerationRequest,
    TerraformChangeResult,
    TerraformIndexRefreshResponse,
    TerraformManagementStatusResponse,
    TerraformPlanValidationRequest,
    TerraformPlanValidationResult,
)
from app.schemas.iac_remediation import (
    IacRemediationRunCreateRequest,
    IacRemediationRunListResponse,
    IacRemediationRunResponse,
)
from app.services.github_terraform_connection_service import GitHubTerraformConnectionService
from app.services.iac_remediation_apply_service import IacRemediationApplyService, ApplyResultPayload
from app.services.iac_remediation_merge_service import IacRemediationMergeService
from app.services.iac_remediation_plan_service import IacRemediationPlanService
from app.services.iac_remediation_pr_service import IacRemediationPrService
from app.services.iac_remediation_service import IacRemediationService
from app.services.terraform_binding_service import TerraformBindingService
from app.services.terraform_change_generation_service import TerraformChangeGenerationService
from app.services.terraform_management_service import TerraformManagementService
from app.services.terraform_plan_validation_service import TerraformPlanValidationService

router = APIRouter(
    prefix="/terraform",
    tags=["Terraform"],
    dependencies=[Depends(get_current_active_user)],
)


async def _get_binding_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TerraformBindingService:
    return TerraformBindingService(session)


async def _get_management_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TerraformManagementService:
    return TerraformManagementService(session)


async def _get_change_generation_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TerraformChangeGenerationService:
    return TerraformChangeGenerationService(session)


async def _get_plan_validation_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TerraformPlanValidationService:
    return TerraformPlanValidationService(session)


async def _get_github_connection_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> GitHubTerraformConnectionService:
    return GitHubTerraformConnectionService(session)


async def _get_iac_remediation_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> IacRemediationService:
    return IacRemediationService(session)


async def _get_iac_remediation_pr_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> IacRemediationPrService:
    return IacRemediationPrService(session)


async def _get_iac_remediation_plan_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> IacRemediationPlanService:
    return IacRemediationPlanService(session)


async def _get_iac_remediation_merge_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> IacRemediationMergeService:
    return IacRemediationMergeService(session)


async def _get_iac_remediation_apply_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> IacRemediationApplyService:
    return IacRemediationApplyService(session)


@router.post(
    "/bindings",
    response_model=TerraformBindingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Terraform binding for an AWS account",
)
async def create_terraform_binding(
    current_user: ActiveUserDep,
    body: TerraformBindingCreate,
    service: Annotated[TerraformBindingService, Depends(_get_binding_service)],
) -> TerraformBindingResponse:
    return await service.create_binding(current_user.id, body)


@router.get(
    "/bindings",
    response_model=TerraformBindingListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Terraform bindings for an AWS account",
)
async def list_terraform_bindings(
    current_user: ActiveUserDep,
    service: Annotated[TerraformBindingService, Depends(_get_binding_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
) -> TerraformBindingListResponse:
    return await service.list_bindings(current_user.id, account_id)


@router.get(
    "/bindings/{binding_id}",
    response_model=TerraformBindingResponse,
    status_code=status.HTTP_200_OK,
    summary="Get one Terraform binding",
)
async def get_terraform_binding(
    current_user: ActiveUserDep,
    service: Annotated[TerraformBindingService, Depends(_get_binding_service)],
    binding_id: int,
) -> TerraformBindingResponse:
    return await service.get_binding(current_user.id, binding_id)


@router.patch(
    "/bindings/{binding_id}",
    response_model=TerraformBindingResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Terraform binding",
)
async def update_terraform_binding(
    current_user: ActiveUserDep,
    service: Annotated[TerraformBindingService, Depends(_get_binding_service)],
    binding_id: int,
    body: TerraformBindingUpdate,
) -> TerraformBindingResponse:
    return await service.update_binding(current_user.id, binding_id, body)


@router.post(
    "/bindings/{binding_id}/refresh",
    response_model=TerraformIndexRefreshResponse,
    status_code=status.HTTP_200_OK,
    summary="Refresh sanitized Terraform resource index from state",
)
async def refresh_terraform_binding_index(
    current_user: ActiveUserDep,
    service: Annotated[TerraformManagementService, Depends(_get_management_service)],
    binding_id: int,
) -> TerraformIndexRefreshResponse:
    return await service.refresh_binding_index(current_user.id, binding_id)


@router.post(
    "/bindings/{binding_id}/test-github-connection",
    response_model=GitHubConnectionTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Test read-only GitHub access for a Terraform binding",
)
async def test_github_terraform_connection(
    current_user: ActiveUserDep,
    service: Annotated[GitHubTerraformConnectionService, Depends(_get_github_connection_service)],
    binding_id: int,
) -> GitHubConnectionTestResponse:
    return await service.test_connection(current_user.id, binding_id)


@router.post(
    "/change-generation",
    response_model=TerraformChangeResult,
    status_code=status.HTTP_200_OK,
    summary="Generate Terraform source change preview",
    description=(
        "Generate a minimal Terraform configuration change for a Terraform-managed "
        "resource. Phase 2A supports ebs_gp2_to_gp3 only. Does not run plan/apply "
        "or modify AWS/GitHub."
    ),
)
async def generate_terraform_change(
    current_user: ActiveUserDep,
    body: TerraformChangeGenerationRequest,
    service: Annotated[TerraformChangeGenerationService, Depends(_get_change_generation_service)],
) -> TerraformChangeResult:
    return await service.generate_change(current_user.id, body)


@router.post(
    "/plan-validation",
    response_model=TerraformPlanValidationResult,
    status_code=status.HTTP_200_OK,
    summary="Run Terraform plan and validate safety",
    description=(
        "Phase 2B: generate ebs_gp2_to_gp3 change in an isolated temporary workspace, "
        "run terraform init/plan/show (no apply), and validate plan JSON safety. "
        "Does not mutate AWS, GitHub, customer source, or Terraform state."
    ),
)
async def validate_terraform_plan(
    current_user: ActiveUserDep,
    body: TerraformPlanValidationRequest,
    service: Annotated[TerraformPlanValidationService, Depends(_get_plan_validation_service)],
) -> TerraformPlanValidationResult:
    return await service.validate_plan(current_user.id, body)


@router.get(
    "/management-status",
    response_model=TerraformManagementStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Terraform management status for an AWS resource",
)
async def get_terraform_management_status(
    current_user: ActiveUserDep,
    service: Annotated[TerraformManagementService, Depends(_get_management_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    resource_id: Annotated[str, Query(min_length=1, max_length=512)],
    resource_type: Annotated[str, Query(min_length=1, max_length=128)],
) -> TerraformManagementStatusResponse:
    return await service.get_management_status(
        current_user.id,
        account_id,
        resource_id,
        resource_type,
    )


@router.post(
    "/remediation-runs",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create IaC remediation run from an approved approval",
)
async def create_iac_remediation_run(
    current_user: ActiveUserDep,
    body: IacRemediationRunCreateRequest,
    service: Annotated[IacRemediationService, Depends(_get_iac_remediation_service)],
) -> IacRemediationRunResponse:
    return await service.create_run(current_user.id, body)


@router.get(
    "/remediation-runs",
    response_model=IacRemediationRunListResponse,
    status_code=status.HTTP_200_OK,
    summary="List IaC remediation runs for an AWS account",
)
async def list_iac_remediation_runs(
    current_user: ActiveUserDep,
    service: Annotated[IacRemediationService, Depends(_get_iac_remediation_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> IacRemediationRunListResponse:
    return await service.list_runs(current_user.id, account_id, skip=skip, limit=limit)


@router.get(
    "/remediation-runs/{run_id}",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Get one IaC remediation run",
)
async def get_iac_remediation_run(
    current_user: ActiveUserDep,
    service: Annotated[IacRemediationService, Depends(_get_iac_remediation_service)],
    run_id: int,
) -> IacRemediationRunResponse:
    return await service.get_run(current_user.id, run_id)


@router.post(
    "/remediation-runs/{run_id}/create-pr",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Create a GitHub branch and PR for a GENERATING IaC remediation run",
)
async def create_iac_remediation_pr(
    current_user: ActiveUserDep,
    run_id: int,
    service: Annotated[IacRemediationPrService, Depends(_get_iac_remediation_pr_service)],
) -> IacRemediationRunResponse:
    """
    Drives a GENERATING run through GitHub write operations:
    branch creation → Terraform file commit → PR creation → PR_CREATED.

    The caller may NOT supply repository, branch, Terraform address, or file path.
    All values come from the existing TerraformBinding and change-generation result.
    """
    return await service.create_pr(current_user.id, run_id)


@router.post(
    "/remediation-runs/{run_id}/plan",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Run Terraform plan safety validation for a PR-created remediation run",
)
async def plan_iac_remediation_run(
    current_user: ActiveUserDep,
    run_id: int,
    service: Annotated[IacRemediationPlanService, Depends(_get_iac_remediation_plan_service)],
) -> IacRemediationRunResponse:
    """
    Plans the remediation branch/commit (not default branch), validates safety, and transitions
    PR_CREATED -> PLAN_RUNNING -> PLAN_PASSED | PLAN_FAILED.
    """
    return await service.run_plan(current_user.id, run_id)


@router.post(
    "/remediation-runs/{run_id}/await-merge",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Transition a PLAN_PASSED run to AWAITING_MERGE (human gate — no auto-merge)",
)
async def await_iac_remediation_merge(
    current_user: ActiveUserDep,
    run_id: int,
    service: Annotated[IacRemediationMergeService, Depends(_get_iac_remediation_merge_service)],
) -> IacRemediationRunResponse:
    """
    Mark a PLAN_PASSED run as awaiting human PR merge.

    CloudNova does NOT merge the PR. A human must review and merge the PR
    on GitHub before calling check-merge.
    """
    return await service.start_awaiting_merge(current_user.id, run_id)


@router.post(
    "/remediation-runs/{run_id}/check-merge",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Check whether the remediation PR has been merged; advance to APPLYING if so",
)
async def check_iac_remediation_merge(
    current_user: ActiveUserDep,
    run_id: int,
    service: Annotated[IacRemediationMergeService, Depends(_get_iac_remediation_merge_service)],
) -> IacRemediationRunResponse:
    """
    Queries GitHub for PR merge state.

    If merged and commit integrity passes → AWAITING_MERGE → APPLYING.
    If not merged → returns current run (safe to poll).
    If closed without merge → 409 pr_closed_without_merge.
    Caller supplies only run_id; repository/PR-number come from trusted DB state.
    """
    return await service.check_merge(current_user.id, run_id)


# ---------------------------------------------------------------------------
# Apply-result callback endpoints (Phase 3D-2A)
# ---------------------------------------------------------------------------
# These endpoints are authenticated via GitHub Actions OIDC token, NOT via
# the standard CloudNova user JWT.  The endpoint is intentionally placed
# outside the router-level dependency so it can accept Bearer tokens from
# GitHub Actions instead of user sessions.
# ---------------------------------------------------------------------------

_oidc_bearer = HTTPBearer(scheme_name="GitHubActionsOIDC", auto_error=True)


@router.post(
    "/remediation-runs/{run_id}/apply-started",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_200_OK,
    summary="[GitHub Actions] Record apply-started for an APPLYING remediation run",
    dependencies=[],  # OIDC auth — no user session required.
)
async def notify_iac_remediation_apply_started(
    run_id: int,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_oidc_bearer)],
    service: Annotated[IacRemediationApplyService, Depends(_get_iac_remediation_apply_service)],
) -> IacRemediationRunResponse:
    """
    Called by the GitHub Actions apply workflow at start.

    Authentication: GitHub Actions OIDC token (``Authorization: Bearer <id_token>``).
    No static secrets required.  The OIDC token is verified against GitHub's JWKS.

    Does NOT transition state.  Records ``apply_started_at`` and emits an audit event.
    """
    return await service.mark_apply_started(run_id, credentials.credentials)


@router.post(
    "/remediation-runs/{run_id}/apply-result",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_200_OK,
    summary="[GitHub Actions] Report apply result for an APPLYING remediation run",
    dependencies=[],  # OIDC auth — no user session required.
)
async def report_iac_remediation_apply_result(
    run_id: int,
    body: ApplyResultPayload,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_oidc_bearer)],
    service: Annotated[IacRemediationApplyService, Depends(_get_iac_remediation_apply_service)],
) -> IacRemediationRunResponse:
    """
    Called by the GitHub Actions apply workflow on success or failure.

    Authentication: GitHub Actions OIDC token (``Authorization: Bearer <id_token>``).
    No static secrets required.  The OIDC token claims are validated against trusted
    DB state (repository, commit SHA, workflow identity).

    Transitions APPLYING → APPLIED (success) or APPLYING → FAILED (failure).
    Only safe, sanitized metadata is persisted.  No Terraform state, plan JSON,
    credentials, or OIDC tokens are stored.

    Idempotent: repeated calls for an already-resolved run return the current state.
    """
    return await service.report_apply_result(run_id, credentials.credentials, body)
