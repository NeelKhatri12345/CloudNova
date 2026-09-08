/**
 * Auth Zustand store
 *
 * Single source of truth for authentication state.
 * Tokens are persisted to localStorage so they survive page reloads.
 * The axios client reads tokens from here via getAccessToken().
 */
import { create } from 'zustand'
import { persist, createJSONStorage } from 'zustand/middleware'
import type { AuthState, UserResponse } from '@/types/auth'

interface AuthActions {
  setTokens: (accessToken: string, refreshToken: string) => void
  setUser: (user: UserResponse) => void
  logout: () => void
  getAccessToken: () => string | null
  getRefreshToken: () => string | null
}

type AuthStore = AuthState & AuthActions

const initialState: AuthState = {
  user: null,
  accessToken: null,
  refreshToken: null,
  isAuthenticated: false,
}

export const useAuthStore = create<AuthStore>()(
  persist(
    (set, get) => ({
      ...initialState,

      setTokens: (accessToken, refreshToken) =>
        set({ accessToken, refreshToken, isAuthenticated: true }),

      setUser: (user) => set({ user }),

      logout: () => set({ ...initialState }),

      getAccessToken: () => get().accessToken,
      getRefreshToken: () => get().refreshToken,
    }),
    {
      name: 'cloudnova-auth',
      storage: createJSONStorage(() => localStorage),
      // Only persist tokens + user; isAuthenticated is derived on rehydration
      partialize: (state) => ({
        accessToken: state.accessToken,
        refreshToken: state.refreshToken,
        user: state.user,
        isAuthenticated: state.isAuthenticated,
      }),
    }
  )
)

/** Convenience selector — use outside React components (e.g. in axios interceptor) */
export const getAccessToken = () => useAuthStore.getState().getAccessToken()
export const getRefreshToken = () => useAuthStore.getState().getRefreshToken()
export const logoutUser = () => useAuthStore.getState().logout()
