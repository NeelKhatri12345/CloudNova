import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type { OptimizationFindingsResponse, FindingSeverity } from '@/types/api'
import { buildDateRangeParams } from '@/utils/dateRange'

export interface OptimizationFindingsParams {
  accountId: number
  daysWindow?: number
  resourceType?: string
  service?: string
  region?: string
  severity?: FindingSeverity
}

export function useOptimizationFindings({
  accountId,
  daysWindow = 30,
  resourceType,
  service,
  region,
  severity,
}: OptimizationFindingsParams) {
  const dates = buildDateRangeParams(daysWindow)
  const params: Record<string, unknown> = {
    account_id: accountId,
    start_date: dates.start_date,
    end_date: dates.end_date,
  }
  if (resourceType) params.resource_type = resourceType
  if (service) params.service = service
  if (region) params.region = region
  if (severity) params.severity = severity

  return useQuery<OptimizationFindingsResponse>({
    queryKey: ['optimization-findings', accountId, daysWindow, resourceType, service, region, severity],
    queryFn: () =>
      apiClient.get<OptimizationFindingsResponse>('/api/v1/optimization/findings', params),
    enabled: accountId > 0,
    staleTime: 60_000,
    retry: 1,
  })
}
