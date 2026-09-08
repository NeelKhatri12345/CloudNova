import type { DailyServiceCostRecord } from '@/types/api'
import { toNumber } from './formatCurrency'

/** Sum per-service daily rows into one total per calendar day. */
export function aggregateRecordsByDate(
  records: DailyServiceCostRecord[],
): Array<{ date: string; amount: number }> {
  const totals = new Map<string, number>()

  for (const record of records) {
    const amount = toNumber(record.amount)
    totals.set(record.date, (totals.get(record.date) ?? 0) + amount)
  }

  return [...totals.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([date, amount]) => ({ date, amount }))
}

/** Inclusive day count between ISO date strings. */
export function inclusiveDayCount(startDate: string, endDate: string): number {
  const start = new Date(`${startDate}T00:00:00`)
  const end = new Date(`${endDate}T00:00:00`)
  const diffMs = end.getTime() - start.getTime()
  return Math.max(1, Math.round(diffMs / 86_400_000) + 1)
}
