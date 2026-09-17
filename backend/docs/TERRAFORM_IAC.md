# Terraform / IaC remediation architecture

## Human approval anchor

`ApprovalRequest` remains the human authorization record (pending → approved → …).

## IaC remediation workflow

```
ApprovalRequest (APPROVED)
        ↓
IacRemediationRun (GENERATING → …)
        ↓
(future) GitHub branch / PR / plan / merge / apply
```

Phase **3B-1** creates `IacRemediationRun` rows in `GENERATING` only. It does **not**:

- create GitHub branches, commits, or pull requests
- run Terraform apply or mutate AWS resources
- dispatch GitHub Actions

Direct AWS execution via `ExecutionService` remains a separate path and is unchanged.

## State machine

Non-terminal states progress through PR/plan/merge/apply stages in later phases. Terminal states: `plan_failed`, `applied`, `failed`.

Transitions are enforced in `iac_remediation_state_machine` and applied only through `IacRemediationService` (not arbitrary API status updates).
