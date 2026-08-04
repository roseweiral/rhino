import { afterEach, describe, expect, it, vi } from 'vitest'
import { buildFilters, EventsQueryError, postEventsQuery, type EventsQueryRequest } from './eventsQuery'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('buildFilters', () => {
  it('trims whitespace without otherwise modifying the value', () => {
    expect(buildFilters({ db_user_name: '  engineer123  ' })).toEqual({ db_user_name: 'engineer123' })
  })

  it('drops blank and whitespace-only values entirely', () => {
    expect(buildFilters({ db_user_name: '', server_host_name: '   ', object_name: 'orders.customers' })).toEqual({
      object_name: 'orders.customers',
    })
  })

  it('drops undefined values', () => {
    expect(buildFilters({ db_user_name: undefined })).toEqual({})
  })
})

const SAMPLE_REQUEST: EventsQueryRequest = {
  start_time: '2026-08-04T15:40:00Z',
  end_time: '2026-08-04T15:50:00Z',
  filters: {},
  page: 1,
  page_size: 100,
  sort: { field: 'date_time', direction: 'desc' },
}

describe('postEventsQuery error mapping', () => {
  it('maps HTTP 400 to a validation error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: 'bad range' }), { status: 400 })))
    await expect(postEventsQuery('http://localhost:8084', SAMPLE_REQUEST)).rejects.toMatchObject({
      kind: 'validation',
      message: 'bad range',
    })
  })

  it('maps HTTP 504 to a timeout error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: 'query timed out' }), { status: 504 })))
    await expect(postEventsQuery('http://localhost:8084', SAMPLE_REQUEST)).rejects.toMatchObject({
      kind: 'timeout',
    })
  })

  it('maps HTTP 503 to a network error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: 'unavailable' }), { status: 503 })))
    await expect(postEventsQuery('http://localhost:8084', SAMPLE_REQUEST)).rejects.toMatchObject({
      kind: 'network',
    })
  })

  it('maps other non-2xx statuses to a generic server error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: 'boom' }), { status: 500 })))
    await expect(postEventsQuery('http://localhost:8084', SAMPLE_REQUEST)).rejects.toMatchObject({
      kind: 'server',
      message: 'boom',
    })
  })

  it('maps a fetch-level failure (network down) to a network error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(postEventsQuery('http://localhost:8084', SAMPLE_REQUEST)).rejects.toMatchObject({
      kind: 'network',
      message: 'backend unavailable',
    })
  })

  it('returns the parsed response on success', async () => {
    const body = { ...SAMPLE_REQUEST, generated_at: '2026-08-04T15:50:02Z', query_duration_ms: 10, total_matching_rows: 0, total_pages: 0, rows: [] }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 200 })))
    const result = await postEventsQuery('http://localhost:8084', SAMPLE_REQUEST)
    expect(result.total_matching_rows).toBe(0)
  })

  it('re-throws AbortError unchanged rather than wrapping it', async () => {
    const abortError = new DOMException('aborted', 'AbortError')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(abortError))
    await expect(postEventsQuery('http://localhost:8084', SAMPLE_REQUEST)).rejects.toBe(abortError)
  })
})

describe('EventsQueryError', () => {
  it('carries its kind alongside the message', () => {
    const error = new EventsQueryError('nope', 'validation')
    expect(error.message).toBe('nope')
    expect(error.kind).toBe('validation')
    expect(error.name).toBe('EventsQueryError')
  })
})
