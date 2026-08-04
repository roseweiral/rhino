// All conversions here explicitly pin the "Europe/London" IANA zone via
// Intl's `timeZone` option, rather than relying on `Date`'s implicit local
// timezone. That keeps behaviour identical regardless of what timezone the
// browser (or a CI/Docker test runner) actually happens to be set to --
// which matters because London itself moves between GMT (UTC+0) and BST
// (UTC+1) across the year, so a fixed offset would be wrong for half of it.
const LONDON_TZ = 'Europe/London'

function partsMap(formatter: Intl.DateTimeFormat, date: Date): Record<string, string> {
  const map: Record<string, string> = {}
  for (const part of formatter.formatToParts(date)) {
    map[part.type] = part.value
  }
  return map
}

const LONDON_WALL_CLOCK_FORMAT = new Intl.DateTimeFormat('en-US', {
  timeZone: LONDON_TZ,
  hourCycle: 'h23',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})

/** Minutes London civil time is ahead of UTC at this instant: 0 on GMT
 * days, 60 on BST days. Derived from Intl's own IANA tzdata rather than a
 * hardcoded DST rule, so it stays correct as daylight-saving rules or
 * transition dates change in future years. */
function londonOffsetMinutesAt(utcInstant: Date): number {
  const map = partsMap(LONDON_WALL_CLOCK_FORMAT, utcInstant)
  const asIfUtc = Date.UTC(
    Number(map.year),
    Number(map.month) - 1,
    Number(map.day),
    Number(map.hour),
    Number(map.minute),
    Number(map.second),
  )
  return (asIfUtc - utcInstant.getTime()) / 60000
}

/** Converts a London-local "YYYY-MM-DD" + "HH:MM" (as entered by the user)
 * into a UTC ISO 8601 string with a trailing 'Z', which is what the query
 * API expects. Resolves the correct GMT/BST offset by first guessing, then
 * re-checking the offset at the resulting instant -- a query only ever
 * runs for "now-ish" ranges, so we don't need to handle the twice-a-year
 * ambiguous/nonexistent clock-change hour precisely. */
export function londonInputsToUtcIso(dateStr: string, timeStr: string): string {
  const [year, month, day] = dateStr.split('-').map(Number)
  const [hour, minute] = timeStr.split(':').map(Number)
  const naiveUtcMs = Date.UTC(year, month - 1, day, hour, minute, 0)

  let offsetMinutes = londonOffsetMinutesAt(new Date(naiveUtcMs))
  let utcMs = naiveUtcMs - offsetMinutes * 60000

  const refinedOffset = londonOffsetMinutesAt(new Date(utcMs))
  if (refinedOffset !== offsetMinutes) {
    offsetMinutes = refinedOffset
    utcMs = naiveUtcMs - offsetMinutes * 60000
  }

  return new Date(utcMs).toISOString().replace(/\.\d{3}Z$/, 'Z')
}

const LONDON_DATE_INPUT_FORMAT = new Intl.DateTimeFormat('en-CA', {
  timeZone: LONDON_TZ,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})

const LONDON_TIME_INPUT_FORMAT = new Intl.DateTimeFormat('en-GB', {
  timeZone: LONDON_TZ,
  hourCycle: 'h23',
  hour: '2-digit',
  minute: '2-digit',
})

/** The inverse of londonInputsToUtcIso: given a UTC instant, the
 * London-local "YYYY-MM-DD" / "HH:MM" pair suitable for <input type="date">
 * / <input type="time"> values. */
export function utcIsoToLondonInputs(isoString: string): { date: string; time: string } {
  const date = new Date(isoString)
  return {
    date: LONDON_DATE_INPUT_FORMAT.format(date), // en-CA formats as YYYY-MM-DD
    time: LONDON_TIME_INPUT_FORMAT.format(date),
  }
}

const LONDON_DISPLAY_FORMAT = new Intl.DateTimeFormat('en-GB', {
  timeZone: LONDON_TZ,
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

const LONDON_TIME_ONLY_FORMAT = new Intl.DateTimeFormat('en-GB', {
  timeZone: LONDON_TZ,
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** "4 August 2026, 16:40" -- the London display format used throughout the
 * Query screen (table cells, event details, query summary). */
export function formatLondonDateTime(isoString: string): string {
  const map = partsMap(LONDON_DISPLAY_FORMAT, new Date(isoString))
  return `${map.day} ${map.month} ${map.year}, ${map.hour}:${map.minute}`
}

/** "4 August 2026, 16:40 to 16:50" -- the query summary's visible range,
 * matching the task spec's example exactly. Only the start carries the
 * full date; the end is understood to be the same London day. */
export function formatLondonRange(startIso: string, endIso: string): string {
  const start = formatLondonDateTime(startIso)
  const endMap = partsMap(LONDON_TIME_ONLY_FORMAT, new Date(endIso))
  return `${start} to ${endMap.hour}:${endMap.minute}`
}

const UTC_DISPLAY_FORMAT = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'UTC',
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})

/** The event-details view must also show the original UTC timestamp
 * alongside the London one. */
export function formatUtcDateTime(isoString: string): string {
  const map = partsMap(UTC_DISPLAY_FORMAT, new Date(isoString))
  return `${map.day} ${map.month} ${map.year}, ${map.hour}:${map.minute}:${map.second} UTC`
}

export interface LondonRangeInputs {
  startDate: string
  startTime: string
  endDate: string
  endTime: string
}

/** The screen's default range: the ten minutes up to "now", expressed as
 * London-local date/time input values. */
export function getDefaultLondonRangeInputs(now: Date = new Date()): LondonRangeInputs {
  const tenMinutesAgo = new Date(now.getTime() - 10 * 60 * 1000)
  const start = utcIsoToLondonInputs(tenMinutesAgo.toISOString())
  const end = utcIsoToLondonInputs(now.toISOString())
  return { startDate: start.date, startTime: start.time, endDate: end.date, endTime: end.time }
}
