import React from 'react'

interface CardProps {
  children: React.ReactNode
  className?: string
  hover?: boolean
  padding?: boolean
}

export const Card: React.FC<CardProps> = ({
  children,
  className = '',
  hover = false,
  padding = true,
}) => (
  <div
    className={`cn-card ${padding ? 'cn-card-padded' : ''} ${
      hover ? 'cn-card-hover' : ''
    } ${className}`}
  >
    {children}
  </div>
)

export const CardHeader: React.FC<{ children: React.ReactNode; className?: string }> = ({
  children,
  className = '',
}) => <div className={`cn-card-header ${className}`}>{children}</div>

export const CardBody: React.FC<{ children: React.ReactNode; className?: string }> = ({
  children,
  className = '',
}) => <div className={className}>{children}</div>

export const CardFooter: React.FC<{ children: React.ReactNode; className?: string }> = ({
  children,
  className = '',
}) => <div className={`cn-card-footer ${className}`}>{children}</div>
