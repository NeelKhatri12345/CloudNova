import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type {
  CostSummaryResponse,
  CostServicesResponse,
  CostRegionsResponse,
  CostTrendResponse,
} from '@/types/api'
import { buildDateRangeParams } from '@/utils/dateRange'

export function useCostAnalytics(accountId: number, daysWindow: number) {
  const dates = buildDateRangeParams(daysWindow)
  const params = { account_id: accountId, ...dates }

  const summary = useQuery<CostSummaryResponse>({
    queryKey: ['cost-summary', accountId, daysWindow],
    queryFn: () => apiClient.get<CostSummaryResponse>('/api/v1/cost/summary', params),
    enabled: accountId > 0,
    staleTime: 60 * 1000,
  })

  const services = useQuery<CostServicesResponse>({
    queryKey: ['cost-services', accountId, daysWindow],
    queryFn: () => apiClient.get<CostServicesResponse>('/api/v1/cost/services', params),
    enabled: accountId > 0,
    staleTime: 60 * 1000,
  })

  const regions = useQuery<CostRegionsResponse>({
    queryKey: ['cost-regions', accountId, daysWindow],
    queryFn: () => apiClient.get<CostRegionsResponse>('/api/v1/cost/regions', params),
    enabled: accountId > 0,
    staleTime: 60 * 1000,
  })

  const trend = useQuery<CostTrendResponse>({
    queryKey: ['cost-trend', accountId, daysWindow],
    queryFn: () => apiClient.get<CostTrendResponse>('/api/v1/cost/trend', params),
    enabled: accountId > 0,
    staleTime: 60 * 1000,
  })

  const refetchAll = () =>
    Promise.all([summary.refetch(), services.refetch(), regions.refetch(), trend.refetch()])

  const isLoading = summary.isLoading || services.isLoading || regions.isLoading || trend.isLoading
  const error = summary.error || services.error || regions.error || trend.error

  return { summary, services, regions, trend, refetchAll, isLoading, error }
}
