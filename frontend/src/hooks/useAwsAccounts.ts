import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type { AWSAccountListResponse } from '@/types/api'

const AWS_ACCOUNTS_KEY = ['aws-accounts'] as const

/** Shared, cached query for connected AWS accounts. */
export function useAwsAccounts() {
  return useQuery<AWSAccountListResponse>({
    queryKey: AWS_ACCOUNTS_KEY,
    queryFn: () => apiClient.get<AWSAccountListResponse>('/api/v1/aws/accounts'),
    staleTime: 60_000,
    gcTime: 5 * 60_000,
    retry: 1,
    refetchOnWindowFocus: false,
  })
}

export { AWS_ACCOUNTS_KEY }
