import React from 'react'

interface MetricCardProps {
  label: string
  value: React.ReactNode
  hint?: string
  icon?: React.ReactNode
  trend?: React.ReactNode
  /** Extra className forwarded to the value element */
  valueClassName?: string
  /**
   * Optional semantic color for the value.
   * 'positive' → success green, 'negative' → error red, undefined → default text color.
   */
  valueIntent?: 'positive' | 'negative'
}

export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  hint,
  icon,
  trend,
  valueClassName = '',
  valueIntent,
}) => {
  const intentClass =
    valueIntent === 'positive'
      ? 'text-[var(--cn-success)]'
      : valueIntent === 'negative'
      ? 'text-[var(--cn-error)]'
      : ''

  return (
    <div className="cn-metric-card">
      <div className="flex items-start justify-between gap-3">
        <p className="cn-metric-label">{label}</p>
        {icon && <div className="cn-metric-icon">{icon}</div>}
      </div>
      {/* min-w-0 + overflow-wrap prevent long currency strings from bursting the card */}
      <p className={`cn-metric-value min-w-0 ${intentClass} ${valueClassName}`}>{value}</p>
      {trend && <div className="mt-2">{trend}</div>}
      {hint && <p className="cn-metric-hint">{hint}</p>}
    </div>
  )
}
