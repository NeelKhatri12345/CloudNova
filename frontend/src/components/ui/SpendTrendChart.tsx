import React from 'react'

interface SpendTrendChartProps {
  data: Array<{ date: string; amount: number | string }>
  currency?: string
  height?: number
}

/** Simple bar chart from real spend data — no external chart library. */
export const SpendTrendChart: React.FC<SpendTrendChartProps> = ({
  data,
  height = 200,
}) => {
  if (!data.length) {
    return null
  }

  const amounts = data.map((d) =>
    typeof d.amount === 'string' ? parseFloat(d.amount) : d.amount
  )
  const max = Math.max(...amounts, 0.01)

  return (
    <div className="cn-spend-chart" style={{ height }}>
      <div className="cn-spend-chart-bars">
        {data.map((point, idx) => {
          const amt = amounts[idx]
          const pct = (amt / max) * 100
          return (
            <div key={point.date} className="cn-spend-chart-bar-wrap" title={`${point.date}: ${amt.toFixed(2)}`}>
              <div className="cn-spend-chart-bar" style={{ height: `${Math.max(pct, 2)}%` }} />
            </div>
          )
        })}
      </div>
      <div className="cn-spend-chart-labels">
        {data.length <= 14
          ? data.map((p) => (
              <span key={p.date} className="cn-spend-chart-label">
                {p.date.slice(5)}
              </span>
            ))
          : (
            <>
              <span className="cn-spend-chart-label">{data[0].date.slice(5)}</span>
              <span className="cn-spend-chart-label">{data[Math.floor(data.length / 2)].date.slice(5)}</span>
              <span className="cn-spend-chart-label">{data[data.length - 1].date.slice(5)}</span>
            </>
          )}
      </div>
    </div>
  )
}
