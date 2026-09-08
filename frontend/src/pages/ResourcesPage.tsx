import React, { useState, useMemo } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useInventory, useAwsAccounts, type ResourceScope } from '@hooks/index'
import { apiClient } from '@services/api'
import { API_TIMEOUT_AWS_SYNC } from '@services/apiTimeouts'
import type { InventorySyncResponse } from '@/types/api'
import { getApiErrorMessage, getAwsSyncErrorMessage, formatSyncErrors } from '@/utils/apiError'
import {
  Card,
  Button,
  Badge,
  Input,
  Select,
  FilterToolbar,
  DataTable,
  DataTableHead,
  DataTableBody,
  DataTableRow,
  DataTableCell,
  MetricCard,
  EmptyState,
  AlertBanner,
} from '@components/ui'

const ResourcesPage: React.FC = () => {
  const queryClient = useQueryClient()
  const [resourceScope, setResourceScope] = useState<ResourceScope>('user')
  const { data, isLoading, error, refetch, isFetching } = useInventory(resourceScope)
  const { data: accountsData } = useAwsAccounts()
  const [searchTerm, setSearchTerm] = useState('')
  const [selectedService, setSelectedService] = useState('All')
  const [selectedRegion, setSelectedRegion] = useState('All')
  const [selectedAccountId, setSelectedAccountId] = useState<number | null>(null)
  const [currentPage, setCurrentPage] = useState(1)
  const [syncFeedback, setSyncFeedback] = useState<{
    loading: boolean
    successMessage?: string
    errorMessage?: string
  } | null>(null)
  const [syncStage, setSyncStage] = useState('Syncing AWS inventory…')
  const itemsPerPage = 10

  const connectedAccounts = accountsData?.accounts ?? []

  React.useEffect(() => {
    if (connectedAccounts.length === 0) {
      setSelectedAccountId(null)
      return
    }
    if (selectedAccountId === null || !connectedAccounts.some((a) => a.id === selectedAccountId)) {
      setSelectedAccountId(connectedAccounts[0].id)
    }
  }, [connectedAccounts, selectedAccountId])

  const syncInventoryMutation = useMutation<InventorySyncResponse, Error, number>({
    mutationFn: (accountId) =>
      apiClient.post<InventorySyncResponse>(
        '/api/v1/inventory/sync',
        { account_id: accountId },
        { timeout: API_TIMEOUT_AWS_SYNC },
      ),
    onMutate: () => {
      setSyncFeedback({ loading: true })
    },
    onSuccess: (res) => {
      const summary = `Inventory synchronized across ${res.regions_scanned} region${res.regions_scanned !== 1 ? 's' : ''} — ${res.total_resources} resources discovered.`
      const syncErrors = formatSyncErrors(res.errors)
      setSyncFeedback({
        loading: false,
        successMessage: syncErrors ? undefined : summary,
        errorMessage: syncErrors ? `${summary} Sync issues: ${syncErrors}` : undefined,
      })
      queryClient.invalidateQueries({ queryKey: ['grouped-inventory'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => {
      setSyncFeedback({
        loading: false,
        errorMessage: getAwsSyncErrorMessage(err, 'Inventory sync'),
      })
    },
  })

  const isSyncing = syncFeedback?.loading ?? syncInventoryMutation.isPending

  React.useEffect(() => {
    if (!isSyncing) {
      setSyncStage('Syncing AWS inventory…')
      return
    }

    const stages = [
      { text: 'Discovering regions…', delay: 0 },
      { text: 'Scanning resources…', delay: 1500 },
      { text: 'Saving inventory…', delay: 4000 },
    ]

    const timers = stages.map((stage) =>
      setTimeout(() => {
        setSyncStage(stage.text)
      }, stage.delay)
    )

    return () => {
      timers.forEach((t) => clearTimeout(t))
    }
  }, [isSyncing])

  const triggerSync = () => {
    if (selectedAccountId === null) return
    syncInventoryMutation.mutate(selectedAccountId)
  }

  const allResources = useMemo(() => {
    if (!data?.services) return []
    return data.services.flatMap((group) => group.resources)
  }, [data])

  const serviceCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    allResources.forEach((r) => {
      const svc = (r.service || 'other').toLowerCase()
      counts[svc] = (counts[svc] || 0) + 1
    })
    return counts
  }, [allResources])

  const filterOptions = useMemo(() => {
    const services = new Set<string>()
    const regions = new Set<string>()
    allResources.forEach((item) => {
      if (item.service) services.add(item.service)
      if (item.region) regions.add(item.region)
    })
    return {
      services: ['All', ...Array.from(services)],
      regions: ['All', ...Array.from(regions)],
    }
  }, [allResources])

  const filteredResources = useMemo(() => {
    const selectedAccount = connectedAccounts.find((a) => a.id === selectedAccountId)
    return allResources.filter((item) => {
      const matchesSearch =
        (item.name?.toLowerCase().includes(searchTerm.toLowerCase()) || false) ||
        item.resource_id.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (item.arn?.toLowerCase().includes(searchTerm.toLowerCase()) || false)
      const matchesService = selectedService === 'All' || item.service === selectedService
      const matchesRegion = selectedRegion === 'All' || item.region === selectedRegion
      const matchesAccount =
        !selectedAccount || item.aws_account_id === selectedAccount.aws_account_id
      return matchesSearch && matchesService && matchesRegion && matchesAccount
    })
  }, [allResources, searchTerm, selectedService, selectedRegion, connectedAccounts, selectedAccountId])

  React.useEffect(() => { setCurrentPage(1) }, [searchTerm, selectedService, selectedRegion, resourceScope, selectedAccountId])

  const scopeHint =
    resourceScope === 'user'
      ? 'User-created resources'
      : resourceScope === 'default'
        ? 'AWS default/system resources'
        : 'All discovered resources'

  const totalItems = filteredResources.length
  const totalPages = Math.ceil(totalItems / itemsPerPage)
  const startIndex = (currentPage - 1) * itemsPerPage
  const paginatedResources = filteredResources.slice(startIndex, startIndex + itemsPerPage)

  const formatDate = (dateStr: string) => {
    try { return new Date(dateStr).toLocaleString() } catch { return dateStr }
  }

  const serviceBadgeVariant = (service: string): 'warning' | 'info' | 'success' | 'error' | 'purple' | 'neutral' => {
    const s = service.toLowerCase()
    const map: Record<string, 'warning' | 'info' | 'success' | 'error' | 'purple'> = {
      // Compute — orange/warning
      ec2: 'warning',
      ebs: 'warning',
      lambda: 'error',
      ecs: 'warning',
      eks: 'warning',
      // Database — blue/info
      rds: 'info',
      elasticache: 'info',
      dynamodb: 'info',
      // Storage — green/success
      s3: 'success',
      // Messaging
      sns: 'info',
      sqs: 'info',
      kinesis: 'info',
      // Networking — purple
      vpc: 'purple',
      networking: 'purple',
      'security-group': 'purple',
      // CDN / DNS / Security
      cloudfront: 'success',
      route53: 'success',
      secretsmanager: 'error',
      acm: 'purple',
      kms: 'purple',
    }
    return map[s] || 'neutral'
  }

  const statusBadge = (status: string | null) => {
    if (!status) return <span className="text-[var(--cn-text-muted)]">—</span>
    const st = status.toLowerCase()
    if (['running', 'available', 'active', 'ok'].includes(st)) {
      return <Badge variant="success" dot>{status}</Badge>
    }
    if (['stopped', 'stopping', 'pending', 'inactive'].includes(st)) {
      return <Badge variant="warning" dot>{status}</Badge>
    }
    return <Badge variant="neutral">{status}</Badge>
  }

  if (isLoading) {
    return (
      <div className="cn-page animate-pulse">
        <div className="cn-page-grid cn-page-grid-3"><div className="h-24 bg-white/5 rounded-lg" /><div className="h-24 bg-white/5 rounded-lg" /><div className="h-24 bg-white/5 rounded-lg" /></div>
        <div className="h-96 bg-white/5 rounded-lg" />
      </div>
    )
  }

  if (error) {
    return (
      <div className="cn-page">
        <EmptyState
          title="Unable to load inventory"
          description={getApiErrorMessage(error, 'Could not load inventory data.')}
          action={{ label: 'Retry', onClick: () => refetch() }}
        />
      </div>
    )
  }

  return (
    <div className="cn-page animate-fade-in">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-[var(--cn-text)] tracking-tight">Inventory</h1>
          <p className="text-xs text-[var(--cn-text-secondary)] mt-0.5">Discover and monitor resources across connected AWS accounts</p>
        </div>
      </div>

      {syncFeedback && (
        <AlertBanner
          variant={syncFeedback.loading ? 'info' : syncFeedback.errorMessage ? 'error' : 'success'}
          onDismiss={syncFeedback.loading ? undefined : () => setSyncFeedback(null)}
        >
          {syncFeedback.loading
            ? syncStage
            : syncFeedback.successMessage || syncFeedback.errorMessage}
        </AlertBanner>
      )}
      {/* Summary cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3">
        <MetricCard label="Total Assets" value={data?.total ?? allResources.length} hint={scopeHint} />
        <MetricCard label="EC2" value={serviceCounts.ec2 || 0} hint="Compute instances" />
        <MetricCard label="S3" value={serviceCounts.s3 || 0} hint="Storage buckets" />
        <MetricCard label="RDS" value={serviceCounts.rds || 0} hint="Database instances" />
        <MetricCard label="Lambda" value={serviceCounts.lambda || 0} hint="Functions" />
      </div>

      {/* Filters */}
      <FilterToolbar>
        <div className="flex-1 min-w-[180px]">
          <Input
            placeholder="Search by name, ID, or ARN…"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />
        </div>
        <div className="w-full sm:w-40">
          <Select value={selectedService} onChange={(e) => setSelectedService(e.target.value)}>
            {filterOptions.services.map((s) => (
              <option key={s} value={s}>{s === 'All' ? 'All Services' : s}</option>
            ))}
          </Select>
        </div>
        <div className="w-full sm:w-40">
          <Select value={selectedRegion} onChange={(e) => setSelectedRegion(e.target.value)}>
            {filterOptions.regions.map((r) => (
              <option key={r} value={r}>{r === 'All' ? 'All Regions' : r}</option>
            ))}
          </Select>
        </div>
        <div className="w-full sm:w-44">
          <Select
            id="resourceScope"
            label="Resource Scope"
            value={resourceScope}
            onChange={(e) => setResourceScope(e.target.value as ResourceScope)}
          >
            <option value="user">User Resources</option>
            <option value="default">Default Resources</option>
            <option value="all">All Resources</option>
          </Select>
        </div>
        <Button variant="secondary" size="md" onClick={() => refetch()} loading={isFetching}>
          Refresh
        </Button>
        {connectedAccounts.length > 0 && (
          <>
            <div className="w-full sm:w-48">
              <Select
                value={selectedAccountId ?? ''}
                onChange={(e) => setSelectedAccountId(Number(e.target.value))}
                disabled={isSyncing}
              >
                {connectedAccounts.map((acct) => (
                  <option key={acct.id} value={acct.id}>
                    {acct.account_name || acct.aws_account_id}
                  </option>
                ))}
              </Select>
            </div>
            <Button
              variant="primary"
              size="md"
              onClick={triggerSync}
              loading={isSyncing}
              disabled={isSyncing || selectedAccountId === null}
            >
              Sync Inventory
            </Button>
          </>
        )}
      </FilterToolbar>

      {resourceScope === 'user' && (data?.hidden_default_count ?? 0) > 0 && (
        <div className="flex items-center justify-between gap-2 px-3.5 py-2 rounded-lg bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-xs text-[var(--cn-text-muted)]">
          <div className="flex items-center gap-2">
            <span className="text-amber-400 font-medium">💡</span>
            <span>
              <strong className="text-[var(--cn-text-primary)]">{data?.hidden_default_count}</strong> default AWS resource{data?.hidden_default_count !== 1 ? 's' : ''} hidden (default VPCs, subnets, security groups).
            </span>
          </div>
          <button
            type="button"
            onClick={() => setResourceScope('default')}
            className="text-indigo-400 hover:text-indigo-300 font-medium hover:underline transition-colors shrink-0"
          >
            View Default Resources
          </button>
        </div>
      )}

      {/* Table */}
      <Card padding={false}>
        <DataTable>
          <DataTableHead>
            <DataTableRow>
              <DataTableCell header>Service</DataTableCell>
              <DataTableCell header>Resource</DataTableCell>
              <DataTableCell header>Region</DataTableCell>
              <DataTableCell header>Status</DataTableCell>
              <DataTableCell header>Last Discovered</DataTableCell>
            </DataTableRow>
          </DataTableHead>
          <DataTableBody>
            {paginatedResources.length > 0 ? (
              paginatedResources.map((item) => (
                <DataTableRow key={item.id}>
                  <DataTableCell>
                    <Badge variant={serviceBadgeVariant(item.service)}>{item.service}</Badge>
                  </DataTableCell>
                  <DataTableCell className="min-w-0 max-w-xs sm:max-w-md lg:max-w-none">
                    <div className="flex items-center gap-2 min-w-0">
                      <p className="font-medium truncate" title={item.name || item.resource_id}>
                        {item.name || 'Unnamed'}
                      </p>
                      {(item.metadata?.is_default || item.metadata?.is_aws_managed) && (
                        <Badge variant="neutral">Default</Badge>
                      )}
                    </div>
                    <p className="text-xs text-[var(--cn-text-muted)] font-mono truncate break-all">{item.resource_id}</p>
                  </DataTableCell>
                  <DataTableCell>
                    <Badge variant="neutral">{item.region}</Badge>
                  </DataTableCell>
                  <DataTableCell>{statusBadge(item.status)}</DataTableCell>
                  <DataTableCell className="text-[var(--cn-text-muted)] text-xs whitespace-nowrap">
                    {formatDate(item.discovered_at)}
                  </DataTableCell>
                </DataTableRow>
              ))
            ) : (
              <DataTableRow>
                <DataTableCell colSpan={5}>
                  <EmptyState
                    compact
                    title="No resources found"
                    description="Adjust filters or run an inventory sync from AWS Accounts."
                  />
                </DataTableCell>
              </DataTableRow>
            )}
          </DataTableBody>
        </DataTable>

        {totalPages > 1 && (
          <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-4 py-3 border-t border-[var(--cn-border)]">
            <span className="text-xs text-[var(--cn-text-muted)]">
              {startIndex + 1}–{Math.min(startIndex + itemsPerPage, totalItems)} of {totalItems}
            </span>
            <div className="flex items-center gap-1.5">
              <Button variant="secondary" size="sm" onClick={() => setCurrentPage((p) => Math.max(p - 1, 1))} disabled={currentPage === 1}>
                Previous
              </Button>
              <Button variant="secondary" size="sm" onClick={() => setCurrentPage((p) => Math.min(p + 1, totalPages))} disabled={currentPage === totalPages}>
                Next
              </Button>
            </div>
          </div>
        )}
      </Card>
    </div>
  )
}

export default ResourcesPage
