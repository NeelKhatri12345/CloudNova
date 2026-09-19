import React from 'react'
import { Link } from 'react-router-dom'
import { Button } from '@components/ui'

const NotFoundPage: React.FC = () => {
  return (
    <div className="min-h-screen flex items-center justify-center p-6" style={{ background: 'var(--cn-bg)' }}>
      <div className="text-center max-w-sm w-full">
        {/* Brand mark */}
        <div className="cn-sidebar-logo mx-auto mb-6 w-12 h-12 text-base">CN</div>

        {/* 404 */}
        <p className="text-6xl font-black text-violet-400/60 mb-2 tabular-nums tracking-tight">404</p>
        <h1 className="text-lg font-semibold text-[var(--cn-text)] mb-2">Page not found</h1>
        <p className="text-sm text-[var(--cn-text-muted)] mb-8 leading-relaxed">
          The page you are looking for does not exist or has been moved.
        </p>

        <div className="flex flex-col sm:flex-row gap-3 justify-center">
          <Button to="/dashboard" variant="primary" size="lg">
            Go to Dashboard
          </Button>
          <Link
            to="/recommendations"
            className="inline-flex items-center justify-center px-4 py-2 text-sm font-medium text-[var(--cn-text-secondary)] hover:text-white transition-colors"
          >
            View Recommendations
          </Link>
        </div>
      </div>
    </div>
  )
}

export default NotFoundPage
