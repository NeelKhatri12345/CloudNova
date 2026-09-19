import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '@hooks/index'
import { getApiErrorMessage } from '@/utils/apiError'
import { Card, Button, AlertBanner } from '@components/ui'

const LoginPage: React.FC = () => {
  const navigate = useNavigate()
  const { login, isLoggingIn, loginError } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [validationError, setValidationError] = useState<string | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setValidationError(null)
    if (!email || !password) {
      setValidationError('Please enter both email and password.')
      return
    }
    try {
      await login({ email, password })
      navigate('/dashboard', { replace: true })
    } catch {
      // loginError state handles display
    }
  }

  const errorMsg =
    validationError || (loginError ? getApiErrorMessage(loginError, 'Login failed.') : null)

  return (
    <Card className="w-full max-w-sm">
      {/* Branding */}
      <div className="text-center mb-7">
        <div className="cn-sidebar-logo mx-auto mb-4 w-12 h-12 text-base">CN</div>
        <h1 className="text-xl font-bold text-[var(--cn-text)] tracking-tight">CloudNova</h1>
        <p className="text-sm text-[var(--cn-text-muted)] mt-1">Sign in to your workspace</p>
      </div>

      {errorMsg && (
        <div className="mb-4">
          <AlertBanner variant="error">{errorMsg}</AlertBanner>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Email */}
        <div className="cn-field">
          <label htmlFor="email" className="cn-label">Email Address</label>
          <input
            id="email"
            type="email"
            className="cn-input"
            placeholder="name@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={isLoggingIn}
            autoComplete="email"
          />
        </div>

        {/* Password with show/hide toggle */}
        <div className="cn-field">
          <label htmlFor="password" className="cn-label">Password</label>
          <div className="relative">
            <input
              id="password"
              type={showPassword ? 'text' : 'password'}
              className="cn-input pr-10"
              placeholder="••••••••"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={isLoggingIn}
              autoComplete="current-password"
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-[var(--cn-text-muted)] hover:text-[var(--cn-text-secondary)] transition-colors"
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              tabIndex={-1}
            >
              {showPassword ? (
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
                </svg>
              ) : (
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
                </svg>
              )}
            </button>
          </div>
        </div>

        <Button
          type="submit"
          loading={isLoggingIn}
          className="w-full"
          size="lg"
        >
          Sign In
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-[var(--cn-text-muted)]">
        New to CloudNova?{' '}
        <Link to="/register" className="text-violet-400 hover:text-violet-300 font-medium">
          Create an account
        </Link>
      </p>
    </Card>
  )
}

export default LoginPage
