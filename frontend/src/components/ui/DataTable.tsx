import React from 'react'

export const DataTable: React.FC<{ children: React.ReactNode; className?: string }> = ({
  children,
  className = '',
}) => (
  <div className={`cn-table-wrap ${className}`}>
    <table className="cn-table">{children}</table>
  </div>
)

export const DataTableHead: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <thead className="cn-table-head">{children}</thead>
)

export const DataTableBody: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <tbody className="cn-table-body">{children}</tbody>
)

export const DataTableRow: React.FC<{ children: React.ReactNode; className?: string }> = ({
  children,
  className = '',
}) => <tr className={`cn-table-row ${className}`}>{children}</tr>

export const DataTableCell: React.FC<{
  children: React.ReactNode
  className?: string
  header?: boolean
  colSpan?: number
}> = ({ children, className = '', header = false, colSpan }) => {
  const Tag = header ? 'th' : 'td'
  return (
    <Tag className={`${header ? 'cn-table-th' : 'cn-table-td'} ${className}`} colSpan={colSpan}>
      {children}
    </Tag>
  )
}
