import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type { ResourceIntelligenceResponse } from '@/types/api'
import { buildDateRangeParams } from '@/utils/dateRange'

export interface ResourceIntelligenceParams {
  accountId: number
  daysWindow?: number
  resourceType?: string
  service?: string
  region?: string
}

export function useResourceIntelligence({
  accountId,
  daysWindow = 30,
  resourceType,
  service,
  region,
}: ResourceIntelligenceParams) {
  const dates = buildDateRangeParams(daysWindow)
  const params: Record<string, unknown> = {
    account_id: accountId,
    start_date: dates.start_date,
    end_date: dates.end_date,
  }
  if (resourceType) params.resource_type = resourceType
  if (service) params.service = service
  if (region) params.region = region

  return useQuery<ResourceIntelligenceResponse>({
    queryKey: ['resource-intelligence', accountId, daysWindow, resourceType, service, region],
    queryFn: () =>
      apiClient.get<ResourceIntelligenceResponse>('/api/v1/intelligence/resources', params),
    enabled: accountId > 0,
    staleTime: 60_000,
    retry: 1,
  })
}
