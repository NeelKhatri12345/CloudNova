"""
Terraform IaC remediation callbacks authenticated via GitHub Actions OIDC.

No user JWT — separate from app.api.terraform router.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db_session
from app.schemas.iac_remediation import (
    IacRemediationApplyExecutionContextResponse,
    IacRemediationApplyResultRequest,
    IacRemediationRunResponse,
)
from app.services.iac_remediation_apply_service import (
    ApplyResultPayload,
    IacRemediationApplyService,
)

router = APIRouter(prefix="/terraform", tags=["Terraform OIDC"])
_oidc_bearer = HTTPBearer(scheme_name="GitHubActionsOIDC", auto_error=True)


async def _get_iac_remediation_apply_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> IacRemediationApplyService:
    return IacRemediationApplyService(session)


@router.post(
    "/remediation-runs/{run_id}/apply-execution-context",
    response_model=IacRemediationApplyExecutionContextResponse,
    status_code=status.HTTP_200_OK,
    summary="[GitHub Actions] Fetch trusted apply execution context (incl. apply_role_arn)",
)
async def get_iac_remediation_apply_execution_context(
    run_id: int,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_oidc_bearer)],
    service: Annotated[IacRemediationApplyService, Depends(_get_iac_remediation_apply_service)],
) -> IacRemediationApplyExecutionContextResponse:
    return await service.get_apply_execution_context(run_id, credentials.credentials)


@router.post(
    "/remediation-runs/{run_id}/apply-started",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_200_OK,
    summary="[GitHub Actions] Record apply-started for an APPLYING remediation run",
)
async def notify_iac_remediation_apply_started(
    run_id: int,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_oidc_bearer)],
    service: Annotated[IacRemediationApplyService, Depends(_get_iac_remediation_apply_service)],
) -> IacRemediationRunResponse:
    return await service.mark_apply_started(run_id, credentials.credentials)


@router.post(
    "/remediation-runs/{run_id}/apply-result",
    response_model=IacRemediationRunResponse,
    status_code=status.HTTP_200_OK,
    summary="[GitHub Actions] Report apply result for an APPLYING remediation run",
)
async def report_iac_remediation_apply_result(
    run_id: int,
    body: IacRemediationApplyResultRequest,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_oidc_bearer)],
    service: Annotated[IacRemediationApplyService, Depends(_get_iac_remediation_apply_service)],
) -> IacRemediationRunResponse:
    payload = ApplyResultPayload(
        success=body.success,
        summary=body.summary,
        applied_commit_sha=body.applied_commit_sha,
        error_code=body.error_code,
        error_message=body.error_message,
    )
    return await service.report_apply_result(run_id, credentials.credentials, payload)
