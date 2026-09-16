import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type { SavingsMeasurementListResponse } from '@/types/api'

export const SAVINGS_MEASUREMENTS_KEY = 'savings-measurements'

export function useSavingsMeasurements(accountId: number, refresh = false) {
  const params: Record<string, string | number | boolean> = { account_id: accountId }
  if (refresh) params.refresh = true

  return useQuery<SavingsMeasurementListResponse, Error>({
    queryKey: [SAVINGS_MEASUREMENTS_KEY, accountId, refresh],
    queryFn: () =>
      apiClient.get<SavingsMeasurementListResponse>('/api/v1/savings/measurements', params),
    enabled: accountId > 0,
    staleTime: 60_000,
  })
}
