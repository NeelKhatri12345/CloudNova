import React, { useState } from 'react'

interface SpendTrendChartProps {
  data: Array<{ date: string; amount: number | string }>
  currency?: string
  height?: number
}

/** Simple bar chart from real spend data — no external chart library. */
export const SpendTrendChart: React.FC<SpendTrendChartProps> = ({
  data,
  currency = '$',
  height = 200,
}) => {
  const [tooltip, setTooltip] = useState<{ idx: number; x: number; y: number } | null>(null)

  if (!data.length) return null

  const amounts = data.map((d) =>
    typeof d.amount === 'string' ? parseFloat(d.amount) : d.amount
  )
  const max = Math.max(...amounts, 0.01)

  // Compute Y-axis scale markers (0%, 50%, 100%)
  const yLabels = [
    { label: `${currency}${(max).toFixed(0)}`, pct: 100 },
    { label: `${currency}${(max / 2).toFixed(0)}`, pct: 50 },
    { label: `${currency}0`, pct: 0 },
  ]

  const hoveredPoint = tooltip !== null ? data[tooltip.idx] : null
  const hoveredAmt = hoveredPoint
    ? (typeof hoveredPoint.amount === 'string'
        ? parseFloat(hoveredPoint.amount)
        : hoveredPoint.amount
      ).toFixed(2)
    : null

  return (
    <div className="cn-spend-chart" style={{ height }} onMouseLeave={() => setTooltip(null)}>
      {/* Y-axis labels */}
      <div className="cn-spend-chart-y-axis" aria-hidden="true">
        {yLabels.map(({ label, pct }) => (
          <span key={pct} className="cn-spend-chart-y-label" style={{ bottom: `${pct}%` }}>
            {label}
          </span>
        ))}
      </div>

      {/* Bar area */}
      <div className="cn-spend-chart-inner">
        <div className="cn-spend-chart-bars">
          {data.map((point, idx) => {
            const amt = amounts[idx]
            const pct = (amt / max) * 100
            const isHovered = tooltip?.idx === idx
            return (
              <div
                key={point.date}
                className={`cn-spend-chart-bar-wrap ${isHovered ? 'cn-spend-chart-bar-wrap-active' : ''}`}
                onMouseEnter={(e) => {
                  const rect = e.currentTarget.getBoundingClientRect()
                  setTooltip({ idx, x: rect.left + rect.width / 2, y: rect.top })
                }}
              >
                <div
                  className={`cn-spend-chart-bar ${isHovered ? 'cn-spend-chart-bar-hovered' : ''}`}
                  style={{ height: `${Math.max(pct, 2)}%` }}
                />
              </div>
            )
          })}
        </div>

        {/* X-axis date labels */}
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
                <span className="cn-spend-chart-label">
                  {data[Math.floor(data.length / 2)].date.slice(5)}
                </span>
                <span className="cn-spend-chart-label">{data[data.length - 1].date.slice(5)}</span>
              </>
            )}
        </div>
      </div>

      {/* Floating tooltip rendered as a fixed overlay */}
      {tooltip !== null && hoveredPoint && hoveredAmt !== null && (
        <div
          className="cn-spend-chart-tooltip"
          style={{
            position: 'fixed',
            left: tooltip.x,
            top: tooltip.y - 8,
            transform: 'translate(-50%, -100%)',
            pointerEvents: 'none',
            zIndex: 50,
          }}
        >
          <span className="cn-spend-chart-tooltip-date">{hoveredPoint.date}</span>
          <span className="cn-spend-chart-tooltip-value">
            {currency}{hoveredAmt}
          </span>
        </div>
      )}
    </div>
  )
}
