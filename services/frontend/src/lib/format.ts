const BYTE_UNITS = ['B', 'KB', 'MB', 'GB', 'TB'] as const

/**
 * Decimal (1000-based) byte formatting -- KB/MB/GB, not binary KiB/MiB/GiB.
 * Chosen to match the task's own example labels exactly ("842 KB",
 * "18.4 MB", "1.8 GB"), which are decimal-style unit names. B and KB are
 * shown as whole numbers; MB and above get one decimal place -- again
 * matching those examples precisely (compare "842 KB" with no decimal
 * against "18.4 MB" with one).
 */
export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'

  const rawExponent = Math.floor(Math.log(bytes) / Math.log(1000))
  const exponent = Math.max(0, Math.min(rawExponent, BYTE_UNITS.length - 1))
  const value = bytes / Math.pow(1000, exponent)
  const decimals = exponent <= 1 ? 0 : 1

  return `${value.toFixed(decimals)} ${BYTE_UNITS[exponent]}`
}

/** Thousands-separated integer, e.g. 683241 -> "683,241". */
export function formatCount(value: number): string {
  return value.toLocaleString('en-US')
}

/** Elapsed time between isoTimestamp and now, e.g. "2h 14m" or "9m". */
export function formatAge(isoTimestamp: string, now: Date = new Date()): string {
  const then = new Date(isoTimestamp)
  const diffMs = Math.max(0, now.getTime() - then.getTime())
  const totalMinutes = Math.floor(diffMs / 60000)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60

  return hours > 0 ? `${hours}h ${minutes}m` : `${minutes}m`
}

/** Shortens long text for a table cell preview, e.g. long SQL statements --
 * the full, untruncated value stays available in the data itself (and in
 * the event details view); this only affects what's rendered inline. */
export function truncateText(value: string, maxLength = 80): string {
  if (value.length <= maxLength) return value
  return `${value.slice(0, maxLength)}…`
}
