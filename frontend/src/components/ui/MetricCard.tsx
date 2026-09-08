import React from 'react'

interface MetricCardProps {
  label: string
  value: React.ReactNode
  hint?: string
  icon?: React.ReactNode
  trend?: React.ReactNode
  valueClassName?: string
}

export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  hint,
  icon,
  trend,
  valueClassName = '',
}) => (
  <div className="cn-metric-card">
    <div className="flex items-start justify-between gap-3">
      <p className="cn-metric-label">{label}</p>
      {icon && (
        <div className="cn-metric-icon">{icon}</div>
      )}
    </div>
    <p className={`cn-metric-value ${valueClassName}`}>{value}</p>
    {trend && <div className="mt-2">{trend}</div>}
    {hint && <p className="cn-metric-hint">{hint}</p>}
  </div>
)
