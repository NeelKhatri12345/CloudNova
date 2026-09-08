import React, { useState, useMemo, useEffect } from 'react'
import { useCostAnalysis, useAwsAccounts } from '@hooks/index'
import {
  Card,
  CardHeader,
  CardBody,
  Button,
  Badge,
  Select,
  FilterToolbar,
  MetricCard,
  SectionHeader,
  SpendTrendChart,
  ServiceBreakdownChart,
  DataTable,
  DataTableHead,
  DataTableBody,
  DataTableRow,
  DataTableCell,
  EmptyState,
  LoadingState,
  AlertBanner,
} from '@components/ui'
import { getApiErrorMessage } from '@/utils/apiError'
import { aggregateRecordsByDate, inclusiveDayCount } from '@/utils/costTransforms'
import { formatCurrency, toNumber } from '@/utils/formatCurrency'

const CostsPage: React.FC = () => {
  const [daysWindow, setDaysWindow] = useState(30)
  const [selectedAccountId, setSelectedAccountId] = useState<number | null>(null)

  const { data: accountsData } = useAwsAccounts()
  const connectedAccounts = accountsData?.accounts ?? []

  useEffect(() => {
    if (connectedAccounts.length === 0) {
      setSelectedAccountId(null)
      return
    }
    if (
      selectedAccountId === null ||
      !connectedAccounts.some((account) => account.id === selectedAccountId)
    ) {
      setSelectedAccountId(connectedAccounts[0].id)
    }
  }, [connectedAccounts, selectedAccountId])

  const accountId = selectedAccountId ?? 0

  const {
    daily,
    services: servicesQuery,
    refetchAll,
    isLoading,
    isFetching,
    error,
  } = useCostAnalysis(accountId, daysWindow)

  const handleRefresh = () => {
    refetchAll()
  }

  const currency = servicesQuery.data?.currency || daily.data?.currency || 'USD'
  const fmt = (amount: number | string | undefined) => formatCurrency(amount, currency)

  const {
    totalCost,
    windowHint,
    serviceEntries,
    dailyTrend,
    topService,
    dayCount,
  } = useMemo(() => {
    const serviceData = servicesQuery.data
    const dailyData = daily.data

    if (!serviceData && !dailyData) {
      return {
        totalCost: 0,
        windowHint: '',
        serviceEntries: [],
        dailyTrend: [],
        topService: null as { name: string; amount: number | string } | null,
        dayCount: daysWindow,
      }
    }

    const startDate = serviceData?.start_date ?? dailyData?.start_date ?? ''
    const endDate = serviceData?.end_date ?? dailyData?.end_date ?? ''
    const entries = serviceData?.services ?? []
    const total =
      serviceData !== undefined
        ? toNumber(serviceData.total_cost)
        : toNumber(dailyData?.total_cost)

    return {
      totalCost: total,
      windowHint: startDate && endDate ? `${startDate} → ${endDate}` : '',
      serviceEntries: entries,
      dailyTrend: aggregateRecordsByDate(dailyData?.records ?? []),
      topService: entries[0] ?? null,
      dayCount:
        startDate && endDate ? inclusiveDayCount(startDate, endDate) : daysWindow,
    }
  }, [servicesQuery.data, daily.data, daysWindow])

  const avgDailyCost = totalCost / dayCount
  const errorMessage = error
    ? getApiErrorMessage(error, 'Could not fetch cost data from AWS Cost Explorer.')
    : null

  const hasNoAccounts = connectedAccounts.length === 0
  const hasData = totalCost > 0 || serviceEntries.length > 0 || dailyTrend.length > 0

  return (
    <div className="cn-page animate-fade-in">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-[var(--cn-text)] tracking-tight">Cost Analysis</h1>
          <p className="text-xs text-[var(--cn-text-secondary)] mt-0.5">Understand spending trends across accounts, services, and regions</p>
        </div>
      </div>

      <FilterToolbar>
        <div className="w-full sm:w-48">
          <Select
            label="Account"
            value={selectedAccountId ?? ''}
            onChange={(e) => setSelectedAccountId(Number(e.target.value))}
            disabled={hasNoAccounts}
          >
            {connectedAccounts.map((acct) => (
              <option key={acct.id} value={acct.id}>
                {acct.account_name || acct.aws_account_id}
              </option>
            ))}
          </Select>
        </div>
        <div className="w-full sm:w-40">
          <Select
            label="Time Range"
            value={daysWindow}
            onChange={(e) => setDaysWindow(Number(e.target.value))}
          >
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
            <option value={180}>Last 180 days</option>
          </Select>
        </div>
        <div className="w-full sm:w-44">
          <Select
            label="Cost Metric"
            value="UnblendedCost"
            disabled
            title="Unblended cost from AWS Cost Explorer"
          >
            <option value="UnblendedCost">Unblended Cost</option>
          </Select>
        </div>
        <div className="flex items-end">
          <Button
            onClick={handleRefresh}
            loading={isFetching}
            disabled={!accountId || hasNoAccounts}
          >
            Refresh Analytics
          </Button>
        </div>
      </FilterToolbar>

      {!hasNoAccounts && (
        <AlertBanner variant="info">
          Cost data is fetched live from AWS Cost Explorer for the selected account.
          Ensure the connected IAM role includes <code>ce:GetCostAndUsage</code>.
        </AlertBanner>
      )}

      {hasNoAccounts ? (
        <EmptyState
          title="No accounts connected"
          description="Connect an AWS account to view live cost analysis."
          action={{ label: 'Connect Account', href: '/accounts' }}
        />
      ) : isLoading ? (
        <LoadingState rows={4} />
      ) : errorMessage ? (
        <EmptyState
          title="Failed to load cost analysis"
          description={errorMessage}
          action={{ label: 'Retry', onClick: handleRefresh }}
        />
      ) : (
        <>
          <div className="cn-page-grid cn-page-grid-4">
            <MetricCard label="Total Cost" value={fmt(totalCost)} hint={windowHint} />
            <MetricCard
              label="Daily Average"
              value={fmt(avgDailyCost)}
              hint={`Over ${dayCount} days`}
            />
            <MetricCard
              label="Top Service"
              value={topService?.name ?? '—'}
              hint={topService ? fmt(topService.amount) : 'No service data'}
            />
            <MetricCard
              label="Number of Services"
              value={String(serviceEntries.length)}
              hint="With billable usage"
            />
          </div>

          <div className="cn-page-grid cn-page-grid-2">
            <Card>
              <CardHeader>
                <SectionHeader
                  title="Daily Cost Trend"
                  description="Total daily spend over the selected period"
                />
              </CardHeader>
              <CardBody>
                {dailyTrend.length > 0 ? (
                  <SpendTrendChart data={dailyTrend} height={220} />
                ) : (
                  <EmptyState
                    compact
                    title="No daily cost data"
                    description="No Cost Explorer usage was recorded for this period."
                  />
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader>
                <SectionHeader
                  title="Service Cost Breakdown"
                  description="Top services by spend"
                  badge={<Badge variant="purple">{serviceEntries.length} services</Badge>}
                />
              </CardHeader>
              <CardBody>
                {serviceEntries.length > 0 ? (
                  <ServiceBreakdownChart
                    data={serviceEntries}
                    formatAmount={fmt}
                  />
                ) : (
                  <EmptyState
                    compact
                    title="No service breakdown"
                    description="No service-level costs were returned for this period."
                  />
                )}
              </CardBody>
            </Card>
          </div>

          <Card padding={false}>
            <div className="cn-card-padded">
              <SectionHeader
                title="Service Cost Table"
                description="Full service-level breakdown with percentage share"
              />
            </div>
            {serviceEntries.length > 0 ? (
              <DataTable>
                <DataTableHead>
                  <DataTableRow>
                    <DataTableCell header>Service</DataTableCell>
                    <DataTableCell header>Cost</DataTableCell>
                    <DataTableCell header>Percentage</DataTableCell>
                  </DataTableRow>
                </DataTableHead>
                <DataTableBody>
                  {serviceEntries.map((svc) => (
                    <DataTableRow key={svc.name}>
                      <DataTableCell className="font-medium">{svc.name}</DataTableCell>
                      <DataTableCell className="font-mono">{fmt(svc.amount)}</DataTableCell>
                      <DataTableCell className="text-[var(--cn-text-muted)]">
                        {toNumber(svc.percentage).toFixed(1)}%
                      </DataTableCell>
                    </DataTableRow>
                  ))}
                </DataTableBody>
              </DataTable>
            ) : (
              <div className="px-5 pb-5">
                <EmptyState
                  compact
                  title="No service data"
                  description={
                    hasData
                      ? 'Service totals are unavailable for this period.'
                      : 'No Cost Explorer data was returned for this account and date range.'
                  }
                />
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  )
}

export default CostsPage
