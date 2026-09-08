import React from 'react'

type BadgeVariant =
  | 'default'
  | 'success'
  | 'warning'
  | 'error'
  | 'info'
  | 'purple'
  | 'neutral'

interface BadgeProps {
  variant?: BadgeVariant
  children: React.ReactNode
  className?: string
  dot?: boolean
}

const variantClasses: Record<BadgeVariant, string> = {
  default: 'cn-badge-default',
  success: 'cn-badge-success',
  warning: 'cn-badge-warning',
  error: 'cn-badge-error',
  info: 'cn-badge-info',
  purple: 'cn-badge-purple',
  neutral: 'cn-badge-neutral',
}

export const Badge: React.FC<BadgeProps> = ({
  variant = 'default',
  children,
  className = '',
  dot = false,
}) => (
  <span className={`cn-badge ${variantClasses[variant]} ${className}`}>
    {dot && <span className="cn-badge-dot" />}
    {children}
  </span>
)
