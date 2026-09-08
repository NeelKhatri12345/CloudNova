import React from 'react'

interface SectionHeaderProps {
  title: string
  description?: string
  action?: React.ReactNode
  badge?: React.ReactNode
}

export const SectionHeader: React.FC<SectionHeaderProps> = ({
  title,
  description,
  action,
  badge,
}) => (
  <div className="cn-section-header">
    <div className="min-w-0">
      <div className="flex items-center gap-2 flex-wrap">
        <h2 className="cn-section-title">{title}</h2>
        {badge}
      </div>
      {description && <p className="cn-section-desc">{description}</p>}
    </div>
    {action && <div className="cn-section-action shrink-0">{action}</div>}
  </div>
)
