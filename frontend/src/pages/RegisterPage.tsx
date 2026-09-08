import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '@hooks/index'
import { getApiErrorMessage } from '@/utils/apiError'
import { Card, Input, Button, AlertBanner } from '@components/ui'

const RegisterPage: React.FC = () => {
  const navigate = useNavigate()
  const { register, login, isRegistering, registerError } = useAuth()
  const [email, setEmail] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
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

  return (
    <Card className="w-full max-w-md">
      <div className="text-center mb-6">
        <div className="cn-sidebar-logo mx-auto mb-3">C</div>
        <h2 className="text-xl font-semibold text-[var(--cn-text)]">Get started</h2>
        <p className="text-sm text-[var(--cn-text-muted)] mt-1">Create your CloudNova account</p>
      </div>

      {errorMsg && (
        <div className="mb-4">
          <AlertBanner variant="error">{errorMsg}</AlertBanner>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <Input id="email" label="Email Address" type="email" placeholder="name@example.com" value={email} onChange={(e) => setEmail(e.target.value)} disabled={isLoading} />
        <Input id="username" label="Username" type="text" placeholder="johndoe" value={username} onChange={(e) => setUsername(e.target.value)} disabled={isLoading} />
        <Input id="password" label="Password" type="password" placeholder="••••••••" value={password} onChange={(e) => setPassword(e.target.value)} disabled={isLoading} />
        <Input id="confirmPassword" label="Confirm Password" type="password" placeholder="••••••••" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} disabled={isLoading} />
        <Button type="submit" loading={isLoading} className="w-full" size="lg">
          {isRegistering ? 'Creating Account…' : isLoggingInAfterRegister ? 'Signing In…' : 'Create Account'}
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
