import React from 'react'
import { toNumber } from '@/utils/formatCurrency'

interface ServiceBreakdownChartProps {
  data: Array<{ name: string; amount: number | string; percentage: number | string }>
  formatAmount: (amount: number | string | undefined) => string
  maxItems?: number
}

/** Horizontal bar chart for top services — no external chart library. */
export const ServiceBreakdownChart: React.FC<ServiceBreakdownChartProps> = ({
  data,
  formatAmount,
  maxItems = 8,
}) => {
  if (!data.length) return null

  const items = data.slice(0, maxItems)
  const maxAmount = Math.max(...items.map((item) => toNumber(item.amount)), 0.01)

  return (
    <div className="cn-service-breakdown">
      {items.map((item) => {
        const amount = toNumber(item.amount)
        const pct = (amount / maxAmount) * 100
        const formattedPct =
          typeof item.percentage === 'number'
            ? item.percentage.toFixed(1)
            : parseFloat(String(item.percentage)).toFixed(1)
        return (
          <div key={item.name} className="cn-service-breakdown-row">
            {/* Label: truncated with ellipsis, full name in title tooltip */}
            <span
              className="cn-service-breakdown-label"
              title={`${item.name} — ${formattedPct}% of total`}
            >
              {item.name}
            </span>
            {/* Bar */}
            <div
              className="cn-service-breakdown-bar-wrap"
              title={`${item.name}: ${formatAmount(amount)}`}
            >
              <div
                className="cn-service-breakdown-bar"
                style={{ width: `${Math.max(pct, 2)}%` }}
              />
            </div>
            {/* Amount */}
            <span className="cn-service-breakdown-value font-mono">
              {formatAmount(amount)}
            </span>
          </div>
        )
      })}
    </div>
  )
}
