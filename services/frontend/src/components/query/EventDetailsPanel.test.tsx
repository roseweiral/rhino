import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import EventDetailsPanel from './EventDetailsPanel'
import type { EventRow } from '../../lib/eventsQuery'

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
  full_sql: 'DELETE FROM customers WHERE id = 42 AND status = \'inactive\'',
  event_id: 'evt-1',
  source_archive: 'events_20260804.tgz',
  source_filename: 'events_20260804.csv',
  source_record_number: 7,
  batch_id: 'batch-1',
  sql_fingerprint: 'fp-1',
}

describe('EventDetailsPanel', () => {
  it('shows every original CSV field', () => {
    render(<EventDetailsPanel row={SAMPLE_ROW} onClose={vi.fn()} />)
    expect(screen.getByText('db-server-018')).toBeInTheDocument()
    expect(screen.getByText('engineer123')).toBeInTheDocument()
    expect(screen.getByText('orders.customers')).toBeInTheDocument()
    expect(screen.getByText('root->engineer123')).toBeInTheDocument()
  })

  it('shows the full, untruncated SQL in a monospace block', () => {
    render(<EventDetailsPanel row={SAMPLE_ROW} onClose={vi.fn()} />)
    const sqlBlock = screen.getByText(SAMPLE_ROW.full_sql)
    expect(sqlBlock.tagName).toBe('CODE')
    expect(sqlBlock.closest('pre')).toBeInTheDocument()
  })

  it('shows the event timestamp in London local time', () => {
    render(<EventDetailsPanel row={SAMPLE_ROW} onClose={vi.fn()} />)
    expect(screen.getByText('4 August 2026, 16:45')).toBeInTheDocument()
  })

  it('also shows the original UTC timestamp', () => {
    render(<EventDetailsPanel row={SAMPLE_ROW} onClose={vi.fn()} />)
    expect(screen.getByText('4 August 2026, 15:45:00 UTC')).toBeInTheDocument()
  })

  it('shows lineage fields returned by the API', () => {
    render(<EventDetailsPanel row={SAMPLE_ROW} onClose={vi.fn()} />)
    expect(screen.getByText('events_20260804.tgz')).toBeInTheDocument()
    expect(screen.getByText('batch-1')).toBeInTheDocument()
  })

  it('is a dismissible, accessible dialog', () => {
    const onClose = vi.fn()
    render(<EventDetailsPanel row={SAMPLE_ROW} onClose={onClose} />)
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveAttribute('aria-modal', 'true')

    fireEvent.click(screen.getByRole('button', { name: /close/i }))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('is dismissible via the Escape key', () => {
    const onClose = vi.fn()
    render(<EventDetailsPanel row={SAMPLE_ROW} onClose={onClose} />)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('clicking inside the panel does not close it', () => {
    const onClose = vi.fn()
    render(<EventDetailsPanel row={SAMPLE_ROW} onClose={onClose} />)
    fireEvent.click(screen.getByRole('dialog'))
    expect(onClose).not.toHaveBeenCalled()
  })
})
