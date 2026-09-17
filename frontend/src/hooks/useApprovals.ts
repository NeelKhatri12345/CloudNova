import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type {
  ApprovalExecutionMode,
  ApprovalRequestResponse,
  ApprovalRequestListResponse,
  ApprovalStatus,
  IacRemediationRunStatus,
} from '@/types/api'

export const APPROVALS_KEY = 'approvals'
export const AUDIT_LOGS_KEY = 'audit-logs'

export function useApprovals(accountId: number, status?: ApprovalStatus) {
  const params: Record<string, any> = { account_id: accountId }
  if (status) params.status = status

  return useQuery<ApprovalRequestListResponse, Error>({
    queryKey: [APPROVALS_KEY, accountId, status],
    queryFn: () => apiClient.get<ApprovalRequestListResponse>('/api/v1/approvals', params),
    enabled: accountId > 0,
    staleTime: 3000,
    refetchInterval: (query) => {
      // Only poll automatically while a request is EXECUTING (background simulator is running).
      // Pending requests are human-gated — no need for aggressive polling.
      const hasExecuting = query.state.data?.requests.some((r) => {
        if (r.status === 'executing') return true
        if (r.execution_mode !== 'terraform_iac') return false
        const terminal: IacRemediationRunStatus[] = ['applied', 'failed', 'plan_failed']
        const remStatus = r.iac_remediation_run?.status
        if (!remStatus) return r.status === 'approved'
        return !terminal.includes(remStatus)
      })
      return hasExecuting ? 2000 : false
    },
  })
}

export function useCreateApprovalRequest() {
  const queryClient = useQueryClient()
  return useMutation<
    ApprovalRequestResponse,
    Error,
    {
      aws_account_id: number
      rule_id: string
      resource_id: string
      resource_type: string
      region: string
      estimated_savings: number | null
      currency: string
      evidence: Record<string, any>
      execution_mode?: ApprovalExecutionMode
    }
  >({
    mutationFn: (body) => apiClient.post<ApprovalRequestResponse>('/api/v1/approvals', body),
    onSuccess: (_, variables) => {
      // Invalidate the approvals list so the new request appears immediately
      queryClient.invalidateQueries({ queryKey: [APPROVALS_KEY, variables.aws_account_id] })
    },
  })
}

export function useApproveRequest() {
  const queryClient = useQueryClient()
  return useMutation<ApprovalRequestResponse, Error, { id: number; accountId: number }>({
    mutationFn: ({ id }) =>
      apiClient.post<ApprovalRequestResponse>(`/api/v1/approvals/${id}/approve`),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: [APPROVALS_KEY, variables.accountId] })
      queryClient.invalidateQueries({ queryKey: ['iac-remediation-runs', variables.accountId] })
      queryClient.invalidateQueries({ queryKey: [AUDIT_LOGS_KEY] })
    },
  })
}

export function useRejectRequest() {
  const queryClient = useQueryClient()
  return useMutation<ApprovalRequestResponse, Error, { id: number; accountId: number; reason: string }>({
    mutationFn: ({ id, reason }) =>
      apiClient.post<ApprovalRequestResponse>(`/api/v1/approvals/${id}/reject`, { reason }),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: [APPROVALS_KEY, variables.accountId] })
      queryClient.invalidateQueries({ queryKey: [AUDIT_LOGS_KEY] })
    },
  })
}
