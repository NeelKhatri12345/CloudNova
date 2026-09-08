/** Parse API decimal strings and format as localized currency. */
export function formatCurrency(
  amount: number | string | undefined,
  currency = 'USD',
): string {
  const value = typeof amount === 'string' ? parseFloat(amount) : amount
  if (value === undefined || Number.isNaN(value)) return '$0.00'
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency,
  }).format(value)
}

/** Coerce API decimal strings to numbers. */
export function toNumber(value: number | string | undefined): number {
  if (value === undefined) return 0
  const parsed = typeof value === 'string' ? parseFloat(value) : value
  return Number.isNaN(parsed) ? 0 : parsed
}
