import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from './App'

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

function installHealthyFetch() {
  const fetchMock = vi.fn((input: RequestInfo | URL, _init?: RequestInit) => {
    const url = String(input)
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

/** Renders App and lets the initial round of health polls settle (each
 * useService issues one fetch on mount) before the test proceeds, so state
 * updates never land outside of React's act() boundary. */
async function renderApp() {
  render(<App />)
  await act(async () => {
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

describe('App', () => {
  it('renders without crashing', async () => {
    installHealthyFetch()
    await renderApp()
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
  })

  it('shows "Rhino Logging" as the main h1 heading', async () => {
    installHealthyFetch()
    await renderApp()
    const headings = screen.getAllByRole('heading', { level: 1 })
    expect(headings).toHaveLength(1)
    expect(headings[0]).toHaveTextContent('Rhino Logging')
  })

  it('shows the supporting product description', async () => {
    installHealthyFetch()
    await renderApp()
    expect(
      screen.getByText(/collects, processes and stores system activity events/i),
    ).toBeInTheDocument()
  })

  it('shows an accessible rhino mascot graphic', async () => {
    installHealthyFetch()
    await renderApp()
    expect(screen.getByRole('img', { name: /rhino logging mascot/i })).toBeInTheDocument()
  })

  it('displays all five platform service cards', async () => {
    installHealthyFetch()
    await renderApp()
    for (const name of SERVICE_NAMES) {
      expect(screen.getByRole('heading', { level: 3, name })).toBeInTheDocument()
    }
  })

  it('shows live "Healthy" status for every card once polling resolves', async () => {
    installHealthyFetch()
    await renderApp()
    await waitFor(() => {
      expect(screen.getAllByText('Healthy')).toHaveLength(5)
    })
  })

  it('shows "Not connected" for every card when its service is unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('connection refused')))
    await renderApp()
    await waitFor(() => {
      expect(screen.getAllByText('Not connected')).toHaveLength(5)
    })
  })

  it('only shows start/stop buttons on the three controllable services', async () => {
    installHealthyFetch()
    await renderApp()
    expect(screen.getAllByRole('button', { name: 'Start' })).toHaveLength(CONTROLLABLE_SERVICE_NAMES.length)
    expect(screen.getAllByRole('button', { name: 'Stop' })).toHaveLength(CONTROLLABLE_SERVICE_NAMES.length)
  })

  it("derives the Database card from collector's own database check", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input)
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

    await renderApp()

    const databaseCard = screen.getByRole('heading', { level: 3, name: 'Database' }).closest('article')
    await waitFor(() => {
      expect(within(databaseCard as HTMLElement).getByText('Unhealthy')).toBeInTheDocument()
    })
    // Only 4 real polls happen -- Database has no /health call of its own.
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes(':8085'))).toBe(false)
  })

  it('falls back to the default app name when VITE_APP_NAME is unset', async () => {
    installHealthyFetch()
    vi.stubEnv('VITE_APP_NAME', '')
    await renderApp()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Rhino Logging')
  })

  it('uses VITE_APP_NAME when it is provided', async () => {
    installHealthyFetch()
    vi.stubEnv('VITE_APP_NAME', 'Custom Rhino Name')
    await renderApp()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Custom Rhino Name')
  })

  it('polls each controllable/health-only service on mount', async () => {
    const fetchMock = installHealthyFetch()
    await renderApp()
    // file-intake, collector, parquet-processor, data-store -- Database is derived, not polled itself.
    expect(fetchMock).toHaveBeenCalledTimes(4)
  })

  it('clicking Stop on File Intake posts to its /stop endpoint', async () => {
    const fetchMock = installHealthyFetch()
    await renderApp()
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
})
