import React from 'react'
import { Card, Button } from '@components/ui'

const NotFoundPage: React.FC = () => {
  return (
    <div className="min-h-screen flex items-center justify-center p-6" style={{ background: 'var(--cn-bg)' }}>
      <Card className="w-full max-w-md text-center">
        <p className="text-5xl font-bold text-violet-400 mb-2">404</p>
        <h2 className="text-lg font-semibold text-[var(--cn-text)] mb-2">Page not found</h2>
        <p className="text-sm text-[var(--cn-text-muted)] mb-6">
          The page you are looking for does not exist or has been moved.
        </p>
        <Button to="/dashboard" className="w-full">
          Go to Dashboard
        </Button>
      </Card>
    </div>
  )
}

export default NotFoundPage
