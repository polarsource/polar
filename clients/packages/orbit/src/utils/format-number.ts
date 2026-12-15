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
  if (typeof value === 'number') return formatters[format].format(value)
  const trimmed = value.trim()
  if (trimmed === '' || Number.isNaN(Number(trimmed))) return value
  // Intl formats numeric strings as exact decimals, so digits beyond a
  // double's precision survive.
  return formatters[format].format(trimmed as `${number}`)
}
