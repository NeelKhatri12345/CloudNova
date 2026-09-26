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
import { timeAgo, fmtDateTime } from '@/utils/formatDate'
import type {
  OptimizationFinding,
  FindingSeverity,
  ApprovalRequestResponse,
  AuditLogResponse,
  SavingsMeasurementResponse,
} from '@/types/api'
import {
  Card,
  Button,
  Badge,
  Input,
  Select,
  FilterToolbar,
  MetricCard,
  EmptyState,
  PageHeader,
  AlertBanner,
  DataTable,
  DataTableHead,
  DataTableBody,
  DataTableRow,
  DataTableCell,
  StatGridSkeleton,
  CardSkeleton,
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
  rds: 'info', elasticache: 'info', dynamodb: 'info', aurora: 'info',
  s3: 'success', cloudfront: 'success', ecr: 'success',
  vpc: 'purple', networking: 'purple', 'security-group': 'purple',
  cloudwatch: 'neutral', opensearch: 'info',
}

// All services that can appear in findings (for the service filter)
const ALL_SERVICES: Array<{ value: string; label: string }> = [
  { value: '', label: 'All Services' },
  { value: 'ec2', label: 'EC2' },
  { value: 'ebs', label: 'EBS' },
  { value: 's3', label: 'S3' },
  { value: 'rds', label: 'RDS' },
  { value: 'lambda', label: 'Lambda' },
  { value: 'dynamodb', label: 'DynamoDB' },
  { value: 'networking', label: 'Networking (NAT/EIP/ELB)' },
  { value: 'ecr', label: 'ECR' },
  { value: 'cloudwatch', label: 'CloudWatch Logs' },
  { value: 'opensearch', label: 'OpenSearch' },
]

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function serviceBadge(svc: string): 'warning' | 'info' | 'success' | 'error' | 'purple' | 'neutral' {
  return SERVICE_BADGE[svc.toLowerCase()] ?? 'neutral'
}

function fmtSavings(val: number | null | undefined, currency: string | null | undefined): string {
  if (val == null) return '—'
  const sym = currency === 'USD' ? '$' : (currency ?? '')
  return `${sym}${Number(val).toFixed(2)}/mo`
}

/** Convert snake_case evidence keys to human-readable labels. */
function humanizeKey(key: string): string {
  return key
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

/** Render an evidence value safely. */
function renderEvidenceValue(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'object') return JSON.stringify(v, null, 2)
  return String(v)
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
            {humanizeKey(k)}
          </dt>
          <dd className="text-xs font-mono text-[var(--cn-text-secondary)] break-all">
            {renderEvidenceValue(v)}
          </dd>
        </div>
      ))}
    </dl>
  )
}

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
        <span className="text-[10px] text-emerald-400 font-mono" title={approval.approved_at ?? undefined}>
          Completed {timeAgo(approval.approved_at)}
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

function FindingCard({
  finding: f,
  approval,
  onRequestApproval,
  isRequesting,
  requestError,
  allowRetest,
}: FindingCardProps) {
  const [expanded, setExpanded] = useState(false)
  const hasSavings = f.estimated_monthly_savings != null
  const isInsufficient = f.confidence === 'insufficient_data'

  // ── SAFETY GATE ──────────────────────────────────────────────────────────
  // Only findings with remediation_supported === true may go through
  // the approval + execution workflow.
  const isExecutable = f.remediation_supported === true

  const hasActiveApproval = approval &&
    (approval.status === 'pending' ||
      approval.status === 'executing' ||
      approval.status === 'executed')

  const renderAction = () => {
    // SAFETY: recommendation-only findings get NO approval/execution CTA.
    if (!isExecutable) {
      return null
    }

    if (!approval) {
      return (
        <Button
          variant="primary"
          size="sm"
          onClick={onRequestApproval}
          loading={isRequesting}
          disabled={isRequesting}
          title="Submit this finding for human approval before any AWS action"
        >
          Request Approval
        </Button>
      )
    }

    const isTerminal =
      approval.status === 'executed' ||
      approval.status === 'failed' ||
      approval.status === 'rejected'

    if (isTerminal && allowRetest) {
      return (
        <div className="flex items-center gap-2 flex-wrap justify-end">
          <ApprovalStatusChip approval={approval} />
          <Button
            variant="secondary"
            size="sm"
            onClick={onRequestApproval}
            loading={isRequesting}
            disabled={isRequesting}
            title="Create a new approval request for this finding"
          >
            Re-submit
          </Button>
        </div>
      )
    }

    return <ApprovalStatusChip approval={approval} />
  }

  return (
    <Card hover>
      {/* Recommendation type indicator strip */}
      <div className={`-mt-5 -mx-5 mb-4 px-5 py-2 flex items-center justify-between gap-3 rounded-t-[var(--cn-radius-md)] border-b ${
        isExecutable
          ? 'bg-emerald-500/5 border-emerald-500/15'
          : 'bg-[var(--cn-bg-surface-elevated)] border-[var(--cn-border)]'
      }`}>
        {isExecutable ? (
          <span className="flex items-center gap-1.5 text-xs font-semibold text-emerald-400">
            <svg className="w-3.5 h-3.5 shrink-0" fill="none" viewBox="0 0 16 16" stroke="currentColor" strokeWidth="2">
              <path strokeLinecap="round" strokeLinejoin="round" d="M13 2.5 8 7.5 3 2.5M3 13.5l5-5 5 5" />
            </svg>
            Remediation Available — human approval required
          </span>
        ) : (
          <span className="flex items-center gap-1.5 text-xs font-medium text-[var(--cn-text-muted)]">
            <svg className="w-3.5 h-3.5 shrink-0" fill="none" viewBox="0 0 16 16" stroke="currentColor" strokeWidth="2">
              <path strokeLinecap="round" strokeLinejoin="round" d="M8 1v6m0 4h.01M1 8a7 7 0 1014 0A7 7 0 001 8z" />
            </svg>
            Recommendation Only — manual action required
          </span>
        )}
        {hasActiveApproval && approval && (
          <Badge variant={STATUS_VARIANTS[approval.status]}>
            {STATUS_LABELS[approval.status]}
          </Badge>
        )}
      </div>

      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
        {/* Left: finding details */}
        <div className="min-w-0 flex-1 space-y-2">
          {/* Badge row: keep it concise — service + severity + confidence + region */}
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant={serviceBadge(f.service)}>{f.service.toUpperCase()}</Badge>
            <Badge variant={SEVERITY_VARIANTS[f.severity]}>{SEVERITY_LABELS[f.severity]}</Badge>
            <Badge variant={CONFIDENCE_VARIANTS[f.confidence]}>{CONFIDENCE_LABELS[f.confidence]}</Badge>
            <Badge variant="neutral">{f.region}</Badge>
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

          {/* Remediation action detail (executable only) */}
          {isExecutable && f.remediation_action && (
            <div className="text-xs text-[var(--cn-text-muted)]">
              AWS action: <span className="font-mono text-indigo-300">{f.remediation_action}</span>
            </div>
          )}

          {isInsufficient && (
            <AlertBanner variant="warning">
              <span>
                <strong>Insufficient data</strong> — CloudWatch metrics or cost data were unavailable
                during analysis. Evidence may be incomplete.
              </span>
            </AlertBanner>
          )}

          {requestError && (
            <AlertBanner variant="error">{requestError}</AlertBanner>
          )}
        </div>

        {/* Right: savings + action */}
        <div className="flex flex-row lg:flex-col items-center lg:items-end justify-between lg:justify-start gap-3 shrink-0 lg:min-w-[160px]">
          <div className="text-right">
            <div className={`text-lg font-semibold font-mono whitespace-nowrap tabular-nums ${
              hasSavings ? 'text-emerald-400' : 'text-[var(--cn-text-muted)] text-sm'
            }`}>
              {hasSavings ? `+${fmtSavings(f.estimated_monthly_savings, f.currency)}` : '—'}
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
        <div className="mt-4 pt-4 border-t border-[var(--cn-border)] space-y-4">
          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider mb-2">
              Evidence
            </p>
            <EvidencePanel evidence={f.evidence} />
          </div>
          {isExecutable && f.required_permissions && f.required_permissions.length > 0 && (
            <div>
              <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider mb-1">
                Required IAM Permissions
              </p>
              <div className="flex flex-wrap gap-1.5">
                {f.required_permissions.map(p => (
                  <code
                    key={p}
                    className="px-1.5 py-0.5 text-[10px] font-mono bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] rounded text-indigo-300"
                  >
                    {p}
                  </code>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </Card>
  )
}

// ---------------------------------------------------------------------------
// Approval Review Card (Requests tab)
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
  const statusLabel =
    MEASUREMENT_STATUS_LABELS[measurement.measurement_status] ?? measurement.measurement_status
  const basisLabel =
    measurement.measurement_basis === 'service_region_allocated'
      ? 'Service-region allocated'
      : measurement.measurement_basis === 'service_region_level'
        ? 'Service-region pool'
        : null

  return (
    <div className="px-3 py-2 rounded-md bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-xs space-y-1">
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-[var(--cn-text-muted)]">
        <span>
          Measurement: <strong className="text-[var(--cn-text-secondary)]">{statusLabel}</strong>
        </span>
        {basisLabel && <span>Basis: {basisLabel}</span>}
      </div>
      {measurement.measurement_status === 'measured' &&
        measurement.realized_savings_monthly != null ? (
        <div className={`font-mono ${measurement.realized_savings_monthly >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
          Realized:{' '}
          {measurement.realized_savings_monthly >= 0 ? '+' : ''}
          {fmtSavings(measurement.realized_savings_monthly, measurement.currency)}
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
  const isExecuting = req.status === 'executing'

  return (
    <Card>
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
        <div className="min-w-0 flex-1 space-y-2">
          {/* Status + badges */}
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant={STATUS_VARIANTS[req.status]}>
              <span className={isExecuting ? 'flex items-center gap-1.5' : ''}>
                {isExecuting && (
                  <span className="inline-block w-1.5 h-1.5 rounded-full bg-sky-400 animate-pulse" />
                )}
                {STATUS_LABELS[req.status]}
              </span>
            </Badge>
            <Badge variant="neutral">{req.rule_id}</Badge>
            <Badge variant="neutral">{req.region}</Badge>
          </div>

          {/* Resource */}
          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
              Resource
            </p>
            <p className="text-xs font-mono text-white break-all mt-0.5">{req.resource_id}</p>
            <p className="text-[11px] text-[var(--cn-text-muted)]">{req.resource_type}</p>
          </div>

          {/* Meta */}
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-[var(--cn-text-muted)]">
            <span>
              Requested by{' '}
              <strong className="text-[var(--cn-text-secondary)]">
                {req.requester?.username || `User #${req.requester_id}`}
              </strong>
            </span>
            <span>·</span>
            <span title={req.created_at}>{timeAgo(req.created_at)}</span>
          </div>

          {/* Rejection reason */}
          {req.status === 'rejected' && req.rejection_reason && (
            <div className="px-3 py-2 rounded-md bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-xs text-[var(--cn-text-secondary)]">
              <span className="font-semibold text-[var(--cn-text-muted)]">Reason: </span>
              {req.rejection_reason}
            </div>
          )}

          {/* Execution result */}
          {(req.status === 'executed' || req.status === 'failed') && req.execution_result && (
            <div className={`px-3 py-2 rounded-md border text-xs ${
              req.status === 'executed'
                ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
                : 'bg-red-500/10 border-red-500/30 text-red-400'
            }`}>
              {req.status === 'executed'
                ? `Completed ${fmtDateTime((req.execution_result as Record<string, unknown>).executed_at as string)}`
                : `Failed: ${(req.execution_result as Record<string, unknown>).error || 'Unknown error'}`}
            </div>
          )}
          {req.status === 'executed' && <SavingsMeasurementSnippet measurement={measurement} />}
        </div>

        {/* Right: savings + actions */}
        <div className="flex flex-row lg:flex-col items-center lg:items-end justify-between lg:justify-start gap-3 shrink-0 lg:min-w-[150px]">
          <div className="text-right">
            <div className="text-base font-semibold font-mono whitespace-nowrap tabular-nums text-emerald-400">
              {req.estimated_savings != null
                ? `+${fmtSavings(req.estimated_savings, req.currency)}`
                : '—'}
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
            {isExecuting && (
              <div className="flex items-center gap-1.5 text-xs text-sky-400 font-medium">
                <span className="w-1.5 h-1.5 rounded-full bg-sky-400 animate-pulse" />
                AWS execution in progress…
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
// Approval Details Modal
// ---------------------------------------------------------------------------

function ApprovalDetailsModal({
  req,
  onClose,
}: {
  req: ApprovalRequestResponse
  onClose: () => void
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
      {/*
        The card has NO forced height — it shrink-wraps to its content.
        The overlay (fixed inset-0 + flex items-center) centers it in the viewport.
        The body uses max-h-[65vh] overflow-y-auto so it scrolls only when
        content is genuinely tall (e.g. long execution_result / evidence).
        Header and footer are naturally sized — no flex-col or flex-shrink needed.
      */}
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
            aria-label="Close"
            className="text-[var(--cn-text-muted)] hover:text-white transition-colors p-1 rounded cursor-pointer"
          >
            <svg className="w-4 h-4" viewBox="0 0 14 14" fill="currentColor">
              <path d="M1.293 1.293a1 1 0 0 1 1.414 0L7 5.586l4.293-4.293a1 1 0 1 1 1.414 1.414L8.414 7l4.293 4.293a1 1 0 0 1-1.414 1.414L7 8.414l-4.293 4.293a1 1 0 0 1-1.414-1.414L5.586 7 1.293 2.707a1 1 0 0 1 0-1.414Z" />
            </svg>
          </button>
        </div>

        {/* Body — natural height; scrolls only when content is genuinely tall */}
        <div className="px-5 py-4 space-y-4 max-h-[65vh] overflow-y-auto">
          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
              Rule / Action
            </p>
            <p className="text-sm font-mono text-indigo-300 mt-0.5">{req.rule_id}</p>
          </div>

          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
              Resource
            </p>
            <p className="text-xs font-mono text-white break-all mt-0.5">{req.resource_id}</p>
            <p className="text-[11px] text-[var(--cn-text-muted)]">{req.resource_type} · {req.region}</p>
          </div>

          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
              Estimated Impact
            </p>
            <p className={`text-sm font-mono mt-0.5 ${req.estimated_savings != null ? 'text-emerald-400' : 'text-[var(--cn-text-muted)]'}`}>
              {req.estimated_savings != null
                ? `+${fmtSavings(req.estimated_savings, req.currency)} savings/mo`
                : 'Not available'}
            </p>
          </div>

          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
              Requested by
            </p>
            <p className="text-xs text-[var(--cn-text-secondary)] mt-0.5">
              {req.requester
                ? `${req.requester.username} (${req.requester.email})`
                : `User #${req.requester_id}`}
              {' '}· <span title={req.created_at}>{fmtDateTime(req.created_at)}</span>
            </p>
          </div>

          {req.approver_id && (
            <div>
              <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
                {req.status === 'rejected' ? 'Rejected by' : 'Approved by'}
              </p>
              <p className="text-xs text-[var(--cn-text-secondary)] mt-0.5">
                {req.approver
                  ? `${req.approver.username} (${req.approver.email})`
                  : `User #${req.approver_id}`}
                {' '}·{' '}
                <span title={req.approved_at ?? req.rejected_at ?? undefined}>
                  {fmtDateTime(req.approved_at ?? req.rejected_at)}
                </span>
              </p>
            </div>
          )}

          {req.rejection_reason && (
            <div>
              <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
                Rejection Reason
              </p>
              <p className="text-xs text-[var(--cn-text-secondary)] mt-0.5 leading-relaxed">
                {req.rejection_reason}
              </p>
            </div>
          )}

          {req.execution_result && (() => {
            const res = req.execution_result as Record<string, unknown>
            const isSuccess = Boolean(res.success)
            const isDryRun = Boolean(res.dry_run)

            return (
              <div className="space-y-2.5 bg-[var(--cn-bg-surface-elevated)] rounded-md border border-[var(--cn-border)] p-3">
                <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
                  Execution Result
                </p>

                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div>
                    <span className="text-[var(--cn-text-muted)]">Mode:</span>
                    <div className="mt-0.5">
                      <Badge variant={isDryRun ? 'neutral' : 'info'}>
                        {isDryRun ? 'Dry Run (Simulated)' : 'Live AWS Execution'}
                      </Badge>
                    </div>
                  </div>
                  <div>
                    <span className="text-[var(--cn-text-muted)]">Outcome:</span>
                    <div className="mt-0.5">
                      <Badge variant={isSuccess ? 'success' : 'error'}>
                        {isSuccess ? 'Success' : 'Failed'}
                      </Badge>
                    </div>
                  </div>
                  {res.action != null && (
                    <div>
                      <span className="text-[var(--cn-text-muted)]">AWS Action:</span>
                      <p className="font-mono text-[var(--cn-text-secondary)] mt-0.5 break-all">
                        {String(res.action)}
                      </p>
                    </div>
                  )}
                  {res.executed_at != null && (
                    <div>
                      <span className="text-[var(--cn-text-muted)]">Executed At:</span>
                      <p className="text-[var(--cn-text-secondary)] mt-0.5">
                        {fmtDateTime(String(res.executed_at))}
                      </p>
                    </div>
                  )}
                </div>

                {isDryRun && (
                  <p className="text-[10px] text-amber-400 pt-1.5 border-t border-[var(--cn-border)]">
                    Dry-run mode — no AWS resources were modified.
                  </p>
                )}

                {res.message != null && (
                  <div className="pt-1.5 border-t border-[var(--cn-border)] text-xs text-[var(--cn-text-secondary)] leading-relaxed">
                    <span className="font-semibold text-[var(--cn-text-muted)] block mb-0.5">
                      Message:
                    </span>
                    {String(res.message)}
                  </div>
                )}

                {res.error != null && (
                  <div className="pt-1.5 border-t border-[var(--cn-border)] text-xs text-red-400">
                    <span className="font-semibold text-[var(--cn-text-muted)] block mb-0.5">
                      Failure Reason:
                    </span>
                    {String(res.error)}
                  </div>
                )}
              </div>
            )
          })()}

          <div>
            <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider mb-1">
              Supporting Evidence
            </p>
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
        <h3 className="text-sm font-semibold text-white mb-1">Approve Remediation Request</h3>
        <p className="text-xs text-amber-400/90 mb-4 font-medium">
          Approving this request authorises CloudNova to execute the remediation action against
          the live AWS resource. The execution will be queued immediately.
        </p>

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
              <span className="font-mono text-emerald-400">
                +{fmtSavings(req.estimated_savings, req.currency)}/mo
              </span>
            </div>
          )}
        </div>

        {error && (
          <AlertBanner variant="error" onDismiss={() => {}}>
            {error}
          </AlertBanner>
        )}

        <div className="flex justify-end gap-2.5 mt-4">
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
            Approve & Queue Execution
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
          Rejecting{' '}
          <span className="font-mono text-white">{req.resource_id}</span>{' '}
          — rule{' '}
          <span className="font-mono text-indigo-300">{req.rule_id}</span>.
        </p>

        <div className="mb-1">
          <label
            className="block text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider mb-1"
            htmlFor="rejection-reason"
          >
            Rejection reason <span className="text-red-400">*</span>
          </label>
          <textarea
            id="rejection-reason"
            className="w-full h-24 p-2.5 bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-white text-xs rounded-md focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 resize-none transition-colors"
            placeholder="Explain why this action is being rejected…"
            value={reason}
            maxLength={MAX_REASON_LENGTH}
            onChange={e => onReasonChange(e.target.value)}
          />
          <div className="flex justify-between mt-0.5">
            <span className="text-[10px] text-[var(--cn-text-muted)]">
              Required · max {MAX_REASON_LENGTH} characters
            </span>
            <span className={`text-[10px] font-mono ${charsLeft < 100 ? 'text-amber-400' : 'text-[var(--cn-text-muted)]'}`}>
              {charsLeft} remaining
            </span>
          </div>
        </div>

        {error && (
          <div className="mt-3">
            <AlertBanner variant="error">{error}</AlertBanner>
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
// Skeleton rows for audit table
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
  const connectedAccounts = useMemo(
    () => accountsData?.accounts ?? [],
    [accountsData?.accounts],
  )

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
  const [rejectionReason, setRejectionReason] = useState('')

  // Error state for dialogs
  const [findingErrors, setFindingErrors] = useState<Record<string, string>>({})
  const [approveError, setApproveError] = useState<string | null>(null)
  const [rejectError, setRejectError] = useState<string | null>(null)

  // Retest configuration (feature flag from server)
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

  const allFindings = useMemo(
    () => findingsData?.findings ?? [],
    [findingsData?.findings],
  )
  const approvalsList = useMemo(
    () => approvalsData?.requests ?? [],
    [approvalsData?.requests],
  )
  const auditLogs = auditData?.logs ?? []

  const savingsByApprovalId = useMemo(() => {
    const map: Record<number, SavingsMeasurementResponse> = {}
    savingsData?.measurements.forEach(m => { map[m.approval_request_id] = m })
    return map
  }, [savingsData])

  // Build approvals map: key = `rule_id-resource_id` → highest-priority approval
  const approvalsMap = useMemo(() => {
    const map: Record<string, ApprovalRequestResponse> = {}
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
        const matchSearch =
          !q ||
          f.resource_id.toLowerCase().includes(q) ||
          f.title.toLowerCase().includes(q) ||
          f.reason.toLowerCase().includes(q) ||
          f.service.toLowerCase().includes(q)
        const matchService =
          selectedService === 'All' || selectedService === '' || f.service === selectedService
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
    const executableCount = allFindings.filter(f => f.remediation_supported).length
    return { criticalHigh, totalSavings, currency, hasSavings, executableCount }
  }, [allFindings])

  // Handlers
  const handleRequestApproval = useCallback(async (f: OptimizationFinding) => {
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
      })
    } catch (err) {
      setFindingErrors(prev => ({
        ...prev,
        [key]: getApiErrorMessage(err, 'Failed to submit approval request.'),
      }))
    }
  }, [createApprovalMutation, selectedAccountId])

  const openRequestApproval = useCallback(
    (f: OptimizationFinding) => handleRequestApproval(f),
    [handleRequestApproval]
  )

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
      <PageHeader
        title="Optimization & Approvals"
        subtitle="Deterministic resource recommendations with secure human-approval safety gates"
        actions={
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
        }
      />

      {/* Tabs */}
      <div className="flex gap-4 border-b border-[var(--cn-border)]">
        {([
          { id: 'findings', label: 'Findings' },
          {
            id: 'requests',
            label: 'Approval Requests',
            badge: pendingCount > 0 ? pendingCount : null,
          },
          { id: 'history', label: 'Audit History' },
        ] as const).map(tab => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={[
              'px-3 py-2.5 text-xs font-semibold -mb-px transition-colors cursor-pointer border-b-2 flex items-center gap-1.5 whitespace-nowrap',
              activeTab === tab.id
                ? 'border-indigo-500 text-white'
                : 'border-transparent text-[var(--cn-text-secondary)] hover:text-white',
            ].join(' ')}
          >
            {tab.label}
            {'badge' in tab && tab.badge && (
              <span className="px-1.5 py-0.5 text-[9px] font-bold bg-amber-500 text-black rounded-full leading-none min-w-[16px] text-center">
                {tab.badge}
              </span>
            )}
          </button>
        ))}
      </div>

      {/* ──────────────────── FINDINGS TAB ──────────────────────────────── */}
      {activeTab === 'findings' && (
        <div className="space-y-4 animate-fade-in">
          {isFindingsLoading ? (
            <div className="space-y-4">
              <StatGridSkeleton columns={4} />
              <CardSkeleton lines={4} />
              <CardSkeleton lines={3} />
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
                  hint={
                    filteredFindings.length !== allFindings.length
                      ? `${filteredFindings.length} after filters`
                      : 'All findings'
                  }
                />
                <MetricCard
                  label="Critical / High"
                  value={summary.criticalHigh}
                  hint="Immediate action recommended"
                  valueIntent={summary.criticalHigh > 0 ? 'negative' : undefined}
                />
                <MetricCard
                  label="Est. Monthly Savings"
                  value={
                    summary.hasSavings
                      ? `${summary.currency === 'USD' ? '$' : summary.currency}${summary.totalSavings.toFixed(2)}`
                      : '—'
                  }
                  hint="Findings with cost data"
                  valueIntent={summary.hasSavings ? 'positive' : undefined}
                />
                <MetricCard
                  label="Executable"
                  value={summary.executableCount}
                  hint="Support AWS remediation"
                />
              </div>

              {/* Filters */}
              <FilterToolbar collapseLabel="Filter Findings">
                <div className="flex-1 min-w-[180px]">
                  <Input
                    placeholder="Search title, resource ID, or reason…"
                    value={searchTerm}
                    onChange={e => setSearchTerm(e.target.value)}
                  />
                </div>
                <div className="w-full sm:w-44">
                  <Select value={selectedService} onChange={e => setSelectedService(e.target.value)}>
                    {ALL_SERVICES.map(s => (
                      <option key={s.value} value={s.value || 'All'}>{s.label}</option>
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
                <div className="w-full sm:w-36">
                  <Select value={selectedRegion} onChange={e => setSelectedRegion(e.target.value)}>
                    {filterOptions.regions.map(r => (
                      <option key={r} value={r}>{r === 'All' ? 'All Regions' : r}</option>
                    ))}
                  </Select>
                </div>
                <div className="w-full sm:w-40">
                  <Select
                    value={selectedResourceType}
                    onChange={e => setSelectedResourceType(e.target.value)}
                  >
                    {filterOptions.resourceTypes.map(t => (
                      <option key={t} value={t}>{t === 'All' ? 'All Types' : t}</option>
                    ))}
                  </Select>
                </div>
              </FilterToolbar>

              {/* Insufficient data notice */}
              {allFindings.some(f => f.confidence === 'insufficient_data') && (
                <AlertBanner variant="warning">
                  Some findings have <strong>insufficient data</strong> — CloudWatch metrics or
                  cost data were unavailable during analysis. Evidence may be incomplete.
                </AlertBanner>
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
                  action={
                    allFindings.length === 0
                      ? { label: 'Sync Inventory', href: '/resources' }
                      : undefined
                  }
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
        <div className="space-y-4 animate-fade-in">
          {isApprovalsLoading ? (
            <div className="space-y-3">
              <CardSkeleton />
              <CardSkeleton />
              <CardSkeleton />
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
              description="Submit a finding for approval using the Request Approval button on the Findings tab. Only findings with remediation support can be submitted."
            />
          ) : (
            <>
              {/* Status summary bar */}
              <div className="flex flex-wrap gap-2 text-xs">
                {(['pending', 'executing', 'approved', 'executed', 'rejected', 'failed'] as const).map(s => {
                  const count = approvalsList.filter(r => r.status === s).length
                  if (count === 0) return null
                  return (
                    <div
                      key={s}
                      className="flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)]"
                    >
                      <Badge variant={STATUS_VARIANTS[s]}>{STATUS_LABELS[s]}</Badge>
                      <span className="font-mono text-[var(--cn-text-muted)] text-[11px]">×{count}</span>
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
                    onReject={() => {
                      setRejectError(null)
                      setRejectionReason('')
                      setRejectModal(req)
                    }}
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
        <div className="space-y-4 animate-fade-in">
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
                    <DataTableCell className="whitespace-nowrap text-xs text-[var(--cn-text-secondary)]">
                      <span title={log.created_at}>{timeAgo(log.created_at)}</span>
                    </DataTableCell>
                    <DataTableCell>
                      <Badge variant={AUDIT_ACTION_VARIANTS[log.action]}>
                        {AUDIT_ACTION_LABELS[log.action] || log.action}
                      </Badge>
                    </DataTableCell>
                    <DataTableCell className="text-xs text-[var(--cn-text)]">
                      {log.user
                        ? log.user.username
                        : log.user_id
                          ? `User #${log.user_id}`
                          : 'System'}
                    </DataTableCell>
                    <DataTableCell className="font-mono text-xs text-[var(--cn-text-secondary)]">
                      <div
                        className="truncate max-w-[200px]"
                        title={(log.details as Record<string, unknown>).resource_id as string}
                      >
                        {(log.details as Record<string, unknown>).resource_id as string ||
                          `Request #${log.target_id}`}
                      </div>
                    </DataTableCell>
                    <DataTableCell className="text-xs text-[var(--cn-text-secondary)]">
                      <div className="truncate max-w-[300px]">
                        {(log.details as Record<string, unknown>).reason as string ||
                          (log.details as Record<string, unknown>).message as string ||
                          (log.details as Record<string, unknown>).error as string ||
                          '—'}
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
          onClose={() => setDetailsModal(null)}
        />
      )}
    </div>
  )
}

export default RecommendationsPage
