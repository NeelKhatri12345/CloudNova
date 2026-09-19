import React from 'react'

// ─── Generic LoadingState (backward compatible) ───────────────────────────────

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

// ─── StatGridSkeleton ─────────────────────────────────────────────────────────
// Mimics a 3- or 4-column metric card row while data is loading.

interface StatGridSkeletonProps {
  columns?: 3 | 4
  className?: string
}

export const StatGridSkeleton: React.FC<StatGridSkeletonProps> = ({
  columns = 3,
  className = '',
}) => {
  const gridClass = columns === 4 ? 'cn-page-grid cn-page-grid-4' : 'cn-page-grid cn-page-grid-3'
  return (
    <div className={`${gridClass} animate-pulse ${className}`}>
      {Array.from({ length: columns }).map((_, i) => (
        <div key={i} className="cn-metric-card gap-3">
          <div className="flex items-start justify-between gap-3">
            <div className="h-3 w-24 bg-white/5 rounded" />
            <div className="w-8 h-8 bg-white/5 rounded-lg flex-shrink-0" />
          </div>
          <div className="h-8 w-32 bg-white/5 rounded" />
          <div className="h-3 w-20 bg-white/5 rounded mt-auto" />
        </div>
      ))}
    </div>
  )
}

// ─── TableSkeleton ────────────────────────────────────────────────────────────
// Renders a placeholder table body while rows are loading.

interface TableSkeletonProps {
  rows?: number
  columns?: number
  className?: string
}

export const TableSkeleton: React.FC<TableSkeletonProps> = ({
  rows = 5,
  columns = 4,
  className = '',
}) => (
  <div className={`cn-table-wrap animate-pulse ${className}`}>
    <table className="cn-table">
      <thead className="cn-table-head">
        <tr>
          {Array.from({ length: columns }).map((_, i) => (
            <th key={i} className="cn-table-th">
              <div className="h-3 bg-white/5 rounded w-20" />
            </th>
          ))}
        </tr>
      </thead>
      <tbody className="cn-table-body">
        {Array.from({ length: rows }).map((_, ri) => (
          <tr key={ri} className="cn-table-row">
            {Array.from({ length: columns }).map((_, ci) => (
              <td key={ci} className="cn-table-td">
                <div
                  className="h-4 bg-white/5 rounded"
                  style={{ width: `${55 + ((ri * 3 + ci * 7) % 35)}%` }}
                />
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  </div>
)

// ─── CardSkeleton ─────────────────────────────────────────────────────────────
// A single card-shaped skeleton block (stack N of them for content sections).

interface CardSkeletonProps {
  lines?: number
  className?: string
}

export const CardSkeleton: React.FC<CardSkeletonProps> = ({ lines = 3, className = '' }) => (
  <div className={`cn-card cn-card-padded animate-pulse ${className}`}>
    <div className="h-4 w-40 bg-white/5 rounded mb-4" />
    {Array.from({ length: lines }).map((_, i) => (
      <div
        key={i}
        className="h-3 bg-white/5 rounded mb-3"
        style={{ width: `${70 + (i % 3) * 10}%` }}
      />
    ))}
  </div>
)
