/**
 * Common Type Definitions
 * 
 * Shared types used throughout the application
 */

export interface BaseEntity {
  id: number
  created_at: string
  updated_at: string
}

export type Status = 'idle' | 'loading' | 'success' | 'error'

export interface LoadingState {
  status: Status
  error: string | null
}

export interface SelectOption {
  value: string | number
  label: string
}

export type SortOrder = 'asc' | 'desc'

export interface SortConfig {
  field: string
  order: SortOrder
}
