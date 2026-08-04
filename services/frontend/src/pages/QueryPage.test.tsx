import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import QueryPage from './QueryPage'

function makeRow(overrides: Partial<Record<string, unknown>> = {}) {
  return {
    date_time: '2026-08-04T15:45:00Z',
    server_ip: '10.0.0.1',
    server_host_name: 'db-server-018',
    ip_address: '10.0.0.2',
    client_ip: '10.0.0.3',
    client_host_name: 'app-01',
    server_type: 'postgres',
    source_program: 'psql',
    database_name: 'orders',
    service_name: 'orders-svc',
    db_user_name: 'engineer123',
    os_user: 'root',
    uid_chain: 'root->engineer123',
    sql_verb: 'DELETE',
    object_name: 'orders.customers',
    full_sql: "DELETE FROM customers WHERE id = 42",
    event_id: 'evt-1',
    ...overrides,
  }
}

function queryResponse(overrides: Partial<Record<string, unknown>> = {}) {
  const body = {
    generated_at: '2026-08-04T15:50:00Z',
    query_duration_ms: 12,
    page: 1,
    page_size: 100,
    total_matching_rows: 1,
    total_pages: 1,
    sort: { field: 'date_time', direction: 'desc' },
    rows: [makeRow()],
    ...overrides,
  }
  return new Response(JSON.stringify(body), { status: 200 })
}

async function renderQueryPage() {
  render(
    <MemoryRouter initialEntries={['/query']}>
      <QueryPage />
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
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('QueryPage', () => {
  it('runs the initial query automatically and renders results without a manual submit', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    await renderQueryPage()

    expect(fetchMock).toHaveBeenCalledTimes(1)
    await waitFor(() => {
      expect(screen.getByText('db-server-018')).toBeInTheDocument()
    })
  })

  it('has a back-to-home link', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(queryResponse()))
    await renderQueryPage()
    expect(screen.getByRole('link', { name: /back to home/i })).toHaveAttribute('href', '/')
  })

  it('selecting a row opens the details panel without another fetch', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)
    await renderQueryPage()
    await waitFor(() => expect(screen.getByText('db-server-018')).toBeInTheDocument())

    const callsBeforeClick = fetchMock.mock.calls.length
    fireEvent.click(screen.getByRole('button', { name: /View details/ }))

    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(within(screen.getByRole('dialog')).getByText('DELETE FROM customers WHERE id = 42')).toBeInTheDocument()
    expect(fetchMock.mock.calls.length).toBe(callsBeforeClick)
  })

  it('the Columns control can hide a default-visible column from the table', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(queryResponse()))
    await renderQueryPage()
    await waitFor(() => expect(screen.getByText('db-server-018')).toBeInTheDocument())

    const columnsControl = within(screen.getByText('Columns').closest('details') as HTMLElement)
    expect(screen.getByRole('columnheader', { name: /Server host name/ })).toBeInTheDocument()
    fireEvent.click(columnsControl.getByLabelText('Server host name'))
    expect(screen.queryByRole('columnheader', { name: /Server host name/ })).not.toBeInTheDocument()
  })

  it('the Columns control can reveal a hidden column', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(queryResponse()))
    await renderQueryPage()
    await waitFor(() => expect(screen.getByText('db-server-018')).toBeInTheDocument())

    const columnsControl = within(screen.getByText('Columns').closest('details') as HTMLElement)
    expect(screen.queryByRole('columnheader', { name: /Server type/ })).not.toBeInTheDocument()
    fireEvent.click(columnsControl.getByLabelText('Server type'))
    expect(screen.getByRole('columnheader', { name: /Server type/ })).toBeInTheDocument()
  })

  it('shows a validation error message when Search is submitted with an invalid range', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(queryResponse()))
    await renderQueryPage()
    await waitFor(() => expect(screen.getByText('db-server-018')).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText('Start date'), { target: { value: '2026-08-04' } })
    fireEvent.change(screen.getByLabelText('Start time'), { target: { value: '17:00' } })
    fireEvent.change(screen.getByLabelText('End date'), { target: { value: '2026-08-04' } })
    fireEvent.change(screen.getByLabelText('End time'), { target: { value: '16:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))

    expect(screen.getByRole('alert')).toHaveTextContent(/earlier than/i)
  })

  it('shows a backend error message distinct from a validation error', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: 'boom' }), { status: 500 }))
    vi.stubGlobal('fetch', fetchMock)
    await renderQueryPage()
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument())
    expect(screen.getByRole('alert')).toHaveTextContent(/unexpected server error|boom/i)
  })

  it('shows the Suggested searches section', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(queryResponse()))
    await renderQueryPage()
    expect(screen.getByRole('heading', { level: 2, name: 'Suggested searches' })).toBeInTheDocument()
  })

  it('clicking a suggested-search chip populates the filter and re-runs the query from page 1', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse({ rows: [makeRow({ db_user_name: 'salmon' })] }))
    vi.stubGlobal('fetch', fetchMock)
    await renderQueryPage()
    await waitFor(() => expect(screen.getByText('db-server-018')).toBeInTheDocument())

    const callsBefore = fetchMock.mock.calls.length
    fireEvent.click(screen.getByRole('button', { name: 'salmon' }))

    await waitFor(() => expect(fetchMock.mock.calls.length).toBe(callsBefore + 1))
    const body = JSON.parse((fetchMock.mock.calls[fetchMock.mock.calls.length - 1][1] as RequestInit).body as string)
    expect(body.filters).toEqual({ db_user_name: 'salmon' })
    expect(body.page).toBe(1)
    const form = within(screen.getByRole('form', { name: 'Event query filters' }))
    expect((form.getByLabelText('Database user') as HTMLInputElement).value).toBe('salmon')
  })

  it('a suggested search combines with an existing populated filter using AND', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)
    await renderQueryPage()
    await waitFor(() => expect(screen.getByText('db-server-018')).toBeInTheDocument())

    const form = within(screen.getByRole('form', { name: 'Event query filters' }))
    fireEvent.change(form.getByLabelText('Server host name'), { target: { value: 'server-beagle' } })
    fireEvent.click(screen.getByRole('button', { name: 'salmon' }))

    await waitFor(() => {
      const body = JSON.parse(
        (fetchMock.mock.calls[fetchMock.mock.calls.length - 1][1] as RequestInit).body as string,
      )
      expect(body.filters).toEqual({ server_host_name: 'server-beagle', db_user_name: 'salmon' })
    })
  })

  it('Clear filters removes optional filters while keeping the date range, and re-runs', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)
    await renderQueryPage()
    await waitFor(() => expect(screen.getByText('db-server-018')).toBeInTheDocument())

    const form = within(screen.getByRole('form', { name: 'Event query filters' }))
    fireEvent.click(screen.getByRole('button', { name: 'salmon' }))
    await waitFor(() => expect((form.getByLabelText('Database user') as HTMLInputElement).value).toBe('salmon'))

    const startDateValue = (form.getByLabelText('Start date') as HTMLInputElement).value
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))

    await waitFor(() => expect((form.getByLabelText('Database user') as HTMLInputElement).value).toBe(''))
    expect((form.getByLabelText('Start date') as HTMLInputElement).value).toBe(startDateValue)

    const body = JSON.parse((fetchMock.mock.calls[fetchMock.mock.calls.length - 1][1] as RequestInit).body as string)
    expect(body.filters).toEqual({})
  })

  it('suggested-search chips are keyboard accessible', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(queryResponse()))
    await renderQueryPage()
    await waitFor(() => expect(screen.getByText('db-server-018')).toBeInTheDocument())

    const chip = screen.getByRole('button', { name: 'cod' })
    chip.focus()
    expect(chip).toHaveFocus()
  })
})
