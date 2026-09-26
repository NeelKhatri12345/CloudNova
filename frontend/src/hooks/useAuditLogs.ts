import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type { AuditLogListResponse, AuditAction } from '@/types/api'

type AuditLogsParams = {
  skip: number
  limit: number
  action?: AuditAction
}

export function useAuditLogs(action?: AuditAction, skip = 0, limit = 100) {
  const params: AuditLogsParams = { skip, limit }
  if (action) params.action = action

  return useQuery<AuditLogListResponse>({
    queryKey: ['audit-logs', action, skip, limit],
    queryFn: () => apiClient.get<AuditLogListResponse>('/api/v1/audit/logs', params),
    staleTime: 5000,
  })
}
