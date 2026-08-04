import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import ResultsTable from './ResultsTable'
import type { EventRow } from '../../lib/eventsQuery'
import { DEFAULT_VISIBLE_COLUMNS } from '../../lib/eventsQuery'
import { EventsQueryError } from '../../lib/eventsQuery'

afterEach(cleanup)

const SAMPLE_ROW: EventRow = {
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
  full_sql: 'DELETE FROM customers WHERE '.padEnd(120, 'x'),
  event_id: 'evt-1',
}

function baseProps() {
  return {
    columns: DEFAULT_VISIBLE_COLUMNS,
    rows: [SAMPLE_ROW],
    phase: 'ok' as const,
    hasData: true,
    error: null,
    sortField: 'date_time' as const,
    sortDirection: 'desc' as const,
    onSort: vi.fn(),
    onSelectRow: vi.fn(),
  }
}

describe('ResultsTable', () => {
  it('displays all default columns', () => {
    render(<ResultsTable {...baseProps()} />)
    expect(screen.getByRole('columnheader', { name: /Date\/time/ })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /Database user/ })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /Full SQL/ })).toBeInTheDocument()
  })

  it('shows the London local time for the row', () => {
    render(<ResultsTable {...baseProps()} />)
    expect(screen.getByText('4 August 2026, 16:45')).toBeInTheDocument()
  })

  it('truncates long SQL in the table', () => {
    render(<ResultsTable {...baseProps()} />)
    const cell = screen.getByText(/^DELETE FROM customers/)
    expect(cell.textContent!.length).toBeLessThan(SAMPLE_ROW.full_sql.length)
    expect(cell.textContent).toMatch(/…$/)
  })

  it('selecting a row calls onSelectRow with the full row data', () => {
    const onSelectRow = vi.fn()
    render(<ResultsTable {...baseProps()} onSelectRow={onSelectRow} />)
    fireEvent.click(screen.getByRole('button', { name: /View details/ }))
    expect(onSelectRow).toHaveBeenCalledWith(SAMPLE_ROW)
  })

  it('rows are keyboard accessible (Enter activates selection)', () => {
    const onSelectRow = vi.fn()
    render(<ResultsTable {...baseProps()} onSelectRow={onSelectRow} />)
    fireEvent.keyDown(screen.getByRole('button', { name: /View details/ }), { key: 'Enter' })
    expect(onSelectRow).toHaveBeenCalledWith(SAMPLE_ROW)
  })

  it('clicking a sortable header calls onSort with that field', () => {
    const onSort = vi.fn()
    render(<ResultsTable {...baseProps()} onSort={onSort} />)
    fireEvent.click(screen.getByRole('button', { name: /Database user/ }))
    expect(onSort).toHaveBeenCalledWith('db_user_name')
  })

  it('non-sortable columns render as plain headers without a sort button', () => {
    render(<ResultsTable {...baseProps()} />)
    const header = screen.getByRole('columnheader', { name: 'Server IP' })
    expect(header.querySelector('button')).toBeNull()
  })

  it('shows a loading state before any data has ever loaded', () => {
    render(<ResultsTable {...baseProps()} phase="loading" hasData={false} rows={[]} />)
    expect(screen.getByRole('status')).toHaveTextContent(/loading/i)
  })

  it('shows a clear empty state when a query returns zero rows', () => {
    render(<ResultsTable {...baseProps()} rows={[]} />)
    expect(screen.getByText(/no events match/i)).toBeInTheDocument()
  })

  it('shows an error state when there is no data to fall back to', () => {
    const error = new EventsQueryError('backend unavailable', 'network')
    render(<ResultsTable {...baseProps()} phase="error" hasData={false} rows={[]} error={error} />)
    expect(screen.getByRole('alert')).toHaveTextContent('backend unavailable')
  })

  it('marks stale results distinctly when a later query fails but data remains', () => {
    const error = new EventsQueryError('query timed out', 'timeout')
    render(<ResultsTable {...baseProps()} phase="error" hasData={true} error={error} />)
    expect(screen.getByRole('alert')).toHaveTextContent(/query timed out/i)
    expect(screen.getByRole('alert')).toHaveTextContent(/previous query/i)
    // The stale data is still visible underneath the warning.
    expect(screen.getByText('4 August 2026, 16:45')).toBeInTheDocument()
  })

  it('uses accessible table semantics', () => {
    render(<ResultsTable {...baseProps()} />)
    expect(screen.getByRole('table')).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader').length).toBeGreaterThan(0)
  })
})
