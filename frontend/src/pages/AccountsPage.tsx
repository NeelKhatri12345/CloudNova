import React, { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '@services/api'
import { API_TIMEOUT_AWS_CONNECT, API_TIMEOUT_AWS_SYNC } from '@services/apiTimeouts'
import { useAwsAccounts } from '@hooks/index'
import type {
  AWSAccountConnectResponse,
  InventorySyncResponse,
  CostSyncResponse,
} from '@/types/api'
import {
  Card,
  CardHeader,
  CardBody,
  Button,
  Badge,
  Input,
  Select,
  AlertBanner,
  SectionHeader,
  PageHeader,
  EmptyState,
  CardSkeleton,
} from '@components/ui'
import { getDefaultAwsRegion } from '@/utils/userPreferences'
import { getApiErrorMessage, getAwsSyncErrorMessage, formatSyncErrors } from '@/utils/apiError'

const AccountsPage: React.FC = () => {
  const queryClient = useQueryClient()
  const [roleArn, setRoleArn] = useState('')
  const [region, setRegion] = useState(getDefaultAwsRegion())
  const [formError, setFormError] = useState<string | null>(null)
  const [formSuccess, setFormSuccess] = useState<string | null>(null)
  const [disconnectError, setDisconnectError] = useState<string | null>(null)
  const [syncFeedback, setSyncFeedback] = useState<{
    accountId: number
    type: 'inventory' | 'cost'
    loading: boolean
    successMessage?: string
    errorMessage?: string
  } | null>(null)
  const [syncStage, setSyncStage] = useState('Syncing inventory across AWS regions…')

  const {
    data,
    isLoading: isAccountsLoading,
    error: accountsError,
    refetch: refetchAccounts,
  } = useAwsAccounts()

  const isInventorySyncing = syncFeedback?.loading && syncFeedback.type === 'inventory'

  React.useEffect(() => {
    if (!isInventorySyncing) {
      setSyncStage('Syncing inventory across AWS regions…')
      return
    }

    const stages = [
      { text: 'Discovering regions…', delay: 0 },
      { text: 'Scanning resources…', delay: 1500 },
      { text: 'Saving inventory…', delay: 4000 },
    ]

    const timers = stages.map((stage) =>
      setTimeout(() => setSyncStage(stage.text), stage.delay)
    )

    return () => { timers.forEach((t) => clearTimeout(t)) }
  }, [isInventorySyncing])

  const connectMutation = useMutation<
    AWSAccountConnectResponse,
    Error,
    { role_arn: string; region: string }
  >({
    mutationFn: (body) =>
      apiClient.post<AWSAccountConnectResponse>('/api/v1/aws/connect', body, {
        timeout: API_TIMEOUT_AWS_CONNECT,
      }),
    onSuccess: (res) => {
      setFormSuccess(
        `Connected AWS Account ${res.account_id}${res.alias ? ` (${res.alias})` : ''}`
      )
      setRoleArn('')
      setRegion(getDefaultAwsRegion())
      queryClient.invalidateQueries({ queryKey: ['aws-accounts'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      queryClient.invalidateQueries({ queryKey: ['cost-summary'] })
      queryClient.invalidateQueries({ queryKey: ['cost-services'] })
      queryClient.invalidateQueries({ queryKey: ['cost-regions'] })
      queryClient.invalidateQueries({ queryKey: ['cost-trend'] })
      queryClient.invalidateQueries({ queryKey: ['grouped-inventory'] })
    },
    onError: (err: unknown) => {
      setFormError(getApiErrorMessage(err, 'Failed to connect account.'))
    },
  })

  const disconnectMutation = useMutation<void, Error, number>({
    mutationFn: (accountId) => apiClient.delete<void>(`/api/v1/aws/accounts/${accountId}`),
    onSuccess: () => {
      setDisconnectError(null)
      queryClient.invalidateQueries({ queryKey: ['aws-accounts'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      queryClient.invalidateQueries({ queryKey: ['cost-summary'] })
      queryClient.invalidateQueries({ queryKey: ['cost-services'] })
      queryClient.invalidateQueries({ queryKey: ['cost-regions'] })
      queryClient.invalidateQueries({ queryKey: ['cost-trend'] })
      queryClient.invalidateQueries({ queryKey: ['grouped-inventory'] })
    },
    onError: (err: unknown) => {
      setDisconnectError(getApiErrorMessage(err, 'Failed to disconnect account.'))
    },
  })

  const syncInventoryMutation = useMutation<InventorySyncResponse, Error, number>({
    mutationFn: (accountId) =>
      apiClient.post<InventorySyncResponse>(
        '/api/v1/inventory/sync',
        { account_id: accountId },
        { timeout: API_TIMEOUT_AWS_SYNC }
      ),
    onSuccess: (res, accountId) => {
      const summary = `Inventory synchronized across ${res.regions_scanned} region${res.regions_scanned !== 1 ? 's' : ''} — ${res.total_resources} resources (Created: ${res.created}, Updated: ${res.updated}, Deleted: ${res.deleted}).`
      const syncErrors = formatSyncErrors(res.errors)
      setSyncFeedback({
        accountId,
        type: 'inventory',
        loading: false,
        successMessage: syncErrors ? undefined : summary,
        errorMessage: syncErrors ? `${summary} Sync issues: ${syncErrors}` : undefined,
      })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      queryClient.invalidateQueries({ queryKey: ['cost-summary'] })
      queryClient.invalidateQueries({ queryKey: ['cost-services'] })
      queryClient.invalidateQueries({ queryKey: ['cost-regions'] })
      queryClient.invalidateQueries({ queryKey: ['cost-trend'] })
      queryClient.invalidateQueries({ queryKey: ['grouped-inventory'] })
    },
    onError: (err: unknown, accountId) => {
      setSyncFeedback({
        accountId,
        type: 'inventory',
        loading: false,
        errorMessage: getAwsSyncErrorMessage(err, 'Inventory sync'),
      })
    },
  })

  const syncCostMutation = useMutation<CostSyncResponse, Error, number>({
    mutationFn: (accountId) =>
      apiClient.post<CostSyncResponse>(
        '/api/v1/cost/sync',
        { account_id: accountId },
        { timeout: API_TIMEOUT_AWS_SYNC }
      ),
    onSuccess: (res, accountId) => {
      setSyncFeedback({
        accountId,
        type: 'cost',
        loading: false,
        successMessage: `Cost sync complete — Fetched: ${res.total_fetched} (Imported: ${res.imported}, Updated: ${res.updated}, Skipped: ${res.skipped})`,
      })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      queryClient.invalidateQueries({ queryKey: ['cost-summary'] })
      queryClient.invalidateQueries({ queryKey: ['cost-services'] })
      queryClient.invalidateQueries({ queryKey: ['cost-regions'] })
      queryClient.invalidateQueries({ queryKey: ['cost-trend'] })
      queryClient.invalidateQueries({ queryKey: ['resource-intelligence'] })
    },
    onError: (err: unknown, accountId) => {
      setSyncFeedback({
        accountId,
        type: 'cost',
        loading: false,
        errorMessage: getAwsSyncErrorMessage(err, 'Cost sync'),
      })
    },
  })

  const handleConnect = (e: React.FormEvent) => {
    e.preventDefault()
    setFormError(null)
    setFormSuccess(null)
    if (!roleArn) {
      setFormError('Role ARN is required.')
      return
    }
    connectMutation.mutate({ role_arn: roleArn, region })
  }

  const triggerInventorySync = (accountId: number) => {
    setSyncFeedback({ accountId, type: 'inventory', loading: true })
    syncInventoryMutation.mutate(accountId)
  }

  const triggerCostSync = (accountId: number) => {
    setSyncFeedback({ accountId, type: 'cost', loading: true })
    syncCostMutation.mutate(accountId)
  }

  return (
    <div className="cn-page animate-fade-in">
      {/* Page Header */}
      <PageHeader
        title="AWS Accounts"
        subtitle="Manage connected AWS accounts and cross-account access"
      />

      {/* 1. Connect New Account */}
      <Card>
        <CardHeader>
          <SectionHeader
            title="Connect New Account"
            description="Configure IAM AssumeRole access for cross-account discovery."
          />
        </CardHeader>
        <CardBody>
          {formError && (
            <div className="mb-4">
              <AlertBanner variant="error" onDismiss={() => setFormError(null)}>
                {formError}
              </AlertBanner>
            </div>
          )}
          {formSuccess && (
            <div className="mb-4">
              <AlertBanner variant="success" onDismiss={() => setFormSuccess(null)}>
                {formSuccess}
              </AlertBanner>
            </div>
          )}

          <form onSubmit={handleConnect} className="space-y-4 max-w-2xl">
            <Input
              id="roleArn"
              label="Cross-Account Role ARN"
              placeholder="arn:aws:iam::123456789012:role/CloudNovaAccess"
              value={roleArn}
              onChange={(e) => setRoleArn(e.target.value)}
              disabled={connectMutation.isPending}
            />
            <div className="w-full sm:w-72">
              <Select
                id="region"
                label="Default AWS Region"
                value={region}
                onChange={(e) => setRegion(e.target.value)}
                disabled={connectMutation.isPending}
              >
                <option value="us-east-1">us-east-1 (N. Virginia)</option>
                <option value="us-west-2">us-west-2 (Oregon)</option>
                <option value="eu-west-1">eu-west-1 (Ireland)</option>
                <option value="eu-central-1">eu-central-1 (Frankfurt)</option>
                <option value="ap-southeast-1">ap-southeast-1 (Singapore)</option>
                <option value="ap-south-1">ap-south-1 (Mumbai)</option>
              </Select>
            </div>
            <div>
              <Button
                type="submit"
                loading={connectMutation.isPending}
              >
                Connect Account
              </Button>
            </div>
          </form>
        </CardBody>
      </Card>

      {/* 2. Connected Accounts */}
      <Card>
        <CardHeader>
          <SectionHeader
            title="Connected Accounts"
            description="Active AWS credential connections"
            badge={<Badge variant="neutral">{data?.total || 0} connected</Badge>}
          />
        </CardHeader>
        <CardBody>
          {disconnectError && (
            <div className="mb-4">
              <AlertBanner variant="error" onDismiss={() => setDisconnectError(null)}>
                {disconnectError}
              </AlertBanner>
            </div>
          )}

          {/* Per-account sync feedback */}
          {syncFeedback && (
            <div className="mb-4">
              <AlertBanner
                variant={
                  syncFeedback.loading
                    ? 'info'
                    : syncFeedback.errorMessage
                      ? 'error'
                      : 'success'
                }
                onDismiss={syncFeedback.loading ? undefined : () => setSyncFeedback(null)}
              >
                {syncFeedback.loading
                  ? syncFeedback.type === 'inventory'
                    ? syncStage
                    : 'Syncing cost data from AWS Cost Explorer…'
                  : syncFeedback.successMessage || syncFeedback.errorMessage}
              </AlertBanner>
            </div>
          )}

          {isAccountsLoading ? (
            <div className="space-y-3">
              <CardSkeleton lines={2} />
              <CardSkeleton lines={2} />
            </div>
          ) : accountsError ? (
            <EmptyState
              compact
              title="Unable to load AWS accounts"
              description={getApiErrorMessage(accountsError, 'Could not load connected accounts.')}
              action={{ label: 'Retry', onClick: () => refetchAccounts() }}
            />
          ) : data && data.accounts.length > 0 ? (
            <div className="space-y-4">
              {data.accounts.map((account) => (
                <div
                  key={account.id}
                  className="p-5 rounded-lg bg-[var(--cn-bg-input)] border border-[var(--cn-border)] hover:border-[var(--cn-border-hover)] transition-colors"
                >
                  {/* Top row: Account Name / ID + status badge */}
                  <div className="flex items-start justify-between gap-4 mb-4">
                    <div className="min-w-0">
                      <h3 className="text-base font-semibold text-[var(--cn-text)] truncate">
                        {account.account_name || 'AWS Account'}
                      </h3>
                      <p className="text-xs text-[var(--cn-text-muted)] font-mono mt-0.5">
                        {account.aws_account_id}
                      </p>
                    </div>
                    <Badge variant="success" dot>Active</Badge>
                  </div>

                  {/* Details */}
                  <div className="space-y-1.5 text-xs mb-4">
                    <div className="flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-2">
                      <span className="text-[var(--cn-text-muted)] font-medium shrink-0 w-14">Role:</span>
                      <span className="text-[var(--cn-text-secondary)] font-mono break-all">
                        {account.role_arn}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-[var(--cn-text-muted)] font-medium w-14">Region:</span>
                      <Badge variant="neutral">{account.default_region.toUpperCase()}</Badge>
                    </div>
                  </div>

                  {/* Action bar */}
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-3 border-t border-[var(--cn-border)]">
                    <div className="flex flex-wrap items-center gap-2">
                      {/* Inventory sync — primary action */}
                      <Button
                        variant="primary"
                        size="sm"
                        onClick={() => triggerInventorySync(account.id)}
                        loading={
                          syncFeedback?.loading &&
                          syncFeedback.accountId === account.id &&
                          syncFeedback.type === 'inventory'
                        }
                        disabled={syncFeedback?.loading}
                      >
                        Sync Inventory
                      </Button>
                      {/* Cost sync — secondary action */}
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => triggerCostSync(account.id)}
                        loading={
                          syncFeedback?.loading &&
                          syncFeedback.accountId === account.id &&
                          syncFeedback.type === 'cost'
                        }
                        disabled={syncFeedback?.loading}
                      >
                        Sync Cost
                      </Button>
                    </div>
                    {/* Disconnect — danger, visually separated */}
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => {
                        setDisconnectError(null)
                        disconnectMutation.mutate(account.id)
                      }}
                      disabled={disconnectMutation.isPending}
                      loading={
                        disconnectMutation.isPending &&
                        disconnectMutation.variables === account.id
                      }
                    >
                      Disconnect
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              compact
              title="No accounts connected"
              description="Connect an AWS account using the form above to begin inventory and cost discovery."
            />
          )}
        </CardBody>
      </Card>
    </div>
  )
}

export default AccountsPage
