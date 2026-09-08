/**
 * AuthLayout
 *
 * Wraps public routes (login, register, forgot-password).
 * Redirects authenticated users to the dashboard.
 */
import { Navigate, Outlet } from 'react-router-dom'
import { useAuthStore } from '@store/authStore'

export default function AuthLayout() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)

  if (isAuthenticated) {
    return <Navigate to="/dashboard" replace />
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-6" style={{ background: 'var(--cn-bg)' }}>
      <Outlet />
    </div>
  )
}
