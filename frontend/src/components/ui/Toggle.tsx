import React from 'react'

interface ToggleProps {
  checked: boolean
  onChange: (checked: boolean) => void
  label?: string
  description?: string
  id?: string
}

export const Toggle: React.FC<ToggleProps> = ({
  checked,
  onChange,
  label,
  description,
  id,
}) => (
  <div className="cn-toggle-row">
    {(label || description) && (
      <div className="min-w-0">
        {label && <p className="cn-toggle-label">{label}</p>}
        {description && <p className="cn-toggle-desc">{description}</p>}
      </div>
    )}
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className={`cn-toggle ${checked ? 'cn-toggle-on' : ''}`}
    >
      <span className="cn-toggle-thumb" />
    </button>
  </div>
)
