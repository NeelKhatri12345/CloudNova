import React from 'react'

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string
  hint?: string
}

export const Select: React.FC<SelectProps> = ({
  label,
  hint,
  className = '',
  id,
  children,
  ...props
}) => (
  <div className="cn-field">
    {label && (
      <label htmlFor={id} className="cn-label">
        {label}
      </label>
    )}
    <select id={id} className={`cn-select ${className}`} {...props}>
      {children}
    </select>
    {hint && <p className="cn-field-hint">{hint}</p>}
  </div>
)
