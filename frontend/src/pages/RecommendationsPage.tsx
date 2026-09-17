import React, { useState, useMemo, useCallback } from 'react'
import {
  useAwsAccounts,
  useOptimizationFindings,
  useApprovals,
  useCreateApprovalRequest,
  useApproveRequest,
  useRejectRequest,
  useAuditLogs,
  useSavingsMeasurements,
} from '@hooks/index'
import { getApiErrorMessage } from '@/utils/apiError'
import { apiClient } from '@/services/api'
import type {
  OptimizationFinding,
  FindingSeverity,
  ApprovalRequestResponse,
  ApprovalExecutionMode,
  AuditLogResponse,
  SavingsMeasurementResponse,
} from '@/types/api'
import { TERRAFORM_IAC_APPROVAL_RULES } from '@/types/api'
import ApprovalRemediationPanel from '@components/ApprovalRemediationPanel'
import {
  Card,
  Button,
  Badge,
  Input,
  Select,
  FilterToolbar,
  MetricCard,
  EmptyState,
  DataTable,
  DataTableHead,
  DataTableBody,
  DataTableRow,
  DataTableCell,
} from '@components/ui'

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const SEVERITY_ORDER: Record<FindingSeverity, number> = {
  critical: 0, high: 1, medium: 2, low: 3, info: 4,
}

const SEVERITY_VARIANTS: Record<FindingSeverity, 'error' | 'warning' | 'info' | 'neutral'> = {
  critical: 'error', high: 'error', medium: 'warning', low: 'info', info: 'neutral',
}

const SEVERITY_LABELS: Record<FindingSeverity, string> = {
  critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low', info: 'Info',
}

const CONFIDENCE_VARIANTS: Record<string, 'success' | 'warning' | 'info' | 'neutral'> = {
  high: 'success', medium: 'warning', low: 'info', insufficient_data: 'neutral',
}

const CONFIDENCE_LABELS: Record<string, string> = {
  high: 'High confidence', medium: 'Medium confidence',
  low: 'Low confidence', insufficient_data: 'Insufficient data',
}

const STATUS_VARIANTS: Record<string, 'success' | 'warning' | 'info' | 'error' | 'neutral' | 'purple'> = {
  pending: 'warning',
  approved: 'purple',
  rejected: 'neutral',
  executing: 'info',
  executed: 'success',
  failed: 'error',
}

const STATUS_LABELS: Record<string, string> = {
  pending: 'Pending Approval',
  approved: 'Approved',
  rejected: 'Rejected',
  executing: 'Executing',
  executed: 'Executed',
  failed: 'Failed',
}

function executionModeLabel(mode?: ApprovalExecutionMode): string {
  return mode === 'terraform_iac' ? 'Terraform + GitHub PR' : 'Direct AWS'
}

function isTerraformApproval(req: ApprovalRequestResponse): boolean {
  return req.execution_mode === 'terraform_iac'
}

const AUDIT_ACTION_LABELS: Record<string, string> = {
  request_approval: 'Approval Requested',
  approve: 'Approved',
  reject: 'Rejected',
  execute_start: 'Execution Started',
  execute_success: 'Execution Completed',
  execute_failure: 'Execution Failed',
}

const AUDIT_ACTION_VARIANTS: Record<string, 'warning' | 'purple' | 'neutral' | 'info' | 'success' | 'error'> = {
  request_approval: 'warning',
  approve: 'purple',
  reject: 'neutral',
  execute_start: 'info',
  execute_success: 'success',
  execute_failure: 'error',
}

const SERVICE_BADGE: Record<string, 'warning' | 'info' | 'success' | 'error' | 'purple' | 'neutral'> = {
  ec2: 'warning', ebs: 'warning', lambda: 'error', ecs: 'warning', eks: 'warning',
  rds: 'info', elasticache: 'info', dynamodb: 'info',
  s3: 'success', cloudfront: 'success',
  vpc: 'purple', networking: 'purple', 'security-group': 'purple',
}

function serviceBadge(svc: string): 'warning' | 'info' | 'success' | 'error' | 'purple' | 'neutral' {
  return SERVICE_BADGE[svc.toLowerCase()] ?? 'neutral'
}

function fmtSavings(val: number | null | undefined, currency: string | null | undefined): string {
  if (val == null) return '—'
  const sym = currency === 'USD' ? '$' : (currency ?? '')
  return `${sym}${Number(val).toFixed(2)}/mo`
}

function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleString()
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function EvidencePanel({ evidence }: { evidence: Record<string, unknown> }) {
  const entries = Object.entries(evidence)
  if (entries.length === 0) {
    return <p className="text-xs text-[var(--cn-text-muted)]">No evidence data available.</p>
  }
  return (
    <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2 mt-1">
      {entries.map(([k, v]) => (
        <div key={k} className="flex flex-col gap-0.5">
          <dt className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
            {k.replace(/_/g, ' ')}
          </dt>
          <dd className="text-xs font-mono text-[var(--cn-text-secondary)] break-all">
            {v === null || v === undefined ? '—' : String(v)}
          </dd>
        </div>
      ))}
    </dl>
  )
}

// Inline status chip for the finding card's action column
function ApprovalStatusChip({ approval }: { approval: ApprovalRequestResponse }) {
  const isExecuting = approval.status === 'executing'
  return (
    <div className="flex flex-col items-end gap-1">
      <Badge variant={STATUS_VARIANTS[approval.status]}>
        <span className={isExecuting ? 'flex items-center gap-1' : ''}>
          {isExecuting && <span className="inline-block w-1.5 h-1.5 rounded-full bg-sky-400 animate-pulse" />}
          {STATUS_LABELS[approval.status]}
        </span>
      </Badge>
      {approval.status === 'executed' && (
        <span className="text-[10px] text-emerald-400 font-mono">
          Completed {fmtDate(approval.approved_at)}
        </span>
      )}
      {approval.status === 'failed' && (
        <span className="text-[10px] text-red-400 font-mono">
          Failed — check audit log
        </span>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Finding Card
// ---------------------------------------------------------------------------

interface FindingCardProps {
  finding: OptimizationFinding
  approval?: ApprovalRequestResponse
  onRequestApproval: () => void
  isRequesting: boolean
  requestError: string | null
  allowRetest: boolean
}

function FindingCard({ finding: f, approval, onRequestApproval, isRequesting, requestError, allowRetest }: FindingCardProps) {
  const [expanded, setExpanded] = useState(false)
  const hasSavings = f.estimated_monthly_savings != null
  const isInsufficient = f.confidence === 'insufficient_data'

  const terraformInProgress =
    approval &&
    isTerraformApproval(approval) &&
    approval.status === 'approved' &&
    approval.iac_remediation_run &&
    !['applied', 'failed', 'plan_failed'].includes(approval.iac_remediation_run.status)

  const hasActiveApproval = approval &&
    (approval.status === 'pending' ||
      approval.status === 'executing' ||
      approval.status === 'executed' ||
      terraformInProgress)

  const renderAction = () => {
    if (!approval) {
      return (
        <Button
          variant="primary"
          size="sm"
          onClick={onRequestApproval}
          loading={isRequesting}
          disabled={isRequesting}
          title="Submit this finding for human approval before execution"
        >
          Request Approval
        </Button>
      )
    }

    const isTerminal = approval.status === 'executed' || approval.status === 'failed' || approval.status === 'rejected'

    if (isTerminal && allowRetest) {
      return (
        <div className="flex items-center gap-2">
          <ApprovalStatusChip approval={approval} />
          <Button
            variant="secondary"
            size="sm"
            onClick={onRequestApproval}
            loading={isRequesting}
            disabled={isRequesting}
            title="Create a NEW approval request for this finding"
          >
            Request Approval Again
          </Button>
        </div>
      )
    }

    return <ApprovalStatusChip approval={approval} />
  }

  return (
    <Card hover>
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
        {/* Left: finding details */}
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant={serviceBadge(f.service)}>{f.service.toUpperCase()}</Badge>
            <Badge variant={SEVERITY_VARIANTS[f.severity]}>{SEVERITY_LABELS[f.severity]}</Badge>
            <Badge variant={CONFIDENCE_VARIANTS[f.confidence]}>{CONFIDENCE_LABELS[f.confidence]}</Badge>
            <Badge variant="neutral">{f.region}</Badge>
            {hasActiveApproval && (
              <Badge variant={STATUS_VARIANTS[approval!.status]}>
                {STATUS_LABELS[approval!.status]}
              </Badge>
            )}
          </div>

          <h3 className="text-sm font-semibold text-[var(--cn-text)] leading-snug">{f.title}</h3>
          <p className="text-sm text-[var(--cn-text-secondary)] leading-relaxed">{f.reason}</p>

          <div className="flex flex-wrap gap-3 text-xs text-[var(--cn-text-muted)]">
            <span className="font-mono break-all">{f.resource_id}</span>
            <span>·</span>
            <span className="font-mono">{f.resource_type}</span>
          </div>

          <div className="flex items-start gap-1.5 pt-0.5">
            <span className="text-indigo-400 shrink-0 mt-0.5">→</span>
            <p className="text-xs text-[var(--cn-text-secondary)]">{f.recommended_action}</p>
          </div>

          {isInsufficient && (
            <div className="px-3 py-2 rounded-md bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-xs text-amber-400">
              ⚠ <strong>insufficient_data</strong> — metrics or cost data unavailable during analysis.
            </div>
          )}

          {requestError && (
            <div className="px-3 py-2 rounded-md bg-red-500/10 border border-red-500/30 text-xs text-red-400">
              {requestError}
            </div>
          )}
        </div>

        {/* Right: savings + action */}
        <div className="flex flex-row lg:flex-col items-center lg:items-end justify-between lg:justify-start gap-3 shrink-0 lg:min-w-[150px]">
          <div className="text-right">
            <div className={`text-base font-semibold font-mono whitespace-nowrap tabular-nums ${hasSavings ? 'text-emerald-400' : 'text-[var(--cn-text-muted)] text-sm'}`}>
              {hasSavings ? `+${fmtSavings(f.estimated_monthly_savings, f.currency)}` : 'savings: —'}
            </div>
            {hasSavings && (
              <div className="text-[10px] text-[var(--cn-text-muted)]">est. monthly savings</div>
            )}
          </div>
          <div className="flex flex-col gap-2 items-end">
            {renderAction()}
            <Button variant="ghost" size="sm" onClick={() => setExpanded(v => !v)}>
              {expanded ? 'Hide evidence' : 'View evidence'}
            </Button>
          </div>
        </div>
      </div>

      {expanded && (
        <div className="mt-4 pt-4 border-t border-[var(--cn-border)]">
          <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider mb-2">Evidence</p>
          <EvidencePanel evidence={f.evidence} />
        </div>
      )}
    </Card>
  )
}

// ---------------------------------------------------------------------------
// Approval Review Card (Pending tab)
// ---------------------------------------------------------------------------

const MEASUREMENT_STATUS_LABELS: Record<string, string> = {
  awaiting_data: 'Awaiting AWS cost data',
  measuring: 'Measuring',
  measured: 'Measured',
  insufficient_data: 'Insufficient data',
  failed: 'Measurement failed',
  not_applicable: 'Not applicable',
}

function SavingsMeasurementSnippet({
  measurement,
}: {
  measurement?: SavingsMeasurementResponse
}) {
  if (!measurement) return null
  const statusLabel = MEASUREMENT_STATUS_LABELS[measurement.measurement_status] ?? measurement.measurement_status
  const basisLabel =
    measurement.measurement_basis === 'service_region_allocated'
      ? 'Service-region allocated'
      : measurement.measurement_basis === 'service_region_level'
        ? 'Service-region pool'
        : null

  return (
    <div className="px-3 py-2 rounded-md bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-xs space-y-1">
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-[var(--cn-text-muted)]">
        <span>Measurement: <strong className="text-[var(--cn-text-secondary)]">{statusLabel}</strong></span>
        {basisLabel && <span>Basis: {basisLabel}</span>}
      </div>
      {measurement.measurement_status === 'measured' && measurement.realized_savings_monthly != null ? (
        <div className={`font-mono ${measurement.realized_savings_monthly >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
          Realized: {measurement.realized_savings_monthly >= 0 ? '+' : ''}{fmtSavings(measurement.realized_savings_monthly, measurement.currency)}
        </div>
      ) : (
        <div className="text-[var(--cn-text-muted)]">Realized savings: not yet measured</div>
      )}
    </div>
  )
}

function ApprovalReviewCard({
  req,
  measurement,
  onApprove,
  onReject,
  onViewDetails,
}: {
  req: ApprovalRequestResponse
  measurement?: SavingsMeasurementResponse
  onApprove: () => void
  onReject: () => void
  onViewDetails: () => void
}) {
  const isPending = req.status === 'pending'
  const isDirectExecuting = req.status === 'executing' && !isTerraformApproval(req)
  const isTerraformActive =
    isTerraformApproval(req) &&
    req.status === 'approved' &&
    req.iac_remediation_run &&
    !['applied', 'failed', 'plan_failed'].includes(req.iac_remediation_run.status)

  return (
    <Card>
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
        <div className="min-w-0 flex-1 space-y-2">
          {/* Status + badges row */}
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant={STATUS_VARIANTS[req.status]}>
              <span className={isDirectExecuting || isTerraformActive ? 'flex items-center gap-1.5' : ''}>
                {(isDirectExecuting || isTerraformActive) && (
                  <span className="inline-block w-1.5 h-1.5 rounded-full bg-sky-400 animate-pulse" />
                )}
                {STATUS_LABELS[req.status]}
              </span>
            </Badge>
            <Badge variant="neutral">{req.rule_id}</Badge>
            <Badge variant="neutral">{req.region}</Badge>
            <Badge variant="neutral">{executionModeLabel(req.execution_mode)}</Badge>
          </div>

          {/* Resource */}
          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">Resource</p>
            <p className="text-xs font-mono text-white break-all mt-0.5">{req.resource_id}</p>
            <p className="text-[11px] text-[var(--cn-text-muted)]">{req.resource_type}</p>
          </div>

          {/* Meta row */}
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-[var(--cn-text-muted)]">
            <span>
              Requested by{' '}
              <strong className="text-[var(--cn-text-secondary)]">
                {req.requester?.username || `User #${req.requester_id}`}
              </strong>
            </span>
            <span>·</span>
            <span>{fmtDate(req.created_at)}</span>
          </div>

          {/* Rejection reason (if rejected) */}
          {req.status === 'rejected' && req.rejection_reason && (
            <div className="px-3 py-2 rounded-md bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-xs text-[var(--cn-text-secondary)]">
              <span className="font-semibold text-[var(--cn-text-muted)]">Rejection reason: </span>
              {req.rejection_reason}
            </div>
          )}

          {/* Execution result (if executed/failed) */}
          {(req.status === 'executed' || req.status === 'failed') && req.execution_result && (
            <div className={`px-3 py-2 rounded-md border text-xs ${req.status === 'executed' ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400' : 'bg-red-500/10 border-red-500/30 text-red-400'}`}>
              {req.status === 'executed'
                ? `Completed at ${fmtDate((req.execution_result as any).executed_at)}`
                : `Failed: ${(req.execution_result as any).error || 'Unknown error'}`}
            </div>
          )}
          {req.status === 'executed' && <SavingsMeasurementSnippet measurement={measurement} />}
        </div>

        {/* Right: savings + actions */}
        <div className="flex flex-row lg:flex-col items-center lg:items-end justify-between lg:justify-start gap-3 shrink-0 lg:min-w-[150px]">
          <div className="text-right">
            <div className="text-base font-semibold font-mono whitespace-nowrap tabular-nums text-emerald-400">
              {req.estimated_savings != null ? `+${fmtSavings(req.estimated_savings, req.currency)}` : '—'}
            </div>
            {req.estimated_savings != null && (
              <div className="text-[10px] text-[var(--cn-text-muted)]">est. monthly savings</div>
            )}
          </div>

          <div className="flex flex-col gap-2 items-end">
            {isPending && (
              <div className="flex gap-2">
                <Button variant="danger" size="sm" onClick={onReject}>Reject</Button>
                <Button variant="primary" size="sm" onClick={onApprove}>Approve</Button>
              </div>
            )}
            {isDirectExecuting && (
              <div className="flex items-center gap-1.5 text-xs text-sky-400 font-medium">
                <span className="w-1.5 h-1.5 rounded-full bg-sky-400 animate-pulse" />
                Live AWS mutation…
              </div>
            )}
            {isTerraformActive && req.iac_remediation_run && (
              <div className="text-xs text-indigo-300 font-medium">
                Remediation: {req.iac_remediation_run.status.replace(/_/g, ' ').toUpperCase()}
              </div>
            )}
            <Button variant="ghost" size="sm" onClick={onViewDetails}>
              View Details
            </Button>
          </div>
        </div>
      </div>
    </Card>
  )
}

// ---------------------------------------------------------------------------
// Details Modal
// ---------------------------------------------------------------------------

function ApprovalDetailsModal({
  req,
  accountId,
  onClose,
}: {
  req: ApprovalRequestResponse
  accountId: number
  onClose: () => void
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
      <div
        className="cn-card max-w-lg w-full border border-[var(--cn-border-hover)] bg-[var(--cn-bg-card)]/98 shadow-2xl !p-0 overflow-hidden"
        onClick={e => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-[var(--cn-border)]">
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-semibold text-white">Approval Request Details</h3>
            <Badge variant={STATUS_VARIANTS[req.status]}>{STATUS_LABELS[req.status]}</Badge>
          </div>
          <button
            onClick={onClose}
            className="text-[var(--cn-text-muted)] hover:text-white transition-colors text-lg leading-none cursor-pointer"
          >
            ✕
          </button>
        </div>

        {/* Body */}
        <div className="px-5 py-4 space-y-4 max-h-[70vh] overflow-y-auto">
          {/* Rule / action */}
          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">Rule / Action</p>
            <p className="text-sm font-mono text-indigo-300 mt-0.5">{req.rule_id}</p>
          </div>

          {/* Resource */}
          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">Resource</p>
            <p className="text-xs font-mono text-white break-all mt-0.5">{req.resource_id}</p>
            <p className="text-[11px] text-[var(--cn-text-muted)]">{req.resource_type} · {req.region}</p>
          </div>

          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">Execution Method</p>
            <p className="text-sm text-[var(--cn-text-secondary)] mt-0.5">{executionModeLabel(req.execution_mode)}</p>
          </div>

          {/* Impact */}
          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">Estimated Impact</p>
            <p className={`text-sm font-mono mt-0.5 ${req.estimated_savings != null ? 'text-emerald-400' : 'text-[var(--cn-text-muted)]'}`}>
              {req.estimated_savings != null ? `+${fmtSavings(req.estimated_savings, req.currency)} savings/mo` : 'Not available'}
            </p>
          </div>

          {/* Requester */}
          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">Requested by</p>
            <p className="text-xs text-[var(--cn-text-secondary)] mt-0.5">
              {req.requester ? `${req.requester.username} (${req.requester.email})` : `User #${req.requester_id}`}
              {' '}· {fmtDate(req.created_at)}
            </p>
          </div>

          {/* Approver (if set) */}
          {req.approver_id && (
            <div>
              <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
                {req.status === 'rejected' ? 'Rejected by' : 'Approved by'}
              </p>
              <p className="text-xs text-[var(--cn-text-secondary)] mt-0.5">
                {req.approver ? `${req.approver.username} (${req.approver.email})` : `User #${req.approver_id}`}
                {' '}· {fmtDate(req.approved_at ?? req.rejected_at)}
              </p>
            </div>
          )}

          {/* Rejection reason */}
          {req.rejection_reason && (
            <div>
              <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">Rejection Reason</p>
              <p className="text-xs text-[var(--cn-text-secondary)] mt-0.5 leading-relaxed">{req.rejection_reason}</p>
            </div>
          )}

          {isTerraformApproval(req) && req.iac_remediation_run && accountId > 0 && (
            <ApprovalRemediationPanel accountId={accountId} summary={req.iac_remediation_run} />
          )}

          {/* Direct AWS execution result */}
          {!isTerraformApproval(req) && req.execution_result && (() => {
            const res = req.execution_result as any;
            const isSuccess = res.success;
            const isDryRun = res.dry_run;
            
            return (
              <div className="space-y-2.5 bg-[var(--cn-bg-surface-elevated)] rounded-md border border-[var(--cn-border)] p-3">
                <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">Execution</p>
                
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div>
                    <span className="text-[var(--cn-text-muted)]">Mode:</span>
                    <div className="mt-0.5">
                      <Badge variant={isDryRun ? "neutral" : "info"}>
                        {isDryRun ? "Dry Run (Simulated)" : "Live AWS Mutation"}
                      </Badge>
                    </div>
                  </div>
                  <div>
                    <span className="text-[var(--cn-text-muted)]">Status:</span>
                    <div className="mt-0.5">
                      <Badge variant={isSuccess ? "success" : "error"}>
                        {isSuccess ? "SUCCESS" : "FAILED"}
                      </Badge>
                    </div>
                  </div>
                  {res.action && (
                    <div>
                      <span className="text-[var(--cn-text-muted)]">AWS Action:</span>
                      <p className="font-mono text-[var(--cn-text-secondary)] mt-0.5">{res.action}</p>
                    </div>
                  )}
                  {res.executed_at && (
                    <div>
                      <span className="text-[var(--cn-text-muted)]">Executed At:</span>
                      <p className="text-[var(--cn-text-secondary)] mt-0.5">{fmtDate(res.executed_at)}</p>
                    </div>
                  )}
                </div>
                
                {res.message && (
                  <div className="pt-1.5 border-t border-[var(--cn-border)] text-xs text-[var(--cn-text-secondary)] leading-relaxed">
                    <span className="font-semibold text-[var(--cn-text-muted)] block mb-0.5">Execution Message:</span>
                    {res.message}
                  </div>
                )}
                
                {res.error && (
                  <div className="pt-1.5 border-t border-[var(--cn-border)] text-xs text-red-400">
                    <span className="font-semibold text-[var(--cn-text-muted)] block mb-0.5">Failure Reason:</span>
                    {res.error}
                  </div>
                )}
              </div>
            );
          })()}

          {/* Evidence */}
          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider mb-1">Supporting Evidence</p>
            <div className="bg-[var(--cn-bg-surface-elevated)] rounded-md p-3">
              <EvidencePanel evidence={req.evidence} />
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-[var(--cn-border)] flex justify-end">
          <Button variant="secondary" size="sm" onClick={onClose}>Close</Button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Request approval (execution method)
// ---------------------------------------------------------------------------

function RequestApprovalModal({
  finding,
  onConfirm,
  onCancel,
  isLoading,
  error,
}: {
  finding: OptimizationFinding
  onConfirm: (mode: ApprovalExecutionMode) => void
  onCancel: () => void
  isLoading: boolean
  error: string | null
}) {
  const supportsTerraform = TERRAFORM_IAC_APPROVAL_RULES.has(finding.rule_id)
  const [mode, setMode] = useState<ApprovalExecutionMode>('direct_aws')

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
      <div className="cn-card max-w-md w-full border border-[var(--cn-border-hover)] bg-[var(--cn-bg-card)]/98 shadow-2xl !p-5">
        <h3 className="text-sm font-semibold text-white mb-1">Request Approval</h3>
        <p className="text-xs text-[var(--cn-text-secondary)] mb-4">
          Choose how this optimization should be executed after approval.
        </p>

        <div className="space-y-3 mb-4">
          <label className="flex gap-2 cursor-pointer text-xs">
            <input
              type="radio"
              name="execution_mode"
              checked={mode === 'direct_aws'}
              onChange={() => setMode('direct_aws')}
            />
            <span>
              <strong className="text-white block">Direct AWS</strong>
              <span className="text-[var(--cn-text-muted)]">Apply the optimization directly through AWS.</span>
            </span>
          </label>
          {supportsTerraform && (
            <label className="flex gap-2 cursor-pointer text-xs">
              <input
                type="radio"
                name="execution_mode"
                checked={mode === 'terraform_iac'}
                onChange={() => setMode('terraform_iac')}
              />
              <span>
                <strong className="text-white block">Terraform + GitHub PR</strong>
                <span className="text-[var(--cn-text-muted)]">
                  Generate a Terraform change and create a GitHub PR for review before applying.
                </span>
              </span>
            </label>
          )}
        </div>

        <div className="bg-[var(--cn-bg-surface-elevated)] rounded-md p-3 mb-4 text-xs space-y-1">
          <div className="flex justify-between gap-2">
            <span className="text-[var(--cn-text-muted)]">Rule</span>
            <span className="font-mono text-indigo-300">{finding.rule_id}</span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[var(--cn-text-muted)]">Method</span>
            <span className="text-white">{executionModeLabel(mode)}</span>
          </div>
        </div>

        {error && (
          <div className="px-3 py-2 rounded-md bg-red-500/10 border border-red-500/30 text-xs text-red-400 mb-3">
            {error}
          </div>
        )}

        <div className="flex justify-end gap-2.5">
          <Button variant="secondary" size="sm" onClick={onCancel} disabled={isLoading}>Cancel</Button>
          <Button variant="primary" size="sm" loading={isLoading} onClick={() => onConfirm(mode)}>
            Submit Request
          </Button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Approve Confirmation Modal
// ---------------------------------------------------------------------------

function ApproveModal({
  req,
  onConfirm,
  onCancel,
  isLoading,
  error,
}: {
  req: ApprovalRequestResponse
  onConfirm: () => void
  onCancel: () => void
  isLoading: boolean
  error: string | null
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
      <div className="cn-card max-w-md w-full border border-[var(--cn-border-hover)] bg-[var(--cn-bg-card)]/98 shadow-2xl !p-5">
        <h3 className="text-sm font-semibold text-white mb-1">Approve Optimization Request</h3>
        {isTerraformApproval(req) ? (
          <p className="text-xs text-indigo-300/90 mb-4 font-medium">
            This will start Terraform + GitHub PR remediation. AWS is not mutated directly from CloudNova.
          </p>
        ) : (
          <p className="text-xs text-amber-400/90 mb-4 font-medium">
            ⚠ You are approving direct AWS execution. This will trigger a live AWS mutation automatically.
          </p>
        )}

        {/* Details summary */}
        <div className="bg-[var(--cn-bg-surface-elevated)] rounded-md p-3 mb-4 space-y-2 text-xs">
          <div className="flex justify-between gap-2">
            <span className="text-[var(--cn-text-muted)]">Rule</span>
            <span className="font-mono text-indigo-300">{req.rule_id}</span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[var(--cn-text-muted)] shrink-0">Resource</span>
            <span className="font-mono text-white break-all text-right">{req.resource_id}</span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[var(--cn-text-muted)]">Type</span>
            <span className="font-mono text-[var(--cn-text-secondary)]">{req.resource_type}</span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[var(--cn-text-muted)]">Region</span>
            <span className="font-mono text-[var(--cn-text-secondary)]">{req.region}</span>
          </div>
          {req.estimated_savings != null && (
            <div className="flex justify-between gap-2">
              <span className="text-[var(--cn-text-muted)]">Est. Savings</span>
              <span className="font-mono text-emerald-400">+{fmtSavings(req.estimated_savings, req.currency)}/mo</span>
            </div>
          )}
          <div className="flex justify-between gap-2">
            <span className="text-[var(--cn-text-muted)]">Execution</span>
            <span className="text-white">{executionModeLabel(req.execution_mode)}</span>
          </div>
        </div>

        {error && (
          <div className="px-3 py-2 rounded-md bg-red-500/10 border border-red-500/30 text-xs text-red-400 mb-3">
            {error}
          </div>
        )}

        <div className="flex justify-end gap-2.5">
          <Button variant="secondary" size="sm" onClick={onCancel} disabled={isLoading}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="sm"
            loading={isLoading}
            disabled={isLoading}
            onClick={onConfirm}
          >
            Approve Request
          </Button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Reject Modal
// ---------------------------------------------------------------------------

const MAX_REASON_LENGTH = 1000

function RejectModal({
  req,
  reason,
  onReasonChange,
  onConfirm,
  onCancel,
  isLoading,
  error,
}: {
  req: ApprovalRequestResponse
  reason: string
  onReasonChange: (v: string) => void
  onConfirm: () => void
  onCancel: () => void
  isLoading: boolean
  error: string | null
}) {
  const trimmed = reason.trim()
  const isValid = trimmed.length >= 1 && trimmed.length <= MAX_REASON_LENGTH
  const charsLeft = MAX_REASON_LENGTH - reason.length

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
      <div className="cn-card max-w-md w-full border border-[var(--cn-border-hover)] bg-[var(--cn-bg-card)]/98 shadow-2xl !p-5">
        <h3 className="text-sm font-semibold text-white mb-1">Reject Approval Request</h3>
        <p className="text-xs text-[var(--cn-text-secondary)] mb-3">
          Rejecting <span className="font-mono text-white">{req.resource_id}</span> — rule <span className="font-mono text-indigo-300">{req.rule_id}</span>.
        </p>

        <div className="mb-1">
          <label className="block text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider mb-1">
            Rejection reason <span className="text-red-400">*</span>
          </label>
          <textarea
            className="w-full h-24 p-2.5 bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-white text-xs rounded-md focus:outline-none focus:border-indigo-500 resize-none transition-colors"
            placeholder="Explain why this action is being rejected…"
            value={reason}
            maxLength={MAX_REASON_LENGTH}
            onChange={e => onReasonChange(e.target.value)}
          />
          <div className="flex justify-between mt-0.5">
            <span className="text-[10px] text-[var(--cn-text-muted)]">Required · max {MAX_REASON_LENGTH} characters</span>
            <span className={`text-[10px] font-mono ${charsLeft < 100 ? 'text-amber-400' : 'text-[var(--cn-text-muted)]'}`}>
              {charsLeft} remaining
            </span>
          </div>
        </div>

        {error && (
          <div className="px-3 py-2 rounded-md bg-red-500/10 border border-red-500/30 text-xs text-red-400 mb-3">
            {error}
          </div>
        )}

        <div className="flex justify-end gap-2.5 mt-4">
          <Button variant="secondary" size="sm" onClick={onCancel} disabled={isLoading}>
            Cancel
          </Button>
          <Button
            variant="danger"
            size="sm"
            disabled={!isValid || isLoading}
            loading={isLoading}
            onClick={onConfirm}
          >
            Reject Request
          </Button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Skeleton rows
// ---------------------------------------------------------------------------

function SkeletonRows({ count = 3, cols = 5 }: { count?: number; cols?: number }) {
  return (
    <>
      {Array.from({ length: count }).map((_, i) => (
        <DataTableRow key={i}>
          {Array.from({ length: cols }).map((_, j) => (
            <DataTableCell key={j}>
              <div className="h-3 bg-white/5 rounded animate-pulse w-3/4" />
            </DataTableCell>
          ))}
        </DataTableRow>
      ))}
    </>
  )
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

type TabId = 'findings' | 'requests' | 'history'

const RecommendationsPage: React.FC = () => {
  const { data: accountsData } = useAwsAccounts()
  const connectedAccounts = accountsData?.accounts ?? []

  const [selectedAccountId, setSelectedAccountId] = useState<number>(0)
  const [activeTab, setActiveTab] = useState<TabId>('findings')

  // Findings filters
  const [searchTerm, setSearchTerm] = useState('')
  const [selectedService, setSelectedService] = useState('All')
  const [selectedRegion, setSelectedRegion] = useState('All')
  const [selectedResourceType, setSelectedResourceType] = useState('All')
  const [selectedSeverity, setSelectedSeverity] = useState<FindingSeverity | 'All'>('All')

  // Modal state
  const [approvalModal, setApprovalModal] = useState<ApprovalRequestResponse | null>(null)
  const [rejectModal, setRejectModal] = useState<ApprovalRequestResponse | null>(null)
  const [detailsModal, setDetailsModal] = useState<ApprovalRequestResponse | null>(null)
  const [requestModalFinding, setRequestModalFinding] = useState<OptimizationFinding | null>(null)
  const [rejectionReason, setRejectionReason] = useState('')

  // Per-finding inline error state
  const [findingErrors, setFindingErrors] = useState<Record<string, string>>({})

  // Mutation error state for dialogs
  const [approveError, setApproveError] = useState<string | null>(null)
  const [rejectError, setRejectError] = useState<string | null>(null)

  // Retest configuration state
  const [allowRetest, setAllowRetest] = useState(false)
  React.useEffect(() => {
    apiClient.getHealth()
      .then(res => setAllowRetest(res.allow_approval_retest ?? false))
      .catch(() => {})
  }, [])

  // Seed selectedAccountId from first connected account
  React.useEffect(() => {
    if (connectedAccounts.length === 0) return
    if (selectedAccountId === 0 || !connectedAccounts.some(a => a.id === selectedAccountId)) {
      setSelectedAccountId(connectedAccounts[0].id)
    }
  }, [connectedAccounts, selectedAccountId])

  // Queries
  const {
    data: findingsData,
    isLoading: isFindingsLoading,
    isFetching: isFindingsFetching,
    error: findingsError,
    refetch: refetchFindings,
  } = useOptimizationFindings({ accountId: selectedAccountId })

  const {
    data: approvalsData,
    isLoading: isApprovalsLoading,
    error: approvalsError,
    refetch: refetchApprovals,
  } = useApprovals(selectedAccountId)

  const { data: savingsData } = useSavingsMeasurements(selectedAccountId)

  const {
    data: auditData,
    isLoading: isAuditLoading,
    error: auditError,
    refetch: refetchAudit,
  } = useAuditLogs()

  // Mutations
  const createApprovalMutation = useCreateApprovalRequest()
  const approveMutation = useApproveRequest()
  const rejectMutation = useRejectRequest()

  const allFindings = findingsData?.findings ?? []
  const approvalsList = approvalsData?.requests ?? []
  const auditLogs = auditData?.logs ?? []

  const savingsByApprovalId = useMemo(() => {
    const map: Record<number, SavingsMeasurementResponse> = {}
    savingsData?.measurements.forEach(m => {
      map[m.approval_request_id] = m
    })
    return map
  }, [savingsData])

  // Build approvals map: key = `rule_id-resource_id` → most-relevant approval
  const approvalsMap = useMemo(() => {
    const map: Record<string, ApprovalRequestResponse> = {}
    // Priority: executing > pending > others (latest)
    const priority = (s: string) =>
      s === 'executing' ? 0 : s === 'pending' ? 1 : s === 'executed' ? 2 : 3
    approvalsList.forEach(req => {
      const key = `${req.rule_id}-${req.resource_id}`
      const existing = map[key]
      if (!existing || priority(req.status) < priority(existing.status)) {
        map[key] = req
      }
    })
    return map
  }, [approvalsList])

  const pendingCount = useMemo(
    () => approvalsList.filter(r => r.status === 'pending').length,
    [approvalsList]
  )

  // Derived filter options
  const filterOptions = useMemo(() => {
    const services = new Set<string>()
    const regions = new Set<string>()
    const types = new Set<string>()
    allFindings.forEach(f => {
      if (f.service) services.add(f.service)
      if (f.region) regions.add(f.region)
      if (f.resource_type) types.add(f.resource_type)
    })
    return {
      services: ['All', ...Array.from(services).sort()],
      regions: ['All', ...Array.from(regions).sort()],
      resourceTypes: ['All', ...Array.from(types).sort()],
    }
  }, [allFindings])

  const filteredFindings = useMemo(() => {
    const q = searchTerm.toLowerCase()
    return allFindings
      .filter(f => {
        const matchSearch = !q ||
          f.resource_id.toLowerCase().includes(q) ||
          f.title.toLowerCase().includes(q) ||
          f.reason.toLowerCase().includes(q) ||
          f.service.toLowerCase().includes(q)
        const matchService = selectedService === 'All' || f.service === selectedService
        const matchRegion = selectedRegion === 'All' || f.region === selectedRegion
        const matchType = selectedResourceType === 'All' || f.resource_type === selectedResourceType
        const matchSeverity = selectedSeverity === 'All' || f.severity === selectedSeverity
        return matchSearch && matchService && matchRegion && matchType && matchSeverity
      })
      .sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity])
  }, [allFindings, searchTerm, selectedService, selectedRegion, selectedResourceType, selectedSeverity])

  const summary = useMemo(() => {
    const criticalHigh = allFindings.filter(f => f.severity === 'critical' || f.severity === 'high').length
    const totalSavings = allFindings.reduce((s, f) => s + (f.estimated_monthly_savings ?? 0), 0)
    const currency = allFindings.find(f => f.currency)?.currency ?? 'USD'
    const hasSavings = allFindings.some(f => f.estimated_monthly_savings != null)
    const bySvc: Record<string, number> = {}
    allFindings.forEach(f => { bySvc[f.service] = (bySvc[f.service] ?? 0) + 1 })
    const topSvc = Object.entries(bySvc).sort((a, b) => b[1] - a[1])[0]
    return { criticalHigh, totalSavings, currency, hasSavings, topSvc }
  }, [allFindings])

  // Handlers
  const handleRequestApproval = useCallback(async (
    f: OptimizationFinding,
    executionMode: ApprovalExecutionMode = 'direct_aws',
  ) => {
    const key = `${f.rule_id}-${f.resource_id}`
    setFindingErrors(prev => ({ ...prev, [key]: '' }))
    try {
      await createApprovalMutation.mutateAsync({
        aws_account_id: selectedAccountId,
        rule_id: f.rule_id,
        resource_id: f.resource_id,
        resource_type: f.resource_type,
        region: f.region,
        estimated_savings: f.estimated_monthly_savings,
        currency: f.currency ?? 'USD',
        evidence: f.evidence,
        execution_mode: executionMode,
      })
      setRequestModalFinding(null)
    } catch (err) {
      setFindingErrors(prev => ({
        ...prev,
        [key]: getApiErrorMessage(err, 'Failed to submit approval request.'),
      }))
    }
  }, [createApprovalMutation, selectedAccountId])

  const openRequestApproval = useCallback((f: OptimizationFinding) => {
    if (TERRAFORM_IAC_APPROVAL_RULES.has(f.rule_id)) {
      setRequestModalFinding(f)
      return
    }
    handleRequestApproval(f, 'direct_aws')
  }, [handleRequestApproval])

  const handleApproveConfirm = useCallback(async () => {
    if (!approvalModal) return
    setApproveError(null)
    try {
      await approveMutation.mutateAsync({ id: approvalModal.id, accountId: selectedAccountId })
      setApprovalModal(null)
    } catch (err) {
      setApproveError(getApiErrorMessage(err, 'Failed to approve request.'))
    }
  }, [approvalModal, approveMutation, selectedAccountId])

  const handleRejectConfirm = useCallback(async () => {
    if (!rejectModal) return
    setRejectError(null)
    try {
      await rejectMutation.mutateAsync({
        id: rejectModal.id,
        accountId: selectedAccountId,
        reason: rejectionReason.trim(),
      })
      setRejectModal(null)
      setRejectionReason('')
    } catch (err) {
      setRejectError(getApiErrorMessage(err, 'Failed to reject request.'))
    }
  }, [rejectModal, rejectMutation, selectedAccountId, rejectionReason])

  const handleRefresh = useCallback(() => {
    if (activeTab === 'findings') refetchFindings()
    if (activeTab === 'requests') refetchApprovals()
    if (activeTab === 'history') refetchAudit()
  }, [activeTab, refetchFindings, refetchApprovals, refetchAudit])

  // ── No account ─────────────────────────────────────────────────────────
  if (connectedAccounts.length === 0 && !isFindingsLoading) {
    return (
      <div className="cn-page">
        <EmptyState
          title="No AWS accounts connected"
          description="Connect an AWS account to run optimization analysis."
          action={{ label: 'Connect Account', href: '/accounts' }}
        />
      </div>
    )
  }

  return (
    <div className="cn-page animate-fade-in">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-[var(--cn-text)] tracking-tight">
            Optimization & Approvals
          </h1>
          <p className="text-xs text-[var(--cn-text-secondary)] mt-0.5">
            Deterministic resource recommendations with secure human-approval safety gates
          </p>
        </div>
        <div className="flex items-center gap-2">
          {connectedAccounts.length > 1 && (
            <Select
              value={selectedAccountId}
              onChange={e => setSelectedAccountId(Number(e.target.value))}
            >
              {connectedAccounts.map(a => (
                <option key={a.id} value={a.id}>{a.account_name || a.aws_account_id}</option>
              ))}
            </Select>
          )}
          <Button
            variant="secondary"
            size="sm"
            onClick={handleRefresh}
            loading={isFindingsFetching && activeTab === 'findings'}
          >
            Refresh
          </Button>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex border-b border-[var(--cn-border)] mt-4">
        {([
          { id: 'findings', label: 'Findings' },
          { id: 'requests', label: 'Approval Requests', badge: pendingCount > 0 ? pendingCount : null },
          { id: 'history', label: 'Audit History' },
        ] as const).map(tab => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={[
              'px-4 py-2 text-xs font-semibold -mb-px transition-colors cursor-pointer border-b-2 flex items-center gap-1.5',
              activeTab === tab.id
                ? 'border-indigo-500 text-white'
                : 'border-transparent text-[var(--cn-text-secondary)] hover:text-white',
            ].join(' ')}
          >
            {tab.label}
            {'badge' in tab && tab.badge && (
              <span className="px-1.5 py-0.5 text-[9px] font-bold bg-amber-500 text-black rounded-full leading-none">
                {tab.badge}
              </span>
            )}
          </button>
        ))}
      </div>

      {/* ──────────────────── FINDINGS TAB ──────────────────────────────── */}
      {activeTab === 'findings' && (
        <div className="space-y-4 mt-4">
          {isFindingsLoading ? (
            <div className="animate-pulse space-y-3">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {[...Array(4)].map((_, i) => <div key={i} className="h-24 bg-white/5 rounded-lg" />)}
              </div>
              {[...Array(3)].map((_, i) => <div key={i} className="h-36 bg-white/5 rounded-lg" />)}
            </div>
          ) : findingsError ? (
            <EmptyState
              title="Unable to load optimization findings"
              description={getApiErrorMessage(findingsError, 'Ensure AWS inventory and cost data are synced.')}
              action={{ label: 'Retry', onClick: () => refetchFindings() }}
            />
          ) : (
            <>
              {/* Summary cards */}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <MetricCard
                  label="Total Findings"
                  value={allFindings.length}
                  hint={filteredFindings.length !== allFindings.length
                    ? `${filteredFindings.length} after filters`
                    : 'All findings'}
                />
                <MetricCard
                  label="Critical / High"
                  value={summary.criticalHigh}
                  hint="Immediate action recommended"
                  valueClassName={summary.criticalHigh > 0 ? 'text-red-400' : ''}
                />
                <MetricCard
                  label="Est. Monthly Savings"
                  value={summary.hasSavings
                    ? `${summary.currency === 'USD' ? '$' : summary.currency}${summary.totalSavings.toFixed(2)}`
                    : '—'}
                  hint="Findings with cost data"
                  valueClassName={summary.hasSavings ? 'text-emerald-400' : ''}
                />
                <MetricCard
                  label="Top Service"
                  value={summary.topSvc ? `${summary.topSvc[0].toUpperCase()} (${summary.topSvc[1]})` : '—'}
                  hint="Most findings"
                />
              </div>

              {/* Filters */}
              <FilterToolbar>
                <div className="flex-1 min-w-[180px]">
                  <Input
                    placeholder="Search title, resource ID, or reason…"
                    value={searchTerm}
                    onChange={e => setSearchTerm(e.target.value)}
                  />
                </div>
                <div className="w-full sm:w-36">
                  <Select value={selectedService} onChange={e => setSelectedService(e.target.value)}>
                    {filterOptions.services.map(s => (
                      <option key={s} value={s}>{s === 'All' ? 'All Services' : s}</option>
                    ))}
                  </Select>
                </div>
                <div className="w-full sm:w-40">
                  <Select value={selectedResourceType} onChange={e => setSelectedResourceType(e.target.value)}>
                    {filterOptions.resourceTypes.map(t => (
                      <option key={t} value={t}>{t === 'All' ? 'All Types' : t}</option>
                    ))}
                  </Select>
                </div>
                <div className="w-full sm:w-36">
                  <Select value={selectedRegion} onChange={e => setSelectedRegion(e.target.value)}>
                    {filterOptions.regions.map(r => (
                      <option key={r} value={r}>{r === 'All' ? 'All Regions' : r}</option>
                    ))}
                  </Select>
                </div>
                <div className="w-full sm:w-36">
                  <Select
                    value={selectedSeverity}
                    onChange={e => setSelectedSeverity(e.target.value as FindingSeverity | 'All')}
                  >
                    <option value="All">All Severities</option>
                    <option value="critical">Critical</option>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                    <option value="info">Info</option>
                  </Select>
                </div>
              </FilterToolbar>

              {/* Insufficient data notice */}
              {allFindings.some(f => f.confidence === 'insufficient_data') && (
                <div className="flex items-start gap-2 px-3.5 py-2 rounded-lg bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-xs text-[var(--cn-text-muted)]">
                  <span className="text-amber-400 mt-0.5 shrink-0">⚠</span>
                  <span>
                    Some findings have <strong className="text-white">insufficient_data</strong> confidence — metrics or cost data were unavailable during analysis.
                  </span>
                </div>
              )}

              {/* Findings list */}
              {filteredFindings.length === 0 ? (
                <EmptyState
                  title={allFindings.length === 0 ? 'No optimization findings' : 'No findings match filters'}
                  description={
                    allFindings.length === 0
                      ? 'Ensure inventory and cost data are synced, or this account is already optimized.'
                      : 'Adjust the filters above to broaden results.'
                  }
                  action={allFindings.length === 0 ? { label: 'Sync Inventory', href: '/resources' } : undefined}
                />
              ) : (
                <div className="space-y-3">
                  {filteredFindings.map((f, i) => {
                    const key = `${f.rule_id}-${f.resource_id}`
                    return (
                      <FindingCard
                        key={`${selectedAccountId}-${key}-${i}`}
                        finding={f}
                        approval={approvalsMap[key]}
                        onRequestApproval={() => openRequestApproval(f)}
                        isRequesting={createApprovalMutation.isPending}
                        requestError={findingErrors[key] || null}
                        allowRetest={allowRetest}
                      />
                    )
                  })}
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* ──────────────────── APPROVAL REQUESTS TAB ─────────────────────── */}
      {activeTab === 'requests' && (
        <div className="space-y-4 mt-4 animate-fade-in">
          {isApprovalsLoading ? (
            <div className="animate-pulse space-y-3">
              {[...Array(3)].map((_, i) => <div key={i} className="h-32 bg-white/5 rounded-lg" />)}
            </div>
          ) : approvalsError ? (
            <EmptyState
              title="Unable to load approval requests"
              description={getApiErrorMessage(approvalsError, 'Could not fetch approval requests.')}
              action={{ label: 'Retry', onClick: () => refetchApprovals() }}
            />
          ) : approvalsList.length === 0 ? (
            <EmptyState
              title="No approval requests yet"
              description="Submit a finding for approval using the Request Approval button on the Findings tab."
            />
          ) : (
            <>
              {/* Status summary bar */}
              <div className="flex flex-wrap gap-2 text-xs">
                {(['pending', 'executing', 'executed', 'rejected', 'failed'] as const).map(s => {
                  const count = approvalsList.filter(r => r.status === s).length
                  if (count === 0) return null
                  return (
                    <div key={s} className="flex items-center gap-1 px-2 py-1 rounded-md bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)]">
                      <Badge variant={STATUS_VARIANTS[s]}>{STATUS_LABELS[s]}</Badge>
                      <span className="font-mono text-[var(--cn-text-muted)]">×{count}</span>
                    </div>
                  )
                })}
              </div>

              <div className="space-y-3">
                {approvalsList.map(req => (
                  <ApprovalReviewCard
                    key={req.id}
                    req={req}
                    measurement={savingsByApprovalId[req.id]}
                    onApprove={() => { setApproveError(null); setApprovalModal(req) }}
                    onReject={() => { setRejectError(null); setRejectionReason(''); setRejectModal(req) }}
                    onViewDetails={() => setDetailsModal(req)}
                  />
                ))}
              </div>
            </>
          )}
        </div>
      )}

      {/* ──────────────────── AUDIT HISTORY TAB ─────────────────────────── */}
      {activeTab === 'history' && (
        <div className="space-y-4 mt-4 animate-fade-in">
          {isAuditLoading ? (
            <DataTable>
              <DataTableHead>
                <DataTableRow>
                  {['Time', 'Action', 'Actor', 'Resource', 'Details'].map(h => (
                    <DataTableCell key={h} header>{h}</DataTableCell>
                  ))}
                </DataTableRow>
              </DataTableHead>
              <DataTableBody>
                <SkeletonRows count={5} cols={5} />
              </DataTableBody>
            </DataTable>
          ) : auditError ? (
            <EmptyState
              title="Unable to load audit history"
              description={getApiErrorMessage(auditError, 'Could not fetch audit records.')}
              action={{ label: 'Retry', onClick: () => refetchAudit() }}
            />
          ) : auditLogs.length === 0 ? (
            <EmptyState
              title="No approval activity yet"
              description="A chronological log of approval requests, approvals, rejections, and executions will appear here."
            />
          ) : (
            <DataTable>
              <DataTableHead>
                <DataTableRow>
                  <DataTableCell header>Time</DataTableCell>
                  <DataTableCell header>Action</DataTableCell>
                  <DataTableCell header>Actor</DataTableCell>
                  <DataTableCell header>Resource</DataTableCell>
                  <DataTableCell header>Details</DataTableCell>
                </DataTableRow>
              </DataTableHead>
              <DataTableBody>
                {auditLogs.map((log: AuditLogResponse) => (
                  <DataTableRow key={log.id}>
                    <DataTableCell className="whitespace-nowrap font-mono text-[11px] text-[var(--cn-text-secondary)]">
                      {fmtDate(log.created_at)}
                    </DataTableCell>
                    <DataTableCell>
                      <Badge variant={AUDIT_ACTION_VARIANTS[log.action]}>
                        {AUDIT_ACTION_LABELS[log.action] || log.action}
                      </Badge>
                    </DataTableCell>
                    <DataTableCell className="text-xs text-[var(--cn-text)]">
                      {log.user
                        ? `${log.user.username}`
                        : log.user_id
                          ? `User #${log.user_id}`
                          : 'System'}
                    </DataTableCell>
                    <DataTableCell className="font-mono text-xs text-[var(--cn-text-secondary)]">
                      <div className="truncate max-w-[200px]">
                        {(log.details as any).resource_id || `Request #${log.target_id}`}
                      </div>
                    </DataTableCell>
                    <DataTableCell className="text-xs text-[var(--cn-text-secondary)]">
                      <div className="truncate max-w-[300px]">
                        {(log.details as any).reason
                          || (log.details as any).message
                          || (log.details as any).error
                          || '—'}
                      </div>
                    </DataTableCell>
                  </DataTableRow>
                ))}
              </DataTableBody>
            </DataTable>
          )}
        </div>
      )}

      {/* ──────────────────── MODALS ──────────────────────────────────────── */}
      {approvalModal && (
        <ApproveModal
          req={approvalModal}
          onConfirm={handleApproveConfirm}
          onCancel={() => setApprovalModal(null)}
          isLoading={approveMutation.isPending}
          error={approveError}
        />
      )}

      {rejectModal && (
        <RejectModal
          req={rejectModal}
          reason={rejectionReason}
          onReasonChange={setRejectionReason}
          onConfirm={handleRejectConfirm}
          onCancel={() => { setRejectModal(null); setRejectionReason('') }}
          isLoading={rejectMutation.isPending}
          error={rejectError}
        />
      )}

      {detailsModal && (
        <ApprovalDetailsModal
          req={detailsModal}
          accountId={selectedAccountId}
          onClose={() => setDetailsModal(null)}
        />
      )}

      {requestModalFinding && (
        <RequestApprovalModal
          finding={requestModalFinding}
          onConfirm={(mode) => handleRequestApproval(requestModalFinding, mode)}
          onCancel={() => setRequestModalFinding(null)}
          isLoading={createApprovalMutation.isPending}
          error={findingErrors[`${requestModalFinding.rule_id}-${requestModalFinding.resource_id}`] || null}
        />
      )}
    </div>
  )
}

export default RecommendationsPage
