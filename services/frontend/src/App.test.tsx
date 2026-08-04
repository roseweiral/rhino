import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from './App'

function healthResponse(service: string) {
  return new Response(
    JSON.stringify({ service, status: 'ok', running: true, checks: { process: true, database: true } }),
    { status: 200 },
  )
}

function eventsQueryResponse() {
  return new Response(
    JSON.stringify({
      generated_at: '2026-08-04T15:50:00Z',
      query_duration_ms: 5,
      page: 1,
      page_size: 100,
      total_matching_rows: 0,
      total_pages: 0,
      sort: { field: 'date_time', direction: 'desc' },
      rows: [],
    }),
    { status: 200 },
  )
}

function statsResponse() {
  return new Response(
    JSON.stringify({
      generated_at: '2026-08-03T18:52:00Z',
      awaiting_ingestion: { file_count: 0, total_size_bytes: 0 },
      collected: { file_count: 0, total_size_bytes: 0 },
      processing: { file_count: 0, active_batch_count: 0, known_row_count: 0 },
      processed: { file_count: 0, total_size_bytes: 0, oldest_processed_at: null },
      failed: { file_count: 0, batch_count: 0 },
      total_files_seen: 0,
      total_events_stored: 0,
    }),
    { status: 200 },
  )
}

function installFetchForAllRoutes() {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/api/pipeline/statistics')) return Promise.resolve(statsResponse())
      if (url.includes('/api/events/query')) return Promise.resolve(eventsQueryResponse())
      if (url.includes(':8081')) return Promise.resolve(healthResponse('file-intake'))
      if (url.includes(':8082')) return Promise.resolve(healthResponse('collector'))
      if (url.includes(':8083')) return Promise.resolve(healthResponse('parquet-processor'))
      if (url.includes(':8084')) return Promise.resolve(healthResponse('data-store'))
      return Promise.reject(new Error(`unexpected fetch: ${url}`))
    }),
  )
}

async function flush() {
  await act(async () => {
    await Promise.resolve()
    await Promise.resolve()
    await Promise.resolve()
  })
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('App routing', () => {
  it('renders HomePage at "/"', async () => {
    installFetchForAllRoutes()
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    )
    await flush()
    expect(screen.getByRole('heading', { level: 1, name: 'Rhino Logging' })).toBeInTheDocument()
  })

  it('renders the Query screen at "/query"', async () => {
    installFetchForAllRoutes()
    render(
      <MemoryRouter initialEntries={['/query']}>
        <App />
      </MemoryRouter>,
    )
    await flush()
    expect(screen.getByRole('heading', { level: 1, name: 'Query events' })).toBeInTheDocument()
  })

  it('clicking "Query events" on the home page navigates to the Query screen', async () => {
    installFetchForAllRoutes()
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    )
    await flush()

    fireEvent.click(screen.getByRole('link', { name: 'Query events' }))
    await flush()

    expect(screen.getByRole('heading', { level: 1, name: 'Query events' })).toBeInTheDocument()
  })

  it('the Query screen has a way back to the home dashboard', async () => {
    installFetchForAllRoutes()
    render(
      <MemoryRouter initialEntries={['/query']}>
        <App />
      </MemoryRouter>,
    )
    await flush()

    fireEvent.click(screen.getByRole('link', { name: /back to home/i }))
    await flush()

    expect(screen.getByRole('heading', { level: 1, name: 'Rhino Logging' })).toBeInTheDocument()
  })
})
