import React, { useState, useMemo } from 'react'
import { useAwsAccounts, useResourceIntelligence, type ResourceScope } from '@hooks/index'
import { getApiErrorMessage } from '@/utils/apiError'
import type { ResourceIntelligenceRecord } from '@/types/api'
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
  StatGridSkeleton,
} from '@components/ui'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const ATTRIBUTION_LABEL: Record<string, string> = {
  service_region_allocated: 'Allocated',
  none: '—',
}

function formatCost(cost: number | null, currency: string | null): string {
  if (cost === null || cost === undefined) return '—'
  const sym = currency === 'USD' ? '$' : (currency ?? '')
  return `${sym}${cost.toFixed(4)}`
}

function statusVariant(s: string | null): 'success' | 'warning' | 'neutral' {
  if (!s) return 'neutral'
  const l = s.toLowerCase()
  if (['running', 'available', 'active', 'ok'].includes(l)) return 'success'
  if (['stopped', 'stopping', 'pending', 'inactive'].includes(l)) return 'warning'
  return 'neutral'
}

const SERVICE_BADGE_MAP: Record<string, 'warning' | 'info' | 'success' | 'error' | 'purple' | 'neutral'> = {
  ec2: 'warning', ebs: 'warning', lambda: 'error', ecs: 'warning', eks: 'warning',
  rds: 'info', elasticache: 'info', dynamodb: 'info',
  s3: 'success', cloudfront: 'success', route53: 'success',
  sns: 'info', sqs: 'info',
  vpc: 'purple', networking: 'purple', 'security-group': 'purple', acm: 'purple', kms: 'purple',
  secretsmanager: 'error',
}

function serviceBadgeVariant(svc: string) {
  return SERVICE_BADGE_MAP[svc.toLowerCase()] ?? 'neutral'
}

function matchesScope(r: ResourceIntelligenceRecord, scope: ResourceScope): boolean {
  const isDefault = Boolean(r.metadata?.is_default) || Boolean(r.metadata?.is_aws_managed)
  if (scope === 'user') return !isDefault
  if (scope === 'default') return isDefault
  return true
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

const IntelligencePage: React.FC = () => {
  const { data: accountsData } = useAwsAccounts()
  const connectedAccounts = useMemo(
    () => accountsData?.accounts ?? [],
    [accountsData?.accounts],
  )

  const [selectedAccountId, setSelectedAccountId] = useState<number>(0)
  const [resourceScope, setResourceScope] = useState<ResourceScope>('user')
  const [searchTerm, setSearchTerm] = useState('')
  const [selectedService, setSelectedService] = useState('All')
  const [selectedRegion, setSelectedRegion] = useState('All')
  const [selectedResourceType, setSelectedResourceType] = useState('All')
  const [currentPage, setCurrentPage] = useState(1)
  const ITEMS_PER_PAGE = 10

  React.useEffect(() => {
    if (connectedAccounts.length === 0) return
    if (selectedAccountId === 0 || !connectedAccounts.some((a) => a.id === selectedAccountId)) {
      setSelectedAccountId(connectedAccounts[0].id)
    }
  }, [connectedAccounts, selectedAccountId])

  const { data, isLoading, isFetching, error, refetch } = useResourceIntelligence({
    accountId: selectedAccountId,
  })

  const allRecords = useMemo(
    () => data?.resources ?? [],
    [data?.resources],
  )

  const filterOptions = useMemo(() => {
    const services = new Set<string>()
    const regions = new Set<string>()
    const types = new Set<string>()
    allRecords.forEach((r) => {
      if (r.service) services.add(r.service)
      if (r.region) regions.add(r.region)
      if (r.resource_type) types.add(r.resource_type)
    })
    return {
      services: ['All', ...Array.from(services).sort()],
      regions: ['All', ...Array.from(regions).sort()],
      resourceTypes: ['All', ...Array.from(types).sort()],
    }
  }, [allRecords])

  const filtered = useMemo(() => {
    const q = searchTerm.toLowerCase()
    return allRecords.filter((r) => {
      const matchSearch =
        !q ||
        r.resource_id.toLowerCase().includes(q) ||
        r.resource_type.toLowerCase().includes(q) ||
        r.service.toLowerCase().includes(q)
      const matchService = selectedService === 'All' || r.service === selectedService
      const matchRegion = selectedRegion === 'All' || r.region === selectedRegion
      const matchType = selectedResourceType === 'All' || r.resource_type === selectedResourceType
      const matchScope = matchesScope(r, resourceScope)
      return matchSearch && matchService && matchRegion && matchType && matchScope
    })
  }, [allRecords, searchTerm, selectedService, selectedRegion, selectedResourceType, resourceScope])

  React.useEffect(() => {
    setCurrentPage(1)
  }, [searchTerm, selectedService, selectedRegion, selectedResourceType, resourceScope, selectedAccountId])

  const summary = useMemo(() => {
    const withCost = filtered.filter((r) => r.cost !== null).length
    const withMetrics = filtered.filter(
      (r) => r.metrics.status === 'available' && r.metrics.metrics_with_data.length > 0
    ).length
    const totalCost = filtered.reduce((acc, r) => acc + (r.cost ?? 0), 0)
    const currency = filtered.find((r) => r.currency)?.currency ?? 'USD'
    return { withCost, withMetrics, totalCost, currency }
  }, [filtered])

  const totalItems = filtered.length
  const totalPages = Math.ceil(totalItems / ITEMS_PER_PAGE)
  const startIdx = (currentPage - 1) * ITEMS_PER_PAGE
  const paginated = filtered.slice(startIdx, startIdx + ITEMS_PER_PAGE)

  if (connectedAccounts.length === 0 && !isLoading) {
    return (
      <div className="cn-page">
        <PageHeader
          title="Resource Intelligence"
          subtitle="Unified resource inventory with cost allocation and CloudWatch metrics"
        />
        <EmptyState
          title="No AWS accounts connected"
          description="Connect an AWS account from the AWS Accounts page to begin resource intelligence."
        />
      </div>
    )
  }

  if (isLoading) {
    return (
      <div className="cn-page">
        <PageHeader
          title="Resource Intelligence"
          subtitle="Unified resource inventory with cost allocation and CloudWatch metrics"
        />
        <StatGridSkeleton columns={4} />
        <TableSkeleton rows={8} columns={6} />
      </div>
    )
  }

  if (error) {
    return (
      <div className="cn-page">
        <PageHeader
          title="Resource Intelligence"
          subtitle="Unified resource inventory with cost allocation and CloudWatch metrics"
        />
        <EmptyState
          title="Unable to load resource intelligence"
          description={getApiErrorMessage(
            error,
            'Could not load intelligence data. Ensure AWS cost data has been synced.'
          )}
          action={{ label: 'Retry', onClick: () => refetch() }}
        />
      </div>
    )
  }

  return (
    <div className="cn-page animate-fade-in">
      {/* Page Header */}
      <PageHeader
        title="Resource Intelligence"
        subtitle="Unified resource inventory with cost allocation and CloudWatch metrics"
      />

      {/* Allocated cost explanation — user-friendly, not developer-debug */}
      <AlertBanner variant="info">
        <span>
          <strong>Allocated cost</strong> — costs shown are equally shared from the matched
          AWS service + region cost pool. This is not per-resource billing data from AWS.
          {data && (
            <>
              {' '}Cost window: <span className="font-mono">{data.cost_start_date}</span> →{' '}
              <span className="font-mono">{data.cost_end_date}</span>.
            </>
          )}
        </span>
      </AlertBanner>

      {/* Summary */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <MetricCard
          label="Resources"
          value={filtered.length}
          hint="Matching current filters"
        />
        <MetricCard
          label="With Cost"
          value={summary.withCost}
          hint="Have allocated cost data"
        />
        <MetricCard
          label="With Metrics"
          value={summary.withMetrics}
          hint="Have CloudWatch data"
        />
        <MetricCard
          label="Total Allocated"
          value={
            summary.withCost > 0
              ? `${summary.currency === 'USD' ? '$' : summary.currency}${summary.totalCost.toFixed(2)}`
              : '—'
          }
          hint={`${data?.cost_start_date ?? ''} – ${data?.cost_end_date ?? ''}`}
        />
      </div>

      {/* Filters */}
      <FilterToolbar collapseLabel="Filter Intelligence">
        <div className="flex-1 min-w-[180px]">
          <Input
            placeholder="Search by ID, type, or service…"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />
        </div>

        {connectedAccounts.length > 1 && (
          <div className="w-full sm:w-48">
            <Select
              value={selectedAccountId}
              onChange={(e) => setSelectedAccountId(Number(e.target.value))}
            >
              {connectedAccounts.map((acct) => (
                <option key={acct.id} value={acct.id}>
                  {acct.account_name || acct.aws_account_id}
                </option>
              ))}
            </Select>
          </div>
        )}

        <div className="w-full sm:w-36">
          <Select value={selectedService} onChange={(e) => setSelectedService(e.target.value)}>
            {filterOptions.services.map((s) => (
              <option key={s} value={s}>{s === 'All' ? 'All Services' : s}</option>
            ))}
          </Select>
        </div>

        <div className="w-full sm:w-40">
          <Select
            value={selectedResourceType}
            onChange={(e) => setSelectedResourceType(e.target.value)}
          >
            {filterOptions.resourceTypes.map((t) => (
              <option key={t} value={t}>{t === 'All' ? 'All Types' : t}</option>
            ))}
          </Select>
        </div>

        <div className="w-full sm:w-36">
          <Select value={selectedRegion} onChange={(e) => setSelectedRegion(e.target.value)}>
            {filterOptions.regions.map((r) => (
              <option key={r} value={r}>{r === 'All' ? 'All Regions' : r}</option>
            ))}
          </Select>
        </div>

        <div className="w-full sm:w-44">
          <Select
            value={resourceScope}
            onChange={(e) => setResourceScope(e.target.value as ResourceScope)}
            aria-label="Resource Scope"
          >
            <option value="user">User Resources</option>
            <option value="default">Default Resources</option>
            <option value="all">All Resources</option>
          </Select>
        </div>

        <Button
          variant="secondary"
          size="md"
          onClick={() => refetch()}
          loading={isFetching}
          aria-label="Refresh intelligence data"
        >
          Refresh
        </Button>
      </FilterToolbar>

      {/* Table */}
      <Card padding={false}>
        <DataTable>
          <DataTableHead>
            <DataTableRow>
              <DataTableCell header>Service</DataTableCell>
              <DataTableCell header>Resource</DataTableCell>
              <DataTableCell header>Type</DataTableCell>
              <DataTableCell header>Region</DataTableCell>
              <DataTableCell header>Status</DataTableCell>
              <DataTableCell header>Allocated Cost</DataTableCell>
              <DataTableCell header>Attribution</DataTableCell>
              <DataTableCell header>CloudWatch Metrics</DataTableCell>
            </DataTableRow>
          </DataTableHead>
          <DataTableBody>
            {paginated.length > 0 ? (
              paginated.map((r) => (
                <IntelligenceRow key={`${r.account_id}-${r.resource_id}`} record={r} />
              ))
            ) : (
              <DataTableRow>
                <DataTableCell colSpan={8}>
                  <EmptyState
                    compact
                    title="No resources found"
                    description={
                      allRecords.length === 0
                        ? 'Ensure the account has been synced and cost data is available.'
                        : 'Adjust the filters above.'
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
              {startIdx + 1}–{Math.min(startIdx + ITEMS_PER_PAGE, totalItems)} of {totalItems}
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

// ---------------------------------------------------------------------------
// Row sub-component
// ---------------------------------------------------------------------------

function IntelligenceRow({ record: r }: { record: ResourceIntelligenceRecord }) {
  const hasCost = r.cost !== null
  const costStr = formatCost(r.cost, r.currency)
  const metricsAvail = r.metrics.status === 'available'
  const metricsData = r.metrics.metrics_with_data

  return (
    <DataTableRow>
      {/* Service */}
      <DataTableCell>
        <Badge variant={serviceBadgeVariant(r.service)}>{r.service}</Badge>
      </DataTableCell>

      {/* Resource */}
      <DataTableCell className="min-w-0 max-w-xs">
        <p
          className="font-medium font-mono text-xs truncate"
          title={r.resource_id}
        >
          {r.resource_id}
        </p>
        {typeof r.metadata?.name === 'string' && r.metadata.name && (
          <p className="text-[10px] text-[var(--cn-text-muted)] truncate">{r.metadata.name}</p>
        )}
      </DataTableCell>

      {/* Type */}
      <DataTableCell>
        <span className="text-xs font-mono text-[var(--cn-text-muted)]">{r.resource_type}</span>
      </DataTableCell>

      {/* Region */}
      <DataTableCell>
        <Badge variant="neutral">{r.region}</Badge>
      </DataTableCell>

      {/* Status */}
      <DataTableCell>
        {r.status ? (
          <Badge variant={statusVariant(r.status)} dot>{r.status}</Badge>
        ) : (
          <span className="text-[var(--cn-text-muted)]">—</span>
        )}
      </DataTableCell>

      {/* Allocated Cost */}
      <DataTableCell>
        {hasCost ? (
          <span className="tabular-nums font-medium text-emerald-400">{costStr}</span>
        ) : (
          <span className="text-[var(--cn-text-muted)]">—</span>
        )}
        {r.cost_detail.resources_in_pool && r.cost_detail.resources_in_pool > 1 && (
          <p
            className="text-[10px] text-[var(--cn-text-muted)]"
            title={`Cost shared equally across ${r.cost_detail.resources_in_pool} resources in this pool`}
          >
            ÷ {r.cost_detail.resources_in_pool}
          </p>
        )}
      </DataTableCell>

      {/* Attribution */}
      <DataTableCell>
        {r.cost_attribution === 'service_region_allocated' ? (
          <Badge variant="info">{ATTRIBUTION_LABEL.service_region_allocated}</Badge>
        ) : (
          <span className="text-[var(--cn-text-muted)]">—</span>
        )}
      </DataTableCell>

      {/* Metrics */}
      <DataTableCell>
        {r.metrics.status === 'unsupported' && (
          <span className="text-[var(--cn-text-muted)] text-xs">—</span>
        )}
        {r.metrics.status === 'unavailable' && (
          <span className="text-xs text-amber-400">Unavailable</span>
        )}
        {metricsAvail && metricsData.length === 0 && (
          <span className="text-xs text-[var(--cn-text-muted)]">No data</span>
        )}
        {metricsAvail && metricsData.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {metricsData.slice(0, 3).map((m) => (
              <span
                key={m}
                className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] bg-indigo-500/15 text-indigo-300 font-mono"
                title={m}
              >
                {m.length > 14 ? m.slice(0, 14) + '…' : m}
              </span>
            ))}
            {metricsData.length > 3 && (
              <span
                className="text-[10px] text-[var(--cn-text-muted)]"
                title={metricsData.slice(3).join(', ')}
              >
                +{metricsData.length - 3}
              </span>
            )}
          </div>
        )}
      </DataTableCell>
    </DataTableRow>
  )
}

export default IntelligencePage
