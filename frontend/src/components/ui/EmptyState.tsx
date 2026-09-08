import React from 'react'
import { Link } from 'react-router-dom'
import { Button } from './Button'

interface EmptyStateProps {
  icon?: React.ReactNode
  title: string
  description?: string
  action?: {
    label: string
    onClick?: () => void
    href?: string
  }
  secondaryAction?: {
    label: string
    onClick?: () => void
    href?: string
  }
  compact?: boolean
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  icon,
  title,
  description,
  action,
  secondaryAction,
  compact = false,
}) => (
  <div className={`cn-empty-state ${compact ? 'cn-empty-state-compact' : ''}`}>
    {icon && <div className="cn-empty-icon">{icon}</div>}
    <h3 className="cn-empty-title">{title}</h3>
    {description && <p className="cn-empty-desc">{description}</p>}
    {(action || secondaryAction) && (
      <div className="cn-empty-actions">
        {action &&
          (action.href ? (
            <Link to={action.href} className="cn-btn cn-btn-primary cn-btn-md">
              {action.label}
            </Link>
          ) : (
            <Button onClick={action.onClick}>{action.label}</Button>
          ))}
        {secondaryAction &&
          (secondaryAction.href ? (
            <Link to={secondaryAction.href} className="cn-btn cn-btn-secondary cn-btn-md">
              {secondaryAction.label}
            </Link>
          ) : (
            <Button variant="secondary" onClick={secondaryAction.onClick}>
              {secondaryAction.label}
            </Button>
          ))}
      </div>
    )}
  </div>
)
