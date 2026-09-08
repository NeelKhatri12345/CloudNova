import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '@hooks/index'
import { getApiErrorMessage } from '@/utils/apiError'
import { Card, Input, Button, AlertBanner } from '@components/ui'

const LoginPage: React.FC = () => {
  const navigate = useNavigate()
  const { login, isLoggingIn, loginError } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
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

  const errorMsg = validationError || (loginError ? getApiErrorMessage(loginError, 'Login failed.') : null)

  return (
    <Card className="w-full max-w-md">
      <div className="text-center mb-6">
        <div className="cn-sidebar-logo mx-auto mb-3">C</div>
        <h2 className="text-xl font-semibold text-[var(--cn-text)]">Welcome back</h2>
        <p className="text-sm text-[var(--cn-text-muted)] mt-1">Sign in to your CloudNova workspace</p>
      </div>

      {errorMsg && (
        <div className="mb-4">
          <AlertBanner variant="error">{errorMsg}</AlertBanner>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <Input
          id="email"
          label="Email Address"
          type="email"
          placeholder="name@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          disabled={isLoggingIn}
        />
        <Input
          id="password"
          label="Password"
          type="password"
          placeholder="••••••••"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          disabled={isLoggingIn}
        />
        <Button type="submit" loading={isLoggingIn} className="w-full" size="lg">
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
