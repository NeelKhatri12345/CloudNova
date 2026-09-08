import React from 'react'

interface LoadingStateProps {
  rows?: number
  className?: string
}

export const LoadingState: React.FC<LoadingStateProps> = ({ rows = 3, className = '' }) => (
  <div className={`cn-page animate-pulse ${className}`}>
    {Array.from({ length: rows }).map((_, i) => (
      <div key={i} className="h-24 bg-white/5 rounded-lg border border-[var(--cn-border)]" />
    ))}
  </div>
)
