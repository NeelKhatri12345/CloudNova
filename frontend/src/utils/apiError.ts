import axios from 'axios'

/** Log technical details; return a clean message for the UI. */
export function getApiErrorMessage(error: unknown, fallback: string): string {
  if (import.meta.env.DEV) {
    console.error('[CloudNova API]', error)
  }

  if (axios.isAxiosError(error)) {
    if (error.code === 'ECONNABORTED' || error.message.toLowerCase().includes('timeout')) {
      return 'The request is taking too long. The server may be busy with an AWS sync — please wait a moment and try again.'
    }

    if (!error.response) {
      return 'Unable to connect to CloudNova services. Please verify the backend is running and try again.'
    }

    const detail = error.response.data?.detail
    if (typeof detail === 'string' && detail.length > 0) {
      return detail
    }
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      const message = (detail as { message?: string }).message
      if (message) {
        return message
      }
    }
    if (Array.isArray(detail)) {
      return detail.map((item) => (typeof item === 'string' ? item : item?.msg)).filter(Boolean).join('; ')
    }

    if (error.response.status >= 500) {
      return 'CloudNova encountered a server error. Please try again.'
    }
  }

  if (error instanceof Error && error.message) {
    if (error.message.toLowerCase().includes('timeout')) {
      return 'The request timed out. Please try again.'
    }
  }

  return fallback
}

/** Format non-fatal sync errors for display in the UI. */
export function formatSyncErrors(errors: string[], maxItems = 3): string | null {
  if (!errors.length) return null
  const shown = errors.slice(0, maxItems).join(' ')
  const suffix = errors.length > maxItems ? ` (+${errors.length - maxItems} more)` : ''
  return `${shown}${suffix}`
}

/** User-facing message for AWS sync failures. */
export function getAwsSyncErrorMessage(error: unknown, operation: string): string {
  const base = getApiErrorMessage(error, `${operation} failed.`)
  if (base.includes('timeout') || base.includes('too long')) {
    return `AWS ${operation.toLowerCase()} is still running or took too long. Check IAM permissions and try again.`
  }
  if (base.includes('Failed to assume role') || base.includes('AccessDenied')) {
    return `AWS ${operation.toLowerCase()} failed. Check the IAM role permissions and try again.`
  }
  return base
}
