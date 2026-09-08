import React from 'react'

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string
  hint?: string
  error?: string
}

export const Input: React.FC<InputProps> = ({
  label,
  hint,
  error,
  className = '',
  id,
  ...props
}) => (
  <div className="cn-field">
    {label && (
      <label htmlFor={id} className="cn-label">
        {label}
      </label>
    )}
    <input id={id} className={`cn-input ${error ? 'cn-input-error' : ''} ${className}`} {...props} />
    {hint && !error && <p className="cn-field-hint">{hint}</p>}
    {error && <p className="cn-field-error">{error}</p>}
  </div>
)
