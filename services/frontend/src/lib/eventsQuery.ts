export interface EventRow {
  date_time: string
  server_ip: string
  server_host_name: string
  ip_address: string
  client_ip: string
  client_host_name: string
  server_type: string
  source_program: string
  database_name: string
  service_name: string
  db_user_name: string
  os_user: string
  uid_chain: string
  sql_verb: string
  object_name: string
  full_sql: string
  event_id?: string
  source_archive?: string
  source_filename?: string
  source_record_number?: number
  batch_id?: string
  sql_fingerprint?: string
}

export type SortField =
  | 'date_time'
  | 'server_host_name'
  | 'client_host_name'
  | 'database_name'
  | 'db_user_name'
  | 'sql_verb'
  | 'object_name'

export type SortDirection = 'asc' | 'desc'

export interface EventFilters {
  server_host_name?: string
  server_ip?: string
  ip_address?: string
  client_host_name?: string
  client_ip?: string
  server_type?: string
  source_program?: string
  database_name?: string
  service_name?: string
  db_user_name?: string
  os_user?: string
  uid_chain?: string
  sql_verb?: string
  object_name?: string
  full_sql?: string
}

export const FILTER_FIELD_LABELS: Record<keyof EventFilters, string> = {
  server_host_name: 'Server host name',
  server_ip: 'Server IP',
  ip_address: 'IP address',
  client_host_name: 'Client host name',
  client_ip: 'Client IP',
  server_type: 'Server type',
  source_program: 'Source program',
  database_name: 'Database name',
  service_name: 'Service name',
  db_user_name: 'Database user',
  os_user: 'OS user',
  uid_chain: 'UID chain',
  sql_verb: 'SQL verb',
  object_name: 'Object name',
  full_sql: 'Full SQL',
}

// Shown prominently on the form; the rest live under "More filters".
export const COMMON_FILTER_FIELDS: (keyof EventFilters)[] = [
  'db_user_name',
  'server_host_name',
  'server_ip',
  'database_name',
  'sql_verb',
  'object_name',
]

export const MORE_FILTER_FIELDS: (keyof EventFilters)[] = (
  Object.keys(FILTER_FIELD_LABELS) as (keyof EventFilters)[]
).filter((field) => !COMMON_FILTER_FIELDS.includes(field))

export const CSV_FIELD_ORDER: (keyof EventRow)[] = [
  'date_time',
  'server_ip',
  'server_host_name',
  'ip_address',
  'client_ip',
  'client_host_name',
  'server_type',
  'source_program',
  'database_name',
  'service_name',
  'db_user_name',
  'os_user',
  'uid_chain',
  'sql_verb',
  'object_name',
  'full_sql',
]

export const COLUMN_LABELS: Record<string, string> = {
  date_time: 'Date/time',
  ...FILTER_FIELD_LABELS,
}

// Shown by default; the rest are available via the Columns control.
export const DEFAULT_VISIBLE_COLUMNS: (keyof EventRow)[] = [
  'date_time',
  'server_host_name',
  'server_ip',
  'client_host_name',
  'client_ip',
  'database_name',
  'db_user_name',
  'os_user',
  'sql_verb',
  'object_name',
  'full_sql',
]

export const SORTABLE_FIELDS: SortField[] = [
  'date_time',
  'server_host_name',
  'client_host_name',
  'database_name',
  'db_user_name',
  'sql_verb',
  'object_name',
]

export const PAGE_SIZE_OPTIONS = [50, 100, 250, 500] as const

export const SQL_VERBS = [
  'SELECT',
  'INSERT',
  'UPDATE',
  'DELETE',
  'CREATE',
  'ALTER',
  'DROP',
  'GRANT',
  'REVOKE',
  'TRUNCATE',
  'MERGE',
  'CALL',
  'SHOW',
  'DESCRIBE',
  'EXPLAIN',
  'RENAME',
  'COMMENT',
  'BIG BAD ACTION', // "fish in the barrel" demonstration marker -- see lib/markerSuggestions.ts
] as const

export interface EventsQueryRequest {
  start_time: string
  end_time: string
  filters: EventFilters
  page: number
  page_size: number
  sort: { field: SortField; direction: SortDirection }
}

export interface EventsQueryResponse {
  generated_at: string
  query_duration_ms: number
  page: number
  page_size: number
  total_matching_rows: number
  total_pages: number
  sort: { field: SortField; direction: SortDirection }
  rows: EventRow[]
}

export type EventsQueryErrorKind = 'validation' | 'timeout' | 'network' | 'server'

export class EventsQueryError extends Error {
  readonly kind: EventsQueryErrorKind

  constructor(message: string, kind: EventsQueryErrorKind) {
    super(message)
    this.name = 'EventsQueryError'
    this.kind = kind
  }
}

/** Strips blank filter values before they ever leave the browser -- the
 * backend independently ignores/rejects them too, but there is no reason
 * to send them at all. */
export function buildFilters(raw: EventFilters): EventFilters {
  const filters: EventFilters = {}
  for (const [key, value] of Object.entries(raw) as [keyof EventFilters, string | undefined][]) {
    const trimmed = value?.trim()
    if (trimmed) {
      filters[key] = trimmed
    }
  }
  return filters
}

export async function postEventsQuery(
  baseUrl: string,
  request: EventsQueryRequest,
  signal?: AbortSignal,
): Promise<EventsQueryResponse> {
  let response: Response
  try {
    response = await fetch(`${baseUrl}/api/events/query`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
      signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    throw new EventsQueryError('backend unavailable', 'network')
  }

  if (response.ok) {
    return (await response.json()) as EventsQueryResponse
  }

  let message = 'unexpected server error'
  try {
    const body = (await response.json()) as { error?: string }
    if (body.error) message = body.error
  } catch {
    // Non-JSON error body -- fall back to the generic message above.
  }

  if (response.status === 400) {
    throw new EventsQueryError(message, 'validation')
  }
  if (response.status === 504) {
    throw new EventsQueryError(message, 'timeout')
  }
  if (response.status === 503) {
    throw new EventsQueryError(message, 'network')
  }
  throw new EventsQueryError(message, 'server')
}
