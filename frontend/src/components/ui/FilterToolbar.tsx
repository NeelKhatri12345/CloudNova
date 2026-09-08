import React from 'react'

interface FilterToolbarProps {
  children: React.ReactNode
  className?: string
}

export const FilterToolbar: React.FC<FilterToolbarProps> = ({ children, className = '' }) => (
  <div className={`cn-filter-toolbar ${className}`}>{children}</div>
)
