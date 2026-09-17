import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import type {
  TerraformBindingCreate,
  TerraformBindingListResponse,
  TerraformBindingResponse,
  TerraformIndexRefreshResponse,
  GitHubConnectionTestResponse,
  IacRemediationRunListResponse,
  IacRemediationRunResponse,
  IacRemediationRunCreateRequest,
  ApplyResultPayload,  // Re-exported below for GitHub Actions consumers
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

export const IAC_REMEDIATION_RUNS_KEY = 'iac-remediation-runs'

export function useIacRemediationRuns(accountId: number) {
  return useQuery<IacRemediationRunListResponse, Error>({
    queryKey: [IAC_REMEDIATION_RUNS_KEY, accountId],
    queryFn: () =>
      apiClient.get<IacRemediationRunListResponse>('/api/v1/terraform/remediation-runs', {
        account_id: accountId,
      }),
    enabled: accountId > 0,
    staleTime: 30_000,
  })
}

export function useCreateIacRemediationRun(accountId: number) {
  const queryClient = useQueryClient()
  return useMutation<IacRemediationRunResponse, Error, IacRemediationRunCreateRequest>({
    mutationFn: (body) =>
      apiClient.post<IacRemediationRunResponse>('/api/v1/terraform/remediation-runs', body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [IAC_REMEDIATION_RUNS_KEY, accountId] })
    },
  })
}

export function useAwaitIacRemediationMerge(accountId: number) {
  const queryClient = useQueryClient()
  return useMutation<IacRemediationRunResponse, Error, number>({
    mutationFn: (runId) =>
      apiClient.post<IacRemediationRunResponse>(
        `/api/v1/terraform/remediation-runs/${runId}/await-merge`,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [IAC_REMEDIATION_RUNS_KEY, accountId] })
    },
  })
}

export function useCheckIacRemediationMerge(accountId: number) {
  const queryClient = useQueryClient()
  return useMutation<IacRemediationRunResponse, Error, number>({
    mutationFn: (runId) =>
      apiClient.post<IacRemediationRunResponse>(
        `/api/v1/terraform/remediation-runs/${runId}/check-merge`,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [IAC_REMEDIATION_RUNS_KEY, accountId] })
    },
  })
}

export function usePlanIacRemediationRun(accountId: number) {
  const queryClient = useQueryClient()
  return useMutation<IacRemediationRunResponse, Error, number>({
    mutationFn: (runId) =>
      apiClient.post<IacRemediationRunResponse>(
        `/api/v1/terraform/remediation-runs/${runId}/plan`,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [IAC_REMEDIATION_RUNS_KEY, accountId] })
    },
  })
}

export function useCreateIacRemediationPr(accountId: number) {
  const queryClient = useQueryClient()
  return useMutation<IacRemediationRunResponse, Error, number>({
    mutationFn: (runId) =>
      apiClient.post<IacRemediationRunResponse>(
        `/api/v1/terraform/remediation-runs/${runId}/create-pr`,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [IAC_REMEDIATION_RUNS_KEY, accountId] })
    },
  })
}

/**
 * Poll a remediation run for apply status updates.
 *
 * The apply-started and apply-result endpoints are called exclusively by
 * GitHub Actions using OIDC bearer tokens — they are not browser mutations.
 * This hook allows the UI to observe apply progress by polling the run GET endpoint.
 */
export function useIacRemediationRun(runId: number) {
  return useQuery<IacRemediationRunResponse, Error>({
    queryKey: [IAC_REMEDIATION_RUNS_KEY, 'single', runId],
    queryFn: () =>
      apiClient.get<IacRemediationRunResponse>(
        `/api/v1/terraform/remediation-runs/${runId}`,
      ),
    enabled: runId > 0,
    staleTime: 5_000,
    refetchInterval: 10_000,
  })
}

/**
 * Placeholder type for apply result payloads — used by GitHub Actions, not the browser.
 * Exported so TypeScript consumers can reference the shape.
 */
export type { ApplyResultPayload }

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
