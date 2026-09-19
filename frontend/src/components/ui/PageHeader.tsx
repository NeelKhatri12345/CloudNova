import React from 'react'

interface PageHeaderProps {
  title: React.ReactNode
  subtitle?: React.ReactNode
  actions?: React.ReactNode
  className?: string
}

/**
 * Reusable page-level header.
 * Renders a consistent title/subtitle block with an optional right-side actions slot.
 * Used at the top of every main page inside MainLayout.
 */
export const PageHeader: React.FC<PageHeaderProps> = ({
  title,
  subtitle,
  actions,
  className = '',
}) => (
  <div className={`cn-page-header ${className}`}>
    <div className="cn-page-header-text">
      <h1 className="cn-page-title">{title}</h1>
      {subtitle && <p className="cn-page-subtitle">{subtitle}</p>}
    </div>
    {actions && <div className="cn-page-header-actions">{actions}</div>}
  </div>
)
