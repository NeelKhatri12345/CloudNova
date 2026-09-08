import React from 'react'
import { Link } from 'react-router-dom'
import { Button } from './Button'

interface ChartPlaceholderProps {
  title: string
  description?: string
  action?: { label: string; onClick?: () => void; href?: string }
  height?: string
}

export const ChartPlaceholder: React.FC<ChartPlaceholderProps> = ({
  title,
  description,
  action,
  height = '280px',
}) => (
  <div className="cn-chart-placeholder" style={{ minHeight: height }}>
    <div className="cn-chart-grid" aria-hidden="true" />
    <div className="cn-chart-placeholder-content">
      <div className="cn-chart-placeholder-icon">
        <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.5">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 3v18h18M7 16l4-4 4 4 5-6" />
        </svg>
      </div>
      <p className="cn-chart-placeholder-title">{title}</p>
      {description && <p className="cn-chart-placeholder-desc">{description}</p>}
      {action &&
        (action.href ? (
          <Link to={action.href} className="cn-btn cn-btn-primary cn-btn-sm mt-3">
            {action.label}
          </Link>
        ) : (
          <Button size="sm" onClick={action.onClick} className="mt-3">
            {action.label}
          </Button>
        ))}
    </div>
  </div>
)
