import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type { DashboardResponse } from '@/types/api'

// Let's declare the types in the api type file if they are missing.
// The types for DashboardResponse can be added to src/types/api.ts if needed,
// but let's check what src/types/api.ts currently has. It has AWSAccountConnect, AWSAccountResponse, HealthResponse, etc.
// Let's create types for DashboardResponse and check if they are already in src/types/api.ts or if we should add them.
// Let's fetch GET /api/v1/dashboard via apiClient.
export function useDashboard(days: number = 30) {
  return useQuery<DashboardResponse>({
    queryKey: ['dashboard', days],
    queryFn: () => apiClient.get<DashboardResponse>('/api/v1/dashboard', { days }),
    staleTime: 60 * 1000, // 1 minute
  })
}
