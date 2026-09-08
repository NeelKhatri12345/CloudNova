import React from 'react'

type AlertVariant = 'info' | 'success' | 'warning' | 'error'

interface AlertBannerProps {
  variant?: AlertVariant
  children: React.ReactNode
  onDismiss?: () => void
}

const variantClasses: Record<AlertVariant, string> = {
  info: 'cn-alert-info',
  success: 'cn-alert-success',
  warning: 'cn-alert-warning',
  error: 'cn-alert-error',
}

export const AlertBanner: React.FC<AlertBannerProps> = ({
  variant = 'info',
  children,
  onDismiss,
}) => (
  <div className={`cn-alert ${variantClasses[variant]}`}>
    <div className="flex-1 min-w-0">{children}</div>
    {onDismiss && (
      <button onClick={onDismiss} className="cn-alert-dismiss" aria-label="Dismiss">
        ×
      </button>
    )}
  </div>
)
