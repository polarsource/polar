export type NumberFormat = 'number' | 'compact'

// Pinned locale so server and client render identical strings (an unpinned
// Intl default would risk a hydration mismatch).
const formatters: Record<NumberFormat, Intl.NumberFormat> = {
  number: new Intl.NumberFormat('en-US'),
  compact: new Intl.NumberFormat('en-US', { notation: 'compact' }),
}

export function formatNumber(
  value: number | string,
  format: NumberFormat = 'number',
): string {
  const n = typeof value === 'number' ? value : Number(value)
  if (Number.isNaN(n)) return String(value)
  return formatters[format].format(n)
}
