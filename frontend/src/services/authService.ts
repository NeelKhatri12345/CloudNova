/**
 * Auth service
 *
 * Thin wrapper around the auth API endpoints.
 * Called by useAuth hook and TanStack Query mutations.
 */
import { apiClient } from './api'
import type {
  UserRegisterRequest,
  UserLoginRequest,
  TokenResponse,
  UserResponse,
} from '@/types/auth'

const AUTH_BASE = '/api/v1/auth'

export const authService = {
  register: (body: UserRegisterRequest): Promise<UserResponse> =>
    apiClient.post<UserResponse>(`${AUTH_BASE}/register`, body),

  login: (body: UserLoginRequest): Promise<TokenResponse> =>
    apiClient.post<TokenResponse>(`${AUTH_BASE}/login`, body),

  refresh: (refreshToken: string): Promise<TokenResponse> =>
    apiClient.post<TokenResponse>(`${AUTH_BASE}/refresh`, { refresh_token: refreshToken }),

  me: (): Promise<UserResponse> =>
    apiClient.get<UserResponse>(`${AUTH_BASE}/me`),
}
