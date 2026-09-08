import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import { API_TIMEOUT_AWS_SYNC } from '@services/apiTimeouts'
import type {
  DailyCostAnalysisResponse,
  ServiceCostAnalysisResponse,
} from '@/types/api'
import { buildDateRangeParams } from '@/utils/dateRange'

export const COST_ANALYSIS_DAILY_KEY = 'cost-analysis-daily'
export const COST_ANALYSIS_SERVICES_KEY = 'cost-analysis-services'

export function useCostAnalysis(accountId: number, daysWindow: number) {
  const dates = buildDateRangeParams(daysWindow)
  const params = { account_id: accountId, ...dates }

  const daily = useQuery<DailyCostAnalysisResponse>({
    queryKey: [COST_ANALYSIS_DAILY_KEY, accountId, daysWindow],
    queryFn: () =>
      apiClient.get<DailyCostAnalysisResponse>(
        '/api/v1/cost/analysis/daily',
        params,
        { timeout: API_TIMEOUT_AWS_SYNC },
      ),
    enabled: accountId > 0,
    staleTime: 60 * 1000,
  })

  const services = useQuery<ServiceCostAnalysisResponse>({
    queryKey: [COST_ANALYSIS_SERVICES_KEY, accountId, daysWindow],
    queryFn: () =>
      apiClient.get<ServiceCostAnalysisResponse>(
        '/api/v1/cost/analysis/services',
        params,
        { timeout: API_TIMEOUT_AWS_SYNC },
      ),
    enabled: accountId > 0,
    staleTime: 60 * 1000,
  })

  const refetchAll = () => Promise.all([daily.refetch(), services.refetch()])

  const isLoading = daily.isLoading || services.isLoading
  const isFetching = daily.isFetching || services.isFetching
  const error = daily.error || services.error

  return { daily, services, refetchAll, isLoading, isFetching, error }
}
