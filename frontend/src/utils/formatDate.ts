/**
 * Date formatting utilities for CloudNova UI.
 *
 * Prefer timeAgo() for table cells where recency matters.
 * Use fmtDateTime() for full timestamps in details / audit views.
 * Full ISO timestamps should always be accessible via `title` attributes.
 */

/**
 * Return a human-readable relative time string.
 *
 * Examples:
 *   "just now"
 *   "3m ago"
 *   "14h ago"
 *   "5d ago"
 *   "Sep 19, 2026"   (falls back to short date when > 7 days)
 */
export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (isNaN(date.getTime())) return '—'

  const diffMs = Date.now() - date.getTime()
  const diffSecs = Math.floor(diffMs / 1000)

  if (diffSecs < 60) return 'just now'
  if (diffSecs < 3600) return `${Math.floor(diffSecs / 60)}m ago`
  if (diffSecs < 86400) return `${Math.floor(diffSecs / 3600)}h ago`
  if (diffSecs < 7 * 86400) return `${Math.floor(diffSecs / 86400)}d ago`

  return date.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })
}

/**
 * Return a short localized date + time string.
 * e.g. "Sep 19, 2026, 10:23 AM"
 */
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (isNaN(date.getTime())) return '—'
  return date.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
