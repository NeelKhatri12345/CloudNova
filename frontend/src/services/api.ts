/**
 * Axios API client
 *
 * - Reads the Bearer token from the Zustand auth store (no direct localStorage access)
 * - On 401, attempts a silent token refresh via /api/v1/auth/refresh
 * - On refresh failure, logs the user out and redirects to /login
 * - Per-request timeouts for long-running AWS sync operations
 */
import axios, { AxiosInstance, AxiosError } from 'axios'
import type { HealthResponse, ReadinessResponse } from '@/types/api'
import type { TokenResponse } from '@/types/auth'
import { getAccessToken, getRefreshToken, logoutUser, useAuthStore } from '@store/authStore'
import { API_TIMEOUT_DEFAULT } from './apiTimeouts'

const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

export interface RequestOptions {
  timeout?: number
}

class ApiClient {
  readonly client: AxiosInstance
  private refreshPromise: Promise<string> | null = null

  constructor() {
    this.client = axios.create({
      baseURL: BASE_URL,
      timeout: API_TIMEOUT_DEFAULT,
      headers: { 'Content-Type': 'application/json' },
    })

    this.client.interceptors.request.use((config) => {
      const token = getAccessToken()
      if (token) config.headers.Authorization = `Bearer ${token}`
      return config
    })

    this.client.interceptors.response.use(
      (response) => response,
      async (error: AxiosError) => {
        const original = error.config as typeof error.config & { _retry?: boolean }

        const isAuthRequest = original?.url?.includes('/auth/login') || original?.url?.includes('/auth/register')

        if (error.response?.status === 401 && !original?._retry && !isAuthRequest) {
          original._retry = true

          try {
            const newAccessToken = await this._refreshAccessToken()
            if (original) original.headers!.Authorization = `Bearer ${newAccessToken}`
            return this.client(original!)
          } catch {
            logoutUser()
            window.location.href = '/login'
          }
        }

        return Promise.reject(error)
      }
    )
  }

  private async _refreshAccessToken(): Promise<string> {
    if (this.refreshPromise) return this.refreshPromise

    this.refreshPromise = (async () => {
      const refreshToken = getRefreshToken()
      if (!refreshToken) throw new Error('No refresh token')

      const { data } = await axios.post<TokenResponse>(
        `${BASE_URL}/api/v1/auth/refresh`,
        { refresh_token: refreshToken }
      )

      useAuthStore.getState().setTokens(data.access_token, data.refresh_token)
      return data.access_token
    })().finally(() => {
      this.refreshPromise = null
    })

    return this.refreshPromise
  }

  async getHealth(): Promise<HealthResponse> {
    const { data } = await this.client.get<HealthResponse>('/health')
    return data
  }

  async getReadiness(): Promise<ReadinessResponse> {
    const { data } = await this.client.get<ReadinessResponse>('/health/ready')
    return data
  }

  async get<T>(endpoint: string, params?: Record<string, unknown>, options?: RequestOptions): Promise<T> {
    const { data } = await this.client.get<T>(endpoint, {
      params,
      timeout: options?.timeout ?? API_TIMEOUT_DEFAULT,
    })
    return data
  }

  async post<T>(endpoint: string, body?: unknown, options?: RequestOptions): Promise<T> {
    const { data } = await this.client.post<T>(endpoint, body, {
      timeout: options?.timeout ?? API_TIMEOUT_DEFAULT,
    })
    return data
  }

  async put<T>(endpoint: string, body?: unknown, options?: RequestOptions): Promise<T> {
    const { data } = await this.client.put<T>(endpoint, body, {
      timeout: options?.timeout ?? API_TIMEOUT_DEFAULT,
    })
    return data
  }

  async patch<T>(endpoint: string, body?: unknown, options?: RequestOptions): Promise<T> {
    const { data } = await this.client.patch<T>(endpoint, body, {
      timeout: options?.timeout ?? API_TIMEOUT_DEFAULT,
    })
    return data
  }

  async delete<T>(endpoint: string, options?: RequestOptions): Promise<T> {
    const { data } = await this.client.delete<T>(endpoint, {
      timeout: options?.timeout ?? API_TIMEOUT_DEFAULT,
    })
    return data
  }
}

export const apiClient = new ApiClient()
