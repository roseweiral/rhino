import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import HomePage from './HomePage'

const SERVICE_NAMES = ['File Intake', 'Collector', 'Parquet Processor', 'Data Store', 'Database']
const CONTROLLABLE_SERVICE_NAMES = ['File Intake', 'Collector', 'Parquet Processor']

function healthResponse(
  service: string,
  {
    status = 'ok',
    running,
    checks = { process: true, database: true },
  }: { status?: string; running?: boolean; checks?: Record<string, boolean> } = {},
) {
  const body: Record<string, unknown> = { service, status, checks }
  if (running !== undefined) body.running = running
  return new Response(JSON.stringify(body), { status: status === 'ok' ? 200 : 503 })
}

function statsResponse(overrides: Partial<Record<string, unknown>> = {}) {
  const body = {
    generated_at: '2026-08-03T18:52:00Z',
    awaiting_ingestion: { file_count: 0, total_size_bytes: 0 },
    collected: { file_count: 0, total_size_bytes: 0 },
    processing: { file_count: 0, active_batch_count: 0, known_row_count: 0 },
    processed: { file_count: 0, total_size_bytes: 0, oldest_processed_at: null },
    failed: { file_count: 0, batch_count: 0 },
    total_files_seen: 0,
    total_events_stored: 0,
    ...overrides,
  }
  return new Response(JSON.stringify(body), { status: 200 })
}

function burstResponse(overrides: Partial<Record<string, unknown>> = {}) {
  const body = { requested: 100, succeeded: 100, failed: 0, duration_ms: 4200, ...overrides }
  return new Response(JSON.stringify(body), { status: 200 })
}

function installHealthyFetch() {
  const fetchMock = vi.fn((input: RequestInfo | URL, _init?: RequestInit) => {
    const url = String(input)
    if (url.includes(':8082/api/pipeline/statistics')) return Promise.resolve(statsResponse())
    if (url.includes(':8081/burst')) return Promise.resolve(burstResponse())
    if (url.includes(':8081')) return Promise.resolve(healthResponse('file-intake', { running: true }))
    if (url.includes(':8082')) return Promise.resolve(healthResponse('collector', { running: true }))
    if (url.includes(':8083')) return Promise.resolve(healthResponse('parquet-processor', { running: true }))
    if (url.includes(':8084'))
      return Promise.resolve(healthResponse('data-store', { checks: { process: true, working_writable: true } }))
    return Promise.reject(new Error(`unexpected fetch: ${url}`))
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** Renders HomePage (inside a router, since it links to /query) and lets
 * the initial round of health/statistics polls settle (each
 * useService/usePipelineStatistics issues one fetch on mount) before the
 * test proceeds, so state updates never land outside of React's act()
 * boundary. */
async function renderHomePage() {
  render(
    <MemoryRouter initialEntries={['/']}>
      <HomePage />
    </MemoryRouter>,
  )
  await act(async () => {
    await Promise.resolve()
    await Promise.resolve()
    await Promise.resolve()
  })
}

afterEach(() => {
  cleanup()
  vi.unstubAllEnvs()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('HomePage', () => {
  it('renders without crashing', async () => {
    installHealthyFetch()
    await renderHomePage()
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
  })

  it('shows "Rhino Logging" as the main h1 heading', async () => {
    installHealthyFetch()
    await renderHomePage()
    const headings = screen.getAllByRole('heading', { level: 1 })
    expect(headings).toHaveLength(1)
    expect(headings[0]).toHaveTextContent('Rhino Logging')
  })

  it('shows the supporting product description', async () => {
    installHealthyFetch()
    await renderHomePage()
    expect(
      screen.getByText(/collects, processes and stores system activity events/i),
    ).toBeInTheDocument()
  })

  it('shows an accessible rhino mascot graphic', async () => {
    installHealthyFetch()
    await renderHomePage()
    expect(screen.getByRole('img', { name: /rhino logging mascot/i })).toBeInTheDocument()
  })

  it('shows a "Query events" link to /query', async () => {
    installHealthyFetch()
    await renderHomePage()
    const link = screen.getByRole('link', { name: 'Query events' })
    expect(link).toHaveAttribute('href', '/query')
  })

  it('displays all five platform service cards', async () => {
    installHealthyFetch()
    await renderHomePage()
    for (const name of SERVICE_NAMES) {
      expect(screen.getByRole('heading', { level: 3, name })).toBeInTheDocument()
    }
  })

  it('shows live "Healthy" status for every card once polling resolves', async () => {
    installHealthyFetch()
    await renderHomePage()
    await waitFor(() => {
      expect(screen.getAllByText('Healthy')).toHaveLength(5)
    })
  })

  it('shows "Not connected" for every card when its service is unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('connection refused')))
    await renderHomePage()
    await waitFor(() => {
      expect(screen.getAllByText('Not connected')).toHaveLength(5)
    })
  })

  it('only shows start/stop buttons on the three controllable services', async () => {
    installHealthyFetch()
    await renderHomePage()
    expect(screen.getAllByRole('button', { name: 'Start' })).toHaveLength(CONTROLLABLE_SERVICE_NAMES.length)
    expect(screen.getAllByRole('button', { name: 'Stop' })).toHaveLength(CONTROLLABLE_SERVICE_NAMES.length)
  })

  it("derives the Database card from collector's own database check", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input)
      if (url.includes(':8082/api/pipeline/statistics')) return Promise.resolve(statsResponse())
      if (url.includes(':8082'))
        return Promise.resolve(
          healthResponse('collector', { running: true, checks: { process: true, database: false } }),
        )
      if (url.includes(':8081')) return Promise.resolve(healthResponse('file-intake', { running: true }))
      if (url.includes(':8083')) return Promise.resolve(healthResponse('parquet-processor', { running: true }))
      if (url.includes(':8084'))
        return Promise.resolve(healthResponse('data-store', { checks: { process: true, working_writable: true } }))
      return Promise.reject(new Error(`unexpected fetch: ${url}`))
    })
    vi.stubGlobal('fetch', fetchMock)

    await renderHomePage()

    const databaseCard = screen.getByRole('heading', { level: 3, name: 'Database' }).closest('article')
    await waitFor(() => {
      expect(within(databaseCard as HTMLElement).getByText('Unhealthy')).toBeInTheDocument()
    })
    // Only 4 real health polls happen -- Database has no /health call of its own.
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes(':8085'))).toBe(false)
  })

  it('falls back to the default app name when VITE_APP_NAME is unset', async () => {
    installHealthyFetch()
    vi.stubEnv('VITE_APP_NAME', '')
    await renderHomePage()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Rhino Logging')
  })

  it('uses VITE_APP_NAME when it is provided', async () => {
    installHealthyFetch()
    vi.stubEnv('VITE_APP_NAME', 'Custom Rhino Name')
    await renderHomePage()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Custom Rhino Name')
  })

  it('polls each controllable/health-only service, plus pipeline statistics, on mount', async () => {
    const fetchMock = installHealthyFetch()
    await renderHomePage()
    // file-intake, collector (health), parquet-processor, data-store, plus
    // collector's pipeline statistics endpoint -- Database is derived, not
    // polled itself.
    expect(fetchMock).toHaveBeenCalledTimes(5)
  })

  it('clicking Stop on File Intake posts to its /stop endpoint', async () => {
    const fetchMock = installHealthyFetch()
    await renderHomePage()
    await waitFor(() => expect(screen.getAllByText('Healthy')).toHaveLength(5))

    const fileIntakeCard = screen.getByRole('heading', { level: 3, name: 'File Intake' }).closest('article')
    fireEvent.click(within(fileIntakeCard as HTMLElement).getByRole('button', { name: 'Stop' }))

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([url, init]) => {
          const initRecord = init as RequestInit | undefined
          return String(url).includes(':8081/stop') && initRecord?.method === 'POST'
        }),
      ).toBe(true)
    })
  })

  it('loads pipeline statistics on render and shows the Pipeline activity section', async () => {
    installHealthyFetch()
    await renderHomePage()

    expect(screen.getByRole('heading', { level: 2, name: 'Pipeline activity' })).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 3, name: 'Awaiting ingestion' })).toBeInTheDocument()
    })
  })

  it('refreshes pipeline statistics after a worker-control action completes', async () => {
    const fetchMock = installHealthyFetch()
    await renderHomePage()
    await waitFor(() => expect(screen.getAllByText('Healthy')).toHaveLength(5))

    const statsCallsBefore = fetchMock.mock.calls.filter(([url]) =>
      String(url).includes('/api/pipeline/statistics'),
    ).length

    const fileIntakeCard = screen.getByRole('heading', { level: 3, name: 'File Intake' }).closest('article')
    fireEvent.click(within(fileIntakeCard as HTMLElement).getByRole('button', { name: 'Stop' }))

    await waitFor(() => {
      const statsCallsAfter = fetchMock.mock.calls.filter(([url]) =>
        String(url).includes('/api/pipeline/statistics'),
      ).length
      expect(statsCallsAfter).toBeGreaterThan(statsCallsBefore)
    })
  })

  it('shows a burst button only on the File Intake card', async () => {
    installHealthyFetch()
    await renderHomePage()

    const fileIntakeCard = screen.getByRole('heading', { level: 3, name: 'File Intake' }).closest('article')
    expect(within(fileIntakeCard as HTMLElement).getByRole('button', { name: /burst/i })).toBeInTheDocument()

    for (const name of ['Collector', 'Parquet Processor', 'Data Store', 'Database']) {
      const card = screen.getByRole('heading', { level: 3, name }).closest('article')
      expect(within(card as HTMLElement).queryByRole('button', { name: /burst/i })).not.toBeInTheDocument()
    }
  })

  it('the burst button label reflects the configured file count', async () => {
    installHealthyFetch()
    await renderHomePage()
    expect(screen.getByRole('button', { name: 'Burst 100 files' })).toBeInTheDocument()
  })

  it('clicking the burst button posts to /burst and refreshes pipeline statistics', async () => {
    const fetchMock = installHealthyFetch()
    await renderHomePage()
    await waitFor(() => expect(screen.getAllByText('Healthy')).toHaveLength(5))

    const statsCallsBefore = fetchMock.mock.calls.filter(([url]) =>
      String(url).includes('/api/pipeline/statistics'),
    ).length

    fireEvent.click(screen.getByRole('button', { name: 'Burst 100 files' }))

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([url, init]) => {
          const initRecord = init as RequestInit | undefined
          return String(url).includes(':8081/burst') && initRecord?.method === 'POST'
        }),
      ).toBe(true)
    })

    await waitFor(() => {
      const statsCallsAfter = fetchMock.mock.calls.filter(([url]) =>
        String(url).includes('/api/pipeline/statistics'),
      ).length
      expect(statsCallsAfter).toBeGreaterThan(statsCallsBefore)
    })
  })

  it('the burst button shows "Injecting…" and disables while the request is in flight', async () => {
    let resolveBurst: (value: Response) => void = () => {}
    const burstPromise = new Promise<Response>((resolve) => {
      resolveBurst = resolve
    })
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes(':8082/api/pipeline/statistics')) return Promise.resolve(statsResponse())
      if (url.includes(':8081/burst')) return burstPromise
      if (url.includes(':8081')) return Promise.resolve(healthResponse('file-intake', { running: true }))
      if (url.includes(':8082')) return Promise.resolve(healthResponse('collector', { running: true }))
      if (url.includes(':8083')) return Promise.resolve(healthResponse('parquet-processor', { running: true }))
      if (url.includes(':8084'))
        return Promise.resolve(healthResponse('data-store', { checks: { process: true, working_writable: true } }))
      return Promise.reject(new Error(`unexpected fetch: ${url}`))
    })
    vi.stubGlobal('fetch', fetchMock)
    await renderHomePage()

    fireEvent.click(screen.getByRole('button', { name: 'Burst 100 files' }))

    await waitFor(() => expect(screen.getByRole('button', { name: 'Injecting…' })).toBeDisabled())

    await act(async () => {
      resolveBurst(burstResponse())
      await Promise.resolve()
      await Promise.resolve()
      await Promise.resolve()
    })

    await waitFor(() => expect(screen.getByRole('button', { name: 'Burst 100 files' })).toBeEnabled())
  })
})
