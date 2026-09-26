import React, { useState, useMemo } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useInventory, useAwsAccounts, type ResourceScope } from '@hooks/index'
import { apiClient } from '@services/api'
import { API_TIMEOUT_AWS_SYNC } from '@services/apiTimeouts'
import type { InventorySyncResponse } from '@/types/api'
import { getApiErrorMessage, getAwsSyncErrorMessage, formatSyncErrors } from '@/utils/apiError'
import { timeAgo } from '@/utils/formatDate'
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
  PageHeader,
  TableSkeleton,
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
  const itemsPerPage = 15

  const connectedAccounts = useMemo(
    () => accountsData?.accounts ?? [],
    [accountsData?.accounts],
  )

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
        { timeout: API_TIMEOUT_AWS_SYNC }
      ),
    onMutate: () => { setSyncFeedback({ loading: true }) },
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
      setTimeout(() => setSyncStage(stage.text), stage.delay)
    )
    return () => { timers.forEach((t) => clearTimeout(t)) }
  }, [isSyncing])

  const triggerSync = () => {
    if (selectedAccountId === null) return
    syncInventoryMutation.mutate(selectedAccountId)
  }

  const allResources = useMemo(() => {
    if (!data?.services) return []
    return data.services.flatMap((group) => group.resources)
  }, [data])

  // Dynamic service counts — not hardcoded to 4 services
  const serviceCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    allResources.forEach((r) => {
      const svc = (r.service || 'other').toLowerCase()
      counts[svc] = (counts[svc] || 0) + 1
    })
    return counts
  }, [allResources])

  // Top 4 services by count for the summary strip
  const topServices = useMemo(() => {
    return Object.entries(serviceCounts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 4)
  }, [serviceCounts])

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

  React.useEffect(() => {
    setCurrentPage(1)
  }, [searchTerm, selectedService, selectedRegion, resourceScope, selectedAccountId])

  const scopeHint =
    resourceScope === 'user'
      ? 'User-created'
      : resourceScope === 'default'
        ? 'AWS default / system'
        : 'All discovered'

  const totalItems = filteredResources.length
  const totalPages = Math.ceil(totalItems / itemsPerPage)
  const startIndex = (currentPage - 1) * itemsPerPage
  const paginatedResources = filteredResources.slice(startIndex, startIndex + itemsPerPage)

  const serviceBadgeVariant = (
    service: string
  ): 'warning' | 'info' | 'success' | 'error' | 'purple' | 'neutral' => {
    const s = service.toLowerCase()
    const map: Record<string, 'warning' | 'info' | 'success' | 'error' | 'purple'> = {
      ec2: 'warning', ebs: 'warning', lambda: 'error', ecs: 'warning', eks: 'warning',
      rds: 'info', elasticache: 'info', dynamodb: 'info',
      s3: 'success',
      sns: 'info', sqs: 'info', kinesis: 'info',
      vpc: 'purple', networking: 'purple', 'security-group': 'purple',
      cloudfront: 'success', route53: 'success',
      secretsmanager: 'error', acm: 'purple', kms: 'purple',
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
      <div className="cn-page">
        <PageHeader title="Inventory" subtitle="Discover and monitor resources across connected AWS accounts" />
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 animate-pulse">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="cn-metric-card" />
          ))}
        </div>
        <TableSkeleton rows={8} columns={5} />
      </div>
    )
  }

  if (error) {
    return (
      <div className="cn-page">
        <PageHeader title="Inventory" subtitle="Discover and monitor resources across connected AWS accounts" />
        <EmptyState
          title="Unable to load inventory"
          description={getApiErrorMessage(error, 'Could not load inventory data.')}
          action={{ label: 'Retry', onClick: () => refetch() }}
        />
      </div>
    )
  }

  const activeFiltersCount = [
    searchTerm ? 1 : 0,
    selectedService !== 'All' ? 1 : 0,
    selectedRegion !== 'All' ? 1 : 0,
  ].reduce((a, b) => a + b, 0)

  return (
    <div className="cn-page animate-fade-in">
      {/* Page Header */}
      <PageHeader
        title="Inventory"
        subtitle="Discover and monitor resources across connected AWS accounts"
        actions={
          connectedAccounts.length > 0 ? (
            <div className="flex items-center gap-2">
              {connectedAccounts.length > 1 && (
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
              )}
              <Button
                variant="primary"
                size="sm"
                onClick={triggerSync}
                loading={isSyncing}
                disabled={isSyncing || selectedAccountId === null}
              >
                Sync Inventory
              </Button>
            </div>
          ) : undefined
        }
      />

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

      {/* Summary — top services by count (dynamic, not hardcoded) */}
      {allResources.length > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-5 gap-3">
          <MetricCard
            label="Total Assets"
            value={data?.total ?? allResources.length}
            hint={scopeHint}
          />
          {topServices.map(([svc, count]) => (
            <MetricCard
              key={svc}
              label={svc.toUpperCase()}
              value={count}
              hint={`${svc} resources`}
            />
          ))}
        </div>
      )}

      {/* Filters */}
      <FilterToolbar collapseLabel="Filter Resources">
        <div className="flex-1 min-w-[180px]">
          <Input
            placeholder="Search by name, ID, or ARN…"
            value={searchTerm}
            onChange={(e) => { setSearchTerm(e.target.value) }}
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
      </FilterToolbar>

      {/* Active filter notice */}
      {activeFiltersCount > 0 && (
        <div className="flex items-center gap-2 text-xs text-[var(--cn-text-muted)]">
          <span className="w-1.5 h-1.5 rounded-full bg-violet-400" />
          <span>
            {activeFiltersCount} filter{activeFiltersCount > 1 ? 's' : ''} active —{' '}
            {filteredResources.length} of {allResources.length} resources shown
          </span>
          <button
            type="button"
            onClick={() => {
              setSearchTerm('')
              setSelectedService('All')
              setSelectedRegion('All')
            }}
            className="text-indigo-400 hover:text-indigo-300 font-medium underline ml-1"
          >
            Clear filters
          </button>
        </div>
      )}

      {resourceScope === 'user' && (data?.hidden_default_count ?? 0) > 0 && (
        <div className="flex items-center justify-between gap-2 px-3.5 py-2 rounded-lg bg-[var(--cn-bg-surface-elevated)] border border-[var(--cn-border)] text-xs text-[var(--cn-text-muted)]">
          <div className="flex items-center gap-2">
            <span className="text-amber-400 font-medium shrink-0">💡</span>
            <span>
              <strong className="text-[var(--cn-text-primary)]">{data?.hidden_default_count}</strong>{' '}
              default AWS resource{data?.hidden_default_count !== 1 ? 's' : ''} hidden (default VPCs,
              subnets, security groups).
            </span>
          </div>
          <button
            type="button"
            onClick={() => setResourceScope('default')}
            className="text-indigo-400 hover:text-indigo-300 font-medium hover:underline transition-colors shrink-0"
          >
            View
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
              <DataTableCell header>Discovered</DataTableCell>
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
                      <p
                        className="font-medium truncate"
                        title={item.name || item.resource_id}
                      >
                        {item.name || 'Unnamed'}
                      </p>
                      {(item.metadata?.is_default === true ||
                        item.metadata?.is_aws_managed === true) && (
                        <Badge variant="neutral">Default</Badge>
                      )}
                    </div>
                    <p
                      className="text-xs text-[var(--cn-text-muted)] font-mono truncate"
                      title={item.resource_id}
                    >
                      {item.resource_id}
                    </p>
                  </DataTableCell>
                  <DataTableCell>
                    <Badge variant="neutral">{item.region}</Badge>
                  </DataTableCell>
                  <DataTableCell>{statusBadge(item.status)}</DataTableCell>
                  <DataTableCell className="text-[var(--cn-text-muted)] text-xs whitespace-nowrap">
                    <span title={item.discovered_at}>{timeAgo(item.discovered_at)}</span>
                  </DataTableCell>
                </DataTableRow>
              ))
            ) : (
              <DataTableRow>
                <DataTableCell colSpan={5}>
                  <EmptyState
                    compact
                    title="No resources found"
                    description={
                      allResources.length === 0
                        ? 'Run an inventory sync from the button above.'
                        : 'Adjust filters or clear search to broaden results.'
                    }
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
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setCurrentPage((p) => Math.max(p - 1, 1))}
                disabled={currentPage === 1}
              >
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setCurrentPage((p) => Math.min(p + 1, totalPages))}
                disabled={currentPage === totalPages}
              >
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
