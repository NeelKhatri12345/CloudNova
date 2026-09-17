"""API Routes Package"""
from fastapi import APIRouter

from app.api import (
    auth,
    cost,
    dashboard,
    health,
    users,
    aws_accounts,
    inventory,
    metrics,
    intelligence,
    optimization,
    approvals,
    audit,
    savings,
    terraform,
    terraform_oidc,
)

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(aws_accounts.router)
api_router.include_router(inventory.router)
api_router.include_router(cost.router)
api_router.include_router(metrics.router)
api_router.include_router(intelligence.router)
api_router.include_router(optimization.router)
api_router.include_router(dashboard.router)
api_router.include_router(approvals.router)
api_router.include_router(audit.router)
api_router.include_router(savings.router)
api_router.include_router(terraform.router)
api_router.include_router(terraform_oidc.router)
