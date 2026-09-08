/**
 * Auth domain types — mirrors the backend auth schemas exactly.
 */

export interface UserRegisterRequest {
  email: string
  /** 3–30 chars: letters, digits, dot, underscore, hyphen */
  username: string
  password: string
}

export interface UserLoginRequest {
  email: string
  password: string
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: 'bearer'
}

export interface RefreshTokenRequest {
  refresh_token: string
}

export interface UserResponse {
  id: number
  email: string
  username: string
  is_active: boolean
}

/** Shape stored in Zustand auth slice */
export interface AuthState {
  user: UserResponse | null
  accessToken: string | null
  refreshToken: string | null
  isAuthenticated: boolean
}
