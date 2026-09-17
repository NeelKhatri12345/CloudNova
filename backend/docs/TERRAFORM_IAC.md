# Terraform / IaC remediation architecture

CloudNova orchestrates approval, plan, merge detection, and **GitHub Actions** Terraform apply. The CloudNova backend does **not** run `terraform apply` and does **not** store long-lived AWS credentials.

## Workflow overview

```
ApprovalRequest (APPROVED)
    → IacRemediationRun
    → Terraform change generation → GitHub PR
    → Terraform plan (CloudNova) → PLAN_PASSED
    → Human review → merge PR on GitHub
    → check_merge → APPLYING
    → workflow_dispatch (ref = default_branch)
    → GitHub Actions → OIDC → AWS IAM role
    → terraform init / plan / safety gate / apply
    → OIDC callback → APPLIED | FAILED
```

## Human gates

- CloudNova does **not** merge PRs or auto-approve optimizations.
- Real apply is enabled only for rule **`ebs_gp2_to_gp3`**.

## Dispatch and exact commit

When a remediation PR is merged, CloudNova:

1. Verifies the PR is merged and `merged_commit_sha` is known.
2. Verifies **`TerraformBinding.default_branch` HEAD** equals `merged_commit_sha` (fail closed if not).
3. Dispatches GitHub Actions `workflow_dispatch` with **`ref = default_branch`** (not the 40-character SHA).
4. The workflow checks out **`inputs.merged_commit_sha`** and verifies `git rev-parse HEAD`.

IAM trust policies **cannot** pin an individual merge commit. CloudNova binds apply to the exact commit via `merged_commit_sha` and OIDC claim **`sha`**.

## GitHub Actions OIDC (callbacks)

Workflow job uses:

```yaml
environment: cloudnova-remediation
permissions:
  id-token: write
  contents: read
```

Callbacks use audience **`cloudnova-terraform-apply`** (separate from AWS `sts.amazonaws.com`).

CloudNova validates:

- `repository` == run `repository_identifier`
- `sha` == run `merged_commit_sha`
- `workflow_ref` references `cloudnova-remediation-apply.yml`
- `event_name` == `workflow_dispatch` (when present)
- Job environment matches `cloudnova-remediation` (`sub` or `environment` claim)

OIDC routes live on a **separate API router** without user JWT (see `app.api.terraform_oidc`).

## Apply execution context (AWS role)

The workflow must **not** use `vars.CLOUDNOVA_APPLY_ROLE_ARN` or other static repo variables for the apply role.

After OIDC authentication, the workflow calls:

`POST /api/v1/terraform/remediation-runs/{id}/apply-execution-context`

CloudNova returns `apply_role_arn` from the **`TerraformBinding`** linked to the remediation run. Callers cannot substitute an arbitrary role.

Configure `TerraformBinding.apply_role_arn` and `CLOUDNOVA_PUBLIC_API_URL` on the CloudNova server.

## IAM trust policy (AWS)

Because the job uses `environment: cloudnova-remediation`, the OIDC **`sub`** claim uses the **environment** form, not `repo:ORG/REPO:ref:refs/heads/...`.

**Classic `sub` example:**

```json
"token.actions.githubusercontent.com:sub": "repo:ORG/REPO:environment:cloudnova-remediation"
```

**Immutable `sub` (repos created after 2026-07-15 or opted in):** use your repository’s actual subject format, e.g.

`repo:ORG@OWNER_ID/REPO@REPO_ID:environment:cloudnova-remediation`

Do not invent owner/repository IDs in documentation—read them from a sample OIDC token or GitHub settings.

Additional AWS condition keys (see AWS IAM GitHub OIDC mapping):

- `token.actions.githubusercontent.com:aud` = `sts.amazonaws.com`
- `token.actions.githubusercontent.com:repository` or `repository_id`
- `token.actions.githubusercontent.com:environment` = `cloudnova-remediation`
- `token.actions.githubusercontent.com:workflow` = workflow `name:` from YAML
- `token.actions.githubusercontent.com:ref` = `refs/heads/<default_branch>` (branch ref from dispatch, not commit SHA)

CloudNova does not provision customer IAM roles. Customers create the OIDC provider and role trust policy.

## Minimum IAM permissions (`ebs_gp2_to_gp3`)

Terraform apply for gp2→gp3 on `aws_ebs_volume` typically requires:

- `ec2:ModifyVolume`, `ec2:DescribeVolumes` (and tag read if your modules use tags)
- S3 permissions for the configured Terraform state backend (`state_s3_*` on the binding): `s3:GetObject`, `s3:PutObject`, `s3:ListBucket` on the state bucket/prefix

Do **not** attach `AdministratorAccess` to the apply role.

## Plan safety gate (customer repository)

Before apply, the workflow runs:

```
terraform plan -out=tfplan
terraform show -json tfplan
python3 .cloudnova/gate/plan_safety_gate.py --rule ebs_gp2_to_gp3 --address <terraform_address> --plan-json ...
terraform apply -auto-approve -no-color
```

Copy `templates/customer-repo/.cloudnova/gate/plan_safety_gate.py` into each Terraform repository. If the gate file is missing, the workflow **fails closed**.

## State and secrets

- Terraform state remains in the customer backend; CloudNova does not store state, plan JSON, or raw logs.
- Callbacks store only sanitized summaries and safe metadata.

## State machine

Terminal states: `plan_failed`, `applied`, `failed`. Transitions are enforced in `iac_remediation_state_machine`.
