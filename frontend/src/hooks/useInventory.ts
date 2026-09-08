import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type { GroupedInventoryResponse } from '@/types/api'

export type ResourceScope = 'user' | 'default' | 'all'

export function useInventory(scope: ResourceScope = 'user') {
  return useQuery<GroupedInventoryResponse>({
    queryKey: ['grouped-inventory', scope],
    queryFn: () =>
      apiClient.get<GroupedInventoryResponse>('/api/v1/inventory', {
        scope,
      }),
    staleTime: 30 * 1000, // 30 seconds
  })
}


