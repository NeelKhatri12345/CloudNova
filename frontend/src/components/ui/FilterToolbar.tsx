import React, { useState } from 'react'

interface FilterToolbarProps {
  children: React.ReactNode
  className?: string
  /**
   * Label shown on the mobile collapse toggle button.
   * Defaults to "Filters".
   */
  collapseLabel?: string
  /**
   * When true the toolbar always renders expanded (no collapse toggle).
   * Defaults to false — toggle is shown only on small screens.
   */
  alwaysExpanded?: boolean
}

export const FilterToolbar: React.FC<FilterToolbarProps> = ({
  children,
  className = '',
  collapseLabel = 'Filters',
  alwaysExpanded = false,
}) => {
  const [expanded, setExpanded] = useState(false)

  return (
    <div className={`cn-filter-toolbar ${className}`}>
      {/* Mobile toggle — hidden on sm+ screens */}
      {!alwaysExpanded && (
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="cn-filter-toggle sm:hidden"
          aria-expanded={expanded}
        >
          {/* Funnel icon */}
          <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
            <path d="M1.5 2A1.5 1.5 0 0 1 3 .5h10A1.5 1.5 0 0 1 14.5 2v1.379a1.5 1.5 0 0 1-.44 1.06l-4.31 4.311a1.5 1.5 0 0 0-.44 1.061V13.5a.5.5 0 0 1-.276.447l-3 1.5A.5.5 0 0 1 5.5 15V9.81a1.5 1.5 0 0 0-.44-1.06L.939 4.44A1.5 1.5 0 0 1 .5 3.38V2A1.5 1.5 0 0 1 1.5 2Z" />
          </svg>
          <span>{collapseLabel}</span>
          <svg
            width="12"
            height="12"
            viewBox="0 0 12 12"
            fill="currentColor"
            aria-hidden="true"
            className={`transition-transform duration-200 ${expanded ? 'rotate-180' : ''}`}
          >
            <path d="M2.22 4.22a.75.75 0 0 1 1.06 0L6 6.94l2.72-2.72a.75.75 0 1 1 1.06 1.06l-3.25 3.25a.75.75 0 0 1-1.06 0L2.22 5.28a.75.75 0 0 1 0-1.06Z" />
          </svg>
        </button>
      )}

      {/*
        Filter controls:
        - On sm+: always visible, flex-wrap layout (existing desktop behaviour)
        - On mobile: shown/hidden based on expanded state (unless alwaysExpanded)
      */}
      <div
        className={[
          'cn-filter-controls',
          alwaysExpanded ? '' : expanded ? 'cn-filter-controls-open' : 'cn-filter-controls-closed',
        ]
          .filter(Boolean)
          .join(' ')}
      >
        {children}
      </div>
    </div>
  )
}
