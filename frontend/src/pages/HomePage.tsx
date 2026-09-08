import React, { useState } from 'react'
import { useDashboard, useAuth } from '@hooks/index'
import { getApiErrorMessage } from '@/utils/apiError'
import {
  MetricCard,
  Card,
  CardHeader,
  CardBody,
  Button,
  Badge,
  EmptyState,
  SpendTrendChart,
  SectionHeader,
} from '@components/ui'

function getGreeting(): string {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

const HomePage: React.FC = () => {
  const [daysWindow, setDaysWindow] = useState(30)
  const { data: dashboard, isLoading, error, refetch } = useDashboard(daysWindow)
  const { user } = useAuth()

  const formatCurrency = (amount: number | string | undefined) => {
    const value = typeof amount === 'string' ? parseFloat(amount) : amount
    if (value === undefined || isNaN(value)) return '$0.00'
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: dashboard?.currency || 'USD',
    }).format(value)
  }

  const displayName = user?.username || 'there'

  if (isLoading) {
    return (
      <div className="cn-page animate-pulse">
        <div className="cn-welcome-banner">
          <div className="h-5 w-48 bg-white/5 rounded" />
        </div>
        <div className="cn-page-grid cn-page-grid-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="cn-metric-card h-[120px]" />
          ))}
        </div>
        <div className="cn-dashboard-main">
          <div className="cn-card cn-card-padded h-72" />
          <div className="cn-card cn-card-padded h-72" />
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="cn-page">
        <EmptyState
          icon={
            <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.5">
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
          }
          title="Unable to load dashboard"
          description={getApiErrorMessage(error, 'Could not load dashboard data.')}
          action={{ label: 'Retry', onClick: () => refetch() }}
        />
      </div>
    )
  }

  const hasAccounts = dashboard && dashboard.account_count > 0
  const hasSpendData = dashboard && dashboard.total_spend > 0

  if (!hasAccounts) {
    return (
      <div className="cn-page animate-fade-in">
        <EmptyState
          icon={
            <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.5">
              <path strokeLinecap="round" strokeLinejoin="round" d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10" />
            </svg>
          }
          title="Connect your first AWS account"
          description="CloudNova aggregates and visualizes resource costs across multiple AWS regions and accounts. Connect an account to begin."
          action={{ label: 'Connect AWS Account', href: '/accounts' }}
        />
      </div>
    )
  }

  const avgDailySpend = hasSpendData ? dashboard.total_spend / daysWindow : 0

  return (
    <div className="cn-page animate-fade-in">
      {/* Welcome banner */}
      <div className="cn-welcome-banner">
        <div>
          <p className="cn-welcome-greeting">{getGreeting()}, {displayName}</p>
          <p className="cn-welcome-sub">Here&apos;s an overview of your connected AWS infrastructure.</p>
        </div>
        {hasAccounts && (
          <div className="flex items-center gap-1 bg-[var(--cn-bg-input)] border border-[var(--cn-border)] p-1 rounded-lg">
            {[30, 90, 180].map((days) => (
              <button
                key={days}
                type="button"
                onClick={() => setDaysWindow(days)}
                className={`px-3 py-1.5 text-xs font-medium rounded-md transition-all cursor-pointer ${
                  daysWindow === days
                    ? 'bg-violet-600/20 text-violet-300 border border-violet-500/30'
                    : 'text-[var(--cn-text-muted)] hover:text-[var(--cn-text)]'
                }`}
              >
                {days}d
              </button>
            ))}
          </div>
        )}
      </div>

      {/* KPI metrics */}
      <div className="cn-page-grid cn-page-grid-3">
        <MetricCard
          label="Total Spend"
          value={formatCurrency(hasSpendData ? dashboard.total_spend : 0)}
          hint={`Trailing ${daysWindow}d window`}
          icon={
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.5">
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
          }
          trend={
            hasSpendData && dashboard.month_over_month ? (
              <Badge variant={(dashboard.month_over_month.change_amount || 0) <= 0 ? 'success' : 'error'}>
                {(dashboard.month_over_month.change_amount || 0) <= 0 ? '↓' : '↑'}{' '}
                {Math.abs(Number(dashboard.month_over_month.change_pct || 0)).toFixed(1)}% vs prev month
              </Badge>
            ) : undefined
          }
        />
        <MetricCard
          label="Daily Average"
          value={formatCurrency(avgDailySpend)}
          hint={hasSpendData ? `Averaged over ${daysWindow} days` : 'No daily data aggregated'}
          icon={
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.5">
              <path strokeLinecap="round" strokeLinejoin="round" d="M7 12l3-3 3 3 4-4M8 21l4-4 4 4M3 4h18M4 4h16v12a1 1 0 01-1 1H5a1 1 0 01-1-1V4z" />
            </svg>
          }
        />
        <MetricCard
          label="Connected Accounts"
          value={dashboard.account_count}
          hint={`${dashboard.account_count} active credential${dashboard.account_count !== 1 ? 's' : ''}`}
          icon={
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.5">
              <path strokeLinecap="round" strokeLinejoin="round" d="M3 15a4 4 0 004 4h9a5 5 0 10-.1-9.999 5.002 5.002 0 10-9.78 2.096A4.001 4.001 0 003 15z" />
            </svg>
          }
        />
      </div>

      {/* Main dashboard grid */}
      <div className="cn-dashboard-main">
        {/* Spend overview */}
        <Card>
          <CardHeader>
            <SectionHeader
              title="Spend Overview"
              description={
                hasSpendData
                  ? `${dashboard.window_start} → ${dashboard.window_end}`
                  : 'Cost data will appear after synchronization'
              }
            />
          </CardHeader>
          <CardBody>
            {hasSpendData ? (
              dashboard.spend_trend?.length || dashboard.daily_spend?.length ? (
                <SpendTrendChart
                  data={dashboard.spend_trend?.length ? dashboard.spend_trend : dashboard.daily_spend}
                  height={240}
                />
              ) : (
                <EmptyState
                  compact
                  title="Spend records synced"
                  description="Daily trend points are not yet available for this window. Service and region breakdowns are shown below."
                />
              )
            ) : (
              <EmptyState
                compact
                title="No spend data yet"
                description="Run a cost sync from AWS Accounts or wait for the background scheduler to aggregate Cost Explorer data."
                action={{ label: 'Sync Accounts', href: '/accounts' }}
              />
            )}
          </CardBody>
        </Card>

        {/* Account health */}
        <Card>
          <CardHeader>
            <SectionHeader title="Account Health" description="Connected account status" />
          </CardHeader>
          <CardBody>
            <div className="space-y-3">
              {dashboard.connected_accounts.map((acct) => (
                <div
                  key={acct.id}
                  className="flex items-center justify-between gap-3 p-3 rounded-lg bg-[var(--cn-bg-input)] border border-[var(--cn-border)]"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-[var(--cn-text)] truncate">
                      {acct.account_name || acct.aws_account_id}
                    </p>
                    <p className="text-xs text-[var(--cn-text-muted)] font-mono truncate">{acct.aws_account_id}</p>
                  </div>
                  <Badge variant="success" dot>Active</Badge>
                </div>
              ))}
              {dashboard.connected_accounts.length === 0 && (
                <p className="text-sm text-[var(--cn-text-muted)]">No account details available.</p>
              )}
            </div>
            <div className="mt-4 pt-4 border-t border-[var(--cn-border)]">
              <Button variant="outline" size="sm" to="/accounts">Manage Accounts</Button>
            </div>
          </CardBody>
        </Card>
      </div>

      {/* Service & region breakdown */}
      {hasSpendData && (
        <div className="cn-page-grid cn-page-grid-2">
          <Card>
            <CardHeader>
              <SectionHeader
                title="Top Services"
                description="Highest spend by AWS service"
                badge={<Badge variant="purple">{dashboard.top_services.length} services</Badge>}
              />
            </CardHeader>
            <CardBody>
              {dashboard.top_services.length > 0 ? (
                <div className="space-y-4">
                  {dashboard.top_services.map((service, idx) => (
                    <div key={idx}>
                      <div className="flex justify-between text-sm mb-1.5">
                        <span className="font-medium text-[var(--cn-text)] truncate pr-4">{service.name}</span>
                        <span className="text-[var(--cn-text-secondary)] shrink-0">
                          {formatCurrency(service.amount)}{' '}
                          <span className="text-[var(--cn-text-muted)]">({Number(service.percentage).toFixed(1)}%)</span>
                        </span>
                      </div>
                      <div className="cn-progress-bar">
                        <div className="cn-progress-fill" style={{ width: `${Math.max(service.percentage, 2)}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-[var(--cn-text-muted)] py-4 text-center">No service records in window.</p>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader>
              <SectionHeader
                title="Top Regions"
                description="Geographic spend distribution"
                badge={<Badge variant="info">{dashboard.top_regions.length} regions</Badge>}
              />
            </CardHeader>
            <CardBody>
              {dashboard.top_regions.length > 0 ? (
                <div className="space-y-4">
                  {dashboard.top_regions.map((region, idx) => (
                    <div key={idx}>
                      <div className="flex justify-between text-sm mb-1.5">
                        <span className="font-medium text-[var(--cn-text)]">{region.name || 'Global'}</span>
                        <span className="text-[var(--cn-text-secondary)] shrink-0">
                          {formatCurrency(region.amount)}{' '}
                          <span className="text-[var(--cn-text-muted)]">({Number(region.percentage).toFixed(1)}%)</span>
                        </span>
                      </div>
                      <div className="cn-progress-bar">
                        <div className="cn-progress-fill" style={{ width: `${Math.max(region.percentage, 2)}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-[var(--cn-text-muted)] py-4 text-center">No region records in window.</p>
              )}
            </CardBody>
          </Card>
        </div>
      )}

      {/* No spend empty prompt */}
      {!hasSpendData && (
        <Card>
          <EmptyState
            compact
            icon={
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.5">
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 1121.21 7.89M9 11l3 3L22 4" />
              </svg>
            }
            title="No spend details aggregated yet"
            description="Your accounts are connected. Run a synchronization to pull cost data from AWS Cost Explorer."
            action={{ label: 'Sync Accounts', href: '/accounts' }}
          />
        </Card>
      )}
    </div>
  )
}

export default HomePage
