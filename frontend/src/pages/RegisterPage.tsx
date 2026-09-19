import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '@hooks/index'
import { getApiErrorMessage } from '@/utils/apiError'
import { Card, Button, AlertBanner } from '@components/ui'

const RegisterPage: React.FC = () => {
  const navigate = useNavigate()
  const { register, login, isRegistering, registerError } = useAuth()
  const [email, setEmail] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [validationError, setValidationError] = useState<string | null>(null)
  const [isLoggingInAfterRegister, setIsLoggingInAfterRegister] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setValidationError(null)

    if (!email || !username || !password || !confirmPassword) {
      setValidationError('Please fill in all fields.')
      return
    }

    const usernameRegex = /^[a-zA-Z0-9._-]{3,30}$/
    if (!usernameRegex.test(username)) {
      setValidationError('Username must be 3–30 characters (letters, numbers, ., _, -).')
      return
    }

    if (password.length < 8) {
      setValidationError('Password must be at least 8 characters long.')
      return
    }

    if (password !== confirmPassword) {
      setValidationError('Passwords do not match.')
      return
    }

    try {
      await register({ email, username, password })
      setIsLoggingInAfterRegister(true)
      await login({ email, password })
      navigate('/dashboard', { replace: true })
    } catch {
      setIsLoggingInAfterRegister(false)
    }
  }

  const errorMsg =
    validationError ||
    (registerError ? getApiErrorMessage(registerError, 'Registration failed.') : null)

  const isLoading = isRegistering || isLoggingInAfterRegister

  // Password strength hint (purely visual)
  const passwordStrength =
    password.length === 0
      ? null
      : password.length < 8
        ? 'weak'
        : password.length < 12
          ? 'fair'
          : 'strong'

  const PasswordToggle = ({ show, onToggle }: { show: boolean; onToggle: () => void }) => (
    <button
      type="button"
      onClick={onToggle}
      className="absolute right-3 top-1/2 -translate-y-1/2 text-[var(--cn-text-muted)] hover:text-[var(--cn-text-secondary)] transition-colors"
      aria-label={show ? 'Hide password' : 'Show password'}
      tabIndex={-1}
    >
      {show ? (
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
  )

  return (
    <Card className="w-full max-w-sm">
      {/* Branding */}
      <div className="text-center mb-7">
        <div className="cn-sidebar-logo mx-auto mb-4 w-12 h-12 text-base">CN</div>
        <h1 className="text-xl font-bold text-[var(--cn-text)] tracking-tight">CloudNova</h1>
        <p className="text-sm text-[var(--cn-text-muted)] mt-1">Create your account</p>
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
            disabled={isLoading}
            autoComplete="email"
          />
        </div>

        {/* Username */}
        <div className="cn-field">
          <label htmlFor="username" className="cn-label">Username</label>
          <input
            id="username"
            type="text"
            className="cn-input"
            placeholder="johndoe"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            disabled={isLoading}
            autoComplete="username"
          />
          <p className="mt-1 text-[10px] text-[var(--cn-text-muted)]">
            3–30 characters: letters, numbers, . _ -
          </p>
        </div>

        {/* Password */}
        <div className="cn-field">
          <label htmlFor="password" className="cn-label">Password</label>
          <div className="relative">
            <input
              id="password"
              type={showPassword ? 'text' : 'password'}
              className="cn-input pr-10"
              placeholder="Min. 8 characters"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={isLoading}
              autoComplete="new-password"
            />
            <PasswordToggle show={showPassword} onToggle={() => setShowPassword(v => !v)} />
          </div>
          {/* Strength indicator */}
          {passwordStrength && (
            <div className="flex items-center gap-2 mt-1.5">
              <div className="flex gap-1 flex-1">
                {(['weak', 'fair', 'strong'] as const).map((level) => (
                  <div
                    key={level}
                    className={`h-1 flex-1 rounded-full transition-colors ${
                      passwordStrength === 'weak' && level === 'weak'
                        ? 'bg-red-500'
                        : passwordStrength === 'fair' && (level === 'weak' || level === 'fair')
                          ? 'bg-amber-400'
                          : passwordStrength === 'strong'
                            ? 'bg-emerald-500'
                            : 'bg-[var(--cn-border)]'
                    }`}
                  />
                ))}
              </div>
              <span className={`text-[10px] font-medium shrink-0 ${
                passwordStrength === 'weak'
                  ? 'text-red-400'
                  : passwordStrength === 'fair'
                    ? 'text-amber-400'
                    : 'text-emerald-400'
              }`}>
                {passwordStrength.charAt(0).toUpperCase() + passwordStrength.slice(1)}
              </span>
            </div>
          )}
        </div>

        {/* Confirm Password */}
        <div className="cn-field">
          <label htmlFor="confirmPassword" className="cn-label">Confirm Password</label>
          <div className="relative">
            <input
              id="confirmPassword"
              type={showConfirm ? 'text' : 'password'}
              className={`cn-input pr-10 ${
                confirmPassword && confirmPassword !== password
                  ? 'border-red-500/50 focus:border-red-500 focus:ring-red-500/20'
                  : ''
              }`}
              placeholder="••••••••"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              disabled={isLoading}
              autoComplete="new-password"
            />
            <PasswordToggle show={showConfirm} onToggle={() => setShowConfirm(v => !v)} />
          </div>
          {confirmPassword && confirmPassword !== password && (
            <p className="mt-1 text-[10px] text-red-400">Passwords do not match</p>
          )}
        </div>

        <Button type="submit" loading={isLoading} className="w-full" size="lg">
          {isRegistering
            ? 'Creating Account…'
            : isLoggingInAfterRegister
              ? 'Signing In…'
              : 'Create Account'}
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-[var(--cn-text-muted)]">
        Already have an account?{' '}
        <Link to="/login" className="text-violet-400 hover:text-violet-300 font-medium">
          Sign In
        </Link>
      </p>
    </Card>
  )
}

export default RegisterPage
