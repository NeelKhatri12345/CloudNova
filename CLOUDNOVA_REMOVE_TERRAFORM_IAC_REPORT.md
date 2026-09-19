# CloudNova Terraform / GitHub IaC Removal Report

## Architecture / removal plan (Phase 0)

CloudNova’s Terraform path was a parallel execution lane on top of the existing approval + AWS execution stack:

- **Bindings & index**: `TerraformBinding`, `terraform_resource_index`, S3 state reader, management detection.
- **Change/plan**: HCL editor, change generation, isolated `terraform` CLI, plan safety validator.
- **Remediation runs**: `IacRemediationRun` state machine, GitHub App (JWT, installation tokens, PR/merge/dispatch), OIDC apply callbacks.
- **Approval fork**: `execution_mode` (`direct_aws` vs `terraform_iac`) in `ApprovalRequest`.

**Preserved (unchanged intent):** IAM/STS → inventory → CloudWatch → Cost Explorer → recommendations → human approval → `ExecutionService` → audit → savings measurement.

**Removed:** All of the above Terraform/GitHub lanes; approvals always transition `APPROVED → EXECUTING → EXECUTED|FAILED` via `execute_approval_request_background`.

---

## 1. Files / modules removed

### Backend (application code)

- API: `app/api/terraform.py`, `app/api/terraform_oidc.py`
- Schemas: `app/schemas/terraform.py`, `app/schemas/iac_remediation.py`
- Models: `terraform_binding.py`, `terraform_resource_index.py`, `iac_remediation_run.py`, `approval_execution_mode_type.py`
- Repositories: `terraform_binding_repository.py`, `terraform_resource_index_repository.py`, `iac_remediation_run_repository.py`
- Services: entire `app/services/terraform/` tree, all `iac_remediation_*` services, `terraform_*` services, `github_terraform_connection_service.py`, `approval_execution.py`
- Integrations: `app/integrations/github/` (GitHub App, client, OIDC verifier)
- Docs: `backend/docs/TERRAFORM_IAC.md`
- Tests/fixtures: all `test_*terraform*`, `test_*iac*`, `test_*github*`, `tests/fixtures/terraform/`, integration Terraform CLI pipeline
- Repo extras: `.github/workflows/cloudnova-remediation-apply.yml`, `.cloudnova/gate/`, `templates/customer-repo/`, Phase 3D-2C markdown reports

### Frontend

- `TerraformBindingPanel.tsx`, `ApprovalRemediationPanel.tsx`, `useTerraformBindings.ts`, `terraformBindingMessages.ts`
- Terraform/IaC types and UI from `RecommendationsPage.tsx`, `AccountsPage.tsx`, `types/api.ts`, `useApprovals.ts`

---

## 2. Files modified (high level)

| Area | Change |
|------|--------|
| `approval_service.py` | Always direct AWS path on approve; no remediation |
| `approval_request.py` / `schemas/approval.py` | Dropped `execution_mode`, `iac_remediation_run` |
| `enums.py` | Removed `ApprovalExecutionMode`, Terraform/IaC run enums; **kept** legacy `AuditAction` values for historical logs |
| `api/__init__.py` | Unregistered Terraform routers |
| `config.py` / `.env.example` | Removed GitHub/Terraform settings |
| Frontend approvals UX | Request/approve/reject only; no execution method selector |
| Tests | `test_approval_direct_aws_only.py`, updated `test_approvals.py`, `test_e2e_execution.py`, `test_audit_log_action_column.py` |

---

## 3. Database migration

**New revision:** `backend/alembic/versions/0018_remove_terraform_iac.py` (revises `0017`)

- Drops `iac_remediation_runs`, `terraform_resource_index`, `terraform_bindings`
- Drops `approval_requests.execution_mode`
- Downgrade: intentionally not supported

Historical migrations `0007`–`0017` are **unchanged**.

---

## 4–5. Functionality removed

- **Terraform:** bindings, state index, CLI/plan, change generation, management status API, all remediation run lifecycle.
- **GitHub:** App auth, source reads, PR/branch/commit, merge polling, workflow dispatch, OIDC apply routes.

---

## 6. Approval flow after cleanup

1. Create approval (rule, resource, evidence) — **no execution mode**.
2. Approve → `APPROVED` → `EXECUTING` → background `ExecutionService` (same as former `direct_aws`).
3. Reject / state machine / locking / retest rules unchanged.

---

## 7. Direct AWS execution

`ExecutionService`, executor registry, feature flag `ENABLE_AWS_MUTATIONS`, validation, audit, savings — **not modified** except removal of Terraform branches from approval.

---

## 8–11. Validation results

| Check | Result |
|-------|--------|
| Backend unit tests | **667 passed** |
| Frontend `tsc` | **OK** |
| Frontend `npm run build` | **OK** |
| Alembic `upgrade head` | **Not run here** — local `.env` missing `SECRET_KEY` / `DATABASE_URL` / `REDIS_URL`. Run inside Docker Compose or full `.env`, then `alembic upgrade head`. |

---

## 12. Remaining Terraform/GitHub references

| Class | Examples | Why |
|-------|----------|-----|
| **A — Historical migrations** | `0007`–`0017`, `0018` downgrade message | Must not rewrite applied history |
| **B — Audit enum values** | `TERRAFORM_BINDING_*`, `IAC_REMEDIATION_*` in `AuditAction` | Old `audit_logs` rows may use these strings |
| **C — CI / repo hosting** | `.github/workflows/ci.yml` | Unrelated GitHub Actions for the CloudNova repo itself |
| **D — User `.env`** | `GITHUB_APP_*` in `backend/.env` (gitignored) | Not committed; remove manually from your local env |

No active `/api/v1/terraform/*` routes remain (verified by `test_openapi_has_no_terraform_routes`).

---

## 13. Blockers

- None for code/tests/build.
- **Operational:** Apply migration `0018` on each database before deploying this backend build.
- **Optional:** Strip obsolete `GITHUB_APP_*` keys from your local `backend/.env` (not required for runtime after this change).
