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

// Inline SVG icons — no external dependency, pixel-perfect for each semantic state.
const VariantIcon: React.FC<{ variant: AlertVariant }> = ({ variant }) => {
  const base = 'flex-shrink-0 w-4 h-4'
  if (variant === 'info') {
    return (
      <svg className={base} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
        <path d="M8 1a7 7 0 1 0 0 14A7 7 0 0 0 8 1Zm0 3.25a.875.875 0 1 1 0 1.75.875.875 0 0 1 0-1.75ZM7.25 7h1.5v4.5h-1.5V7Z" />
      </svg>
    )
  }
  if (variant === 'success') {
    return (
      <svg className={base} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
        <path d="M8 1a7 7 0 1 0 0 14A7 7 0 0 0 8 1Zm3.03 5.03-3.75 3.75a.75.75 0 0 1-1.06 0l-1.5-1.5a.75.75 0 0 1 1.06-1.06l.97.97 3.22-3.22a.75.75 0 0 1 1.06 1.06Z" />
      </svg>
    )
  }
  if (variant === 'warning') {
    return (
      <svg className={base} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
        <path d="M8.982 1.566a1.13 1.13 0 0 0-1.96 0L.165 13.233c-.457.778.091 1.767.98 1.767h13.713c.889 0 1.438-.99.98-1.767L8.982 1.566ZM8 5c.535 0 .954.462.9.995l-.35 3.507a.552.552 0 0 1-1.1 0L7.1 5.995A.905.905 0 0 1 8 5Zm.002 6a1 1 0 1 1 0 2 1 1 0 0 1 0-2Z" />
      </svg>
    )
  }
  // error
  return (
    <svg className={base} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M8 1a7 7 0 1 0 0 14A7 7 0 0 0 8 1ZM7.25 4.75h1.5v4.5h-1.5v-4.5Zm.75 7a.875.875 0 1 1 0-1.75.875.875 0 0 1 0 1.75Z" />
    </svg>
  )
}

export const AlertBanner: React.FC<AlertBannerProps> = ({
  variant = 'info',
  children,
  onDismiss,
}) => (
  <div className={`cn-alert ${variantClasses[variant]}`}>
    <VariantIcon variant={variant} />
    <div className="flex-1 min-w-0">{children}</div>
    {onDismiss && (
      <button onClick={onDismiss} className="cn-alert-dismiss" aria-label="Dismiss alert">
        <svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor" aria-hidden="true">
          <path d="M1.293 1.293a1 1 0 0 1 1.414 0L7 5.586l4.293-4.293a1 1 0 1 1 1.414 1.414L8.414 7l4.293 4.293a1 1 0 0 1-1.414 1.414L7 8.414l-4.293 4.293a1 1 0 0 1-1.414-1.414L5.586 7 1.293 2.707a1 1 0 0 1 0-1.414Z" />
        </svg>
      </button>
    )}
  </div>
)
