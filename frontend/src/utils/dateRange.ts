/** Build inclusive start/end ISO dates for cost analytics queries. */
export function buildDateRangeParams(daysWindow: number): { start_date: string; end_date: string } {
  const end = new Date()
  const start = new Date()
  start.setDate(end.getDate() - daysWindow)
  return {
    start_date: start.toISOString().slice(0, 10),
    end_date: end.toISOString().slice(0, 10),
  }
}
