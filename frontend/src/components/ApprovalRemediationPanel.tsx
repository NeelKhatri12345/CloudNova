import { useState } from 'react'
import { Button, Badge } from '@components/ui'
import {
  useCreateIacRemediationPr,
  usePlanIacRemediationRun,
  useAwaitIacRemediationMerge,
  useCheckIacRemediationMerge,
  useIacRemediationRun,
} from '@hooks/useTerraformBindings'
import type { ApprovalRemediationRunSummary, IacRemediationRunStatus } from '@/types/api'
import { APPROVALS_KEY } from '@hooks/useApprovals'
import { useQueryClient } from '@tanstack/react-query'

const REMEDIATION_LABELS: Record<IacRemediationRunStatus, string> = {
  generating: 'GENERATING',
  pr_created: 'PR_CREATED',
  plan_running: 'PLAN_RUNNING',
  plan_passed: 'PLAN_PASSED',
  plan_failed: 'PLAN_FAILED',
  awaiting_merge: 'AWAITING_MERGE',
  applying: 'APPLYING',
  applied: 'APPLIED',
  failed: 'FAILED',
}

interface ApprovalRemediationPanelProps {
  accountId: number
  summary: ApprovalRemediationRunSummary
}

export function ApprovalRemediationPanel({ accountId, summary }: ApprovalRemediationPanelProps) {
  const queryClient = useQueryClient()
  const [actionError, setActionError] = useState<string | null>(null)
  const { data: run } = useIacRemediationRun(summary.id)
  const status = run?.status ?? summary.status

  const createPr = useCreateIacRemediationPr(accountId)
  const planRun = usePlanIacRemediationRun(accountId)
  const awaitMerge = useAwaitIacRemediationMerge(accountId)
  const checkMerge = useCheckIacRemediationMerge(accountId)

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: [APPROVALS_KEY, accountId] })
    queryClient.invalidateQueries({ queryKey: ['iac-remediation-runs', accountId] })
  }

  const runAction = async (label: string, fn: () => Promise<unknown>) => {
    setActionError(null)
    try {
      await fn()
      invalidate()
    } catch (e) {
      setActionError(e instanceof Error ? e.message : `Failed: ${label}`)
    }
  }

  return (
    <div className="space-y-2.5 bg-[var(--cn-bg-surface-elevated)] rounded-md border border-[var(--cn-border)] p-3">
      <p className="text-[10px] font-semibold text-[var(--cn-text-muted)] uppercase tracking-wider">
        Terraform remediation
      </p>
      <div className="flex items-center gap-2 text-xs">
        <span className="text-[var(--cn-text-muted)]">Status:</span>
        <Badge variant={status === 'applied' ? 'success' : status === 'failed' || status === 'plan_failed' ? 'error' : 'info'}>
          {REMEDIATION_LABELS[status] ?? status}
        </Badge>
        {run?.pull_request_url && (
          <a
            href={run.pull_request_url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-indigo-400 hover:underline text-[11px]"
          >
            View PR
          </a>
        )}
      </div>

      {actionError && (
        <p className="text-[11px] text-red-400">{actionError}</p>
      )}

      <div className="flex flex-wrap gap-2">
        {status === 'generating' && (
          <Button
            size="sm"
            variant="secondary"
            loading={createPr.isPending}
            onClick={() => runAction('create PR', () => createPr.mutateAsync(summary.id))}
          >
            Generate GitHub PR
          </Button>
        )}
        {status === 'pr_created' && (
          <Button
            size="sm"
            variant="secondary"
            loading={planRun.isPending}
            onClick={() => runAction('plan', () => planRun.mutateAsync(summary.id))}
          >
            Run Plan
          </Button>
        )}
        {status === 'plan_passed' && (
          <Button
            size="sm"
            variant="secondary"
            loading={awaitMerge.isPending}
            onClick={() => runAction('await merge', () => awaitMerge.mutateAsync(summary.id))}
          >
            Await Merge
          </Button>
        )}
        {(status === 'awaiting_merge' || status === 'plan_passed') && (
          <Button
            size="sm"
            variant="primary"
            loading={checkMerge.isPending}
            onClick={() => runAction('check merge', () => checkMerge.mutateAsync(summary.id))}
          >
            Check Merge
          </Button>
        )}
      </div>
    </div>
  )
}

export default ApprovalRemediationPanel
