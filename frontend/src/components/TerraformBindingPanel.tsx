import React, { useState } from 'react'
import {
  useTerraformBindings,
  useCreateTerraformBinding,
  useRefreshTerraformBinding,
} from '@hooks/index'
import { getApiErrorMessage } from '@/utils/apiError'
import { Badge, Button, Input, AlertBanner } from '@components/ui'

interface TerraformBindingPanelProps {
  accountId: number
}

const TerraformBindingPanel: React.FC<TerraformBindingPanelProps> = ({ accountId }) => {
  const { data, isLoading } = useTerraformBindings(accountId)
  const createMutation = useCreateTerraformBinding(accountId)
  const refreshMutation = useRefreshTerraformBinding(accountId)

  const [name, setName] = useState('primary')
  const [repositoryId, setRepositoryId] = useState('')
  const [rootPath, setRootPath] = useState('')
  const [bucket, setBucket] = useState('')
  const [stateKey, setStateKey] = useState('')
  const [stateRegion, setStateRegion] = useState('us-east-1')
  const [workspace, setWorkspace] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  const bindings = data?.bindings ?? []

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSuccess(null)
    try {
      await createMutation.mutateAsync({
        aws_account_id: accountId,
        name: name.trim(),
        repository_identifier: repositoryId.trim() || undefined,
        terraform_root_path: rootPath.trim(),
        state_s3_bucket: bucket.trim() || undefined,
        state_s3_key: stateKey.trim() || undefined,
        state_s3_region: stateRegion.trim() || undefined,
        workspace_name: workspace.trim() || undefined,
      })
      setSuccess('Terraform binding saved. GitHub is not connected in this phase — repository identifier is metadata only.')
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to save Terraform binding.'))
    }
  }

  const handleRefresh = async (bindingId: number) => {
    setError(null)
    setSuccess(null)
    try {
      const result = await refreshMutation.mutateAsync(bindingId)
      setSuccess(`Index refreshed — ${result.indexed_resource_count} resources indexed.`)
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to refresh Terraform state index.'))
    }
  }

  return (
    <div className="pt-3 border-t border-[var(--cn-border)] space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div>
          <p className="text-xs font-semibold text-[var(--cn-text-secondary)]">Terraform / IaC</p>
          <p className="text-[10px] text-[var(--cn-text-muted)] mt-0.5">
            Configure state binding for management detection. GitHub authorization is not available yet.
          </p>
        </div>
        <Badge variant="neutral">NOT CONNECTED</Badge>
      </div>

      {error && (
        <AlertBanner variant="error" onDismiss={() => setError(null)}>
          {error}
        </AlertBanner>
      )}
      {success && (
        <AlertBanner variant="success" onDismiss={() => setSuccess(null)}>
          {success}
        </AlertBanner>
      )}

      {isLoading ? (
        <div className="h-16 bg-white/5 rounded animate-pulse" />
      ) : bindings.length > 0 ? (
        <div className="space-y-2">
          {bindings.map(binding => (
            <div
              key={binding.id}
              className="p-3 rounded-md bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-xs space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium text-[var(--cn-text)]">{binding.name}</span>
                <Badge variant={binding.is_enabled ? 'success' : 'neutral'}>
                  {binding.index_status}
                </Badge>
              </div>
              {binding.repository_identifier && (
                <p className="text-[var(--cn-text-muted)] font-mono break-all">
                  Repo: {binding.repository_identifier} (metadata only)
                </p>
              )}
              {binding.state_s3_bucket && (
                <p className="text-[var(--cn-text-muted)] font-mono break-all">
                  State: s3://{binding.state_s3_bucket}/{binding.state_s3_key}
                </p>
              )}
              <p className="text-[var(--cn-text-muted)]">
                Indexed resources: {binding.indexed_resource_count}
                {binding.last_indexed_at ? ` · ${new Date(binding.last_indexed_at).toLocaleString()}` : ''}
              </p>
              {binding.index_error && (
                <p className="text-red-400">{binding.index_error}</p>
              )}
              <Button
                variant="outline"
                size="sm"
                loading={refreshMutation.isPending && refreshMutation.variables === binding.id}
                disabled={!binding.is_enabled || refreshMutation.isPending}
                onClick={() => handleRefresh(binding.id)}
              >
                Refresh State Index
              </Button>
            </div>
          ))}
        </div>
      ) : (
        <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Input
            id={`tf-name-${accountId}`}
            label="Binding name"
            value={name}
            onChange={e => setName(e.target.value)}
            disabled={createMutation.isPending}
          />
          <Input
            id={`tf-repo-${accountId}`}
            label="Repository identifier (optional)"
            placeholder="org/infrastructure"
            value={repositoryId}
            onChange={e => setRepositoryId(e.target.value)}
            disabled={createMutation.isPending}
          />
          <Input
            id={`tf-root-${accountId}`}
            label="Terraform root path"
            placeholder="terraform/prod"
            value={rootPath}
            onChange={e => setRootPath(e.target.value)}
            disabled={createMutation.isPending}
          />
          <Input
            id={`tf-workspace-${accountId}`}
            label="Workspace name (optional)"
            value={workspace}
            onChange={e => setWorkspace(e.target.value)}
            disabled={createMutation.isPending}
          />
          <Input
            id={`tf-bucket-${accountId}`}
            label="State S3 bucket"
            value={bucket}
            onChange={e => setBucket(e.target.value)}
            disabled={createMutation.isPending}
          />
          <Input
            id={`tf-key-${accountId}`}
            label="State S3 key"
            placeholder="env/prod/terraform.tfstate"
            value={stateKey}
            onChange={e => setStateKey(e.target.value)}
            disabled={createMutation.isPending}
          />
          <Input
            id={`tf-region-${accountId}`}
            label="State S3 region"
            value={stateRegion}
            onChange={e => setStateRegion(e.target.value)}
            disabled={createMutation.isPending}
          />
          <div className="sm:col-span-2">
            <Button type="submit" size="sm" loading={createMutation.isPending}>
              Save Terraform Binding
            </Button>
          </div>
        </form>
      )}
    </div>
  )
}

export default TerraformBindingPanel
