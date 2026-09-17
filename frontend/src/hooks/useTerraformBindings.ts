import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type {
  TerraformBindingCreate,
  TerraformBindingListResponse,
  TerraformBindingResponse,
  TerraformIndexRefreshResponse,
  GitHubConnectionTestResponse,
} from '@/types/api'

export const TERRAFORM_BINDINGS_KEY = 'terraform-bindings'

export function useTerraformBindings(accountId: number) {
  return useQuery<TerraformBindingListResponse, Error>({
    queryKey: [TERRAFORM_BINDINGS_KEY, accountId],
    queryFn: () =>
      apiClient.get<TerraformBindingListResponse>('/api/v1/terraform/bindings', {
        account_id: accountId,
      }),
    enabled: accountId > 0,
    staleTime: 60_000,
  })
}

export function useCreateTerraformBinding(accountId: number) {
  const queryClient = useQueryClient()
  return useMutation<TerraformBindingResponse, Error, TerraformBindingCreate>({
    mutationFn: (body) =>
      apiClient.post<TerraformBindingResponse>('/api/v1/terraform/bindings', body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [TERRAFORM_BINDINGS_KEY, accountId] })
    },
  })
}

export function useTestGitHubTerraformConnection(accountId: number) {
  const queryClient = useQueryClient()
  return useMutation<GitHubConnectionTestResponse, Error, number>({
    mutationFn: (bindingId) =>
      apiClient.post<GitHubConnectionTestResponse>(
        `/api/v1/terraform/bindings/${bindingId}/test-github-connection`,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [TERRAFORM_BINDINGS_KEY, accountId] })
    },
  })
}

export function useRefreshTerraformBinding(accountId: number) {
  const queryClient = useQueryClient()
  return useMutation<TerraformIndexRefreshResponse, Error, number>({
    mutationFn: (bindingId) =>
      apiClient.post<TerraformIndexRefreshResponse>(
        `/api/v1/terraform/bindings/${bindingId}/refresh`,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [TERRAFORM_BINDINGS_KEY, accountId] })
    },
  })
}
