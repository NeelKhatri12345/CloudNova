/**
 * useAuth hook
 *
 * Combines Zustand auth state with TanStack Query mutations so
 * components get reactive auth status + optimistic UI.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuthStore } from '@store/authStore'
import { authService } from '@services/authService'
import type { UserLoginRequest, UserRegisterRequest } from '@/types/auth'

export function useAuth() {
  const queryClient = useQueryClient()
  const { user, isAuthenticated, setTokens, setUser, logout } = useAuthStore()

  // ── /auth/me — only runs when authenticated ──────────────────────────
  const { data: currentUser } = useQuery({
    queryKey: ['auth', 'me'],
    queryFn: authService.me,
    enabled: isAuthenticated,
    staleTime: 5 * 60 * 1000, // 5 min
    retry: false,
  })

  // ── Register ─────────────────────────────────────────────────────────
  const registerMutation = useMutation({
    mutationFn: (data: UserRegisterRequest) => authService.register(data),
  })

  // ── Login ────────────────────────────────────────────────────────────
  const loginMutation = useMutation({
    mutationFn: (data: UserLoginRequest) => authService.login(data),
    onSuccess: async (tokens) => {
      setTokens(tokens.access_token, tokens.refresh_token)
      // Immediately populate user from /me
      const me = await authService.me()
      setUser(me)
      queryClient.setQueryData(['auth', 'me'], me)
    },
  })

  // ── Logout ───────────────────────────────────────────────────────────
  const handleLogout = () => {
    logout()
    queryClient.clear()
  }

  return {
    /** Current user from Zustand (persisted) */
    user: currentUser ?? user,
    isAuthenticated,

    // Mutations
    login: loginMutation.mutateAsync,
    isLoggingIn: loginMutation.isPending,
    loginError: loginMutation.error,

    register: registerMutation.mutateAsync,
    isRegistering: registerMutation.isPending,
    registerError: registerMutation.error,

    logout: handleLogout,
  }
}
