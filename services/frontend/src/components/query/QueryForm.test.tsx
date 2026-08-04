import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import QueryForm from './QueryForm'
import type { UseEventQueryResult } from '../../hooks/useEventQuery'

afterEach(cleanup)

function makeQuery(overrides: Partial<UseEventQueryResult> = {}): UseEventQueryResult {
  return {
    startDate: '2026-08-04',
    startTime: '16:40',
    endDate: '2026-08-04',
    endTime: '16:50',
    setStartDate: vi.fn(),
    setStartTime: vi.fn(),
    setEndDate: vi.fn(),
    setEndTime: vi.fn(),
    filters: {},
    setFilter: vi.fn(),
    phase: 'ok',
    data: null,
    error: null,
    isRefreshing: false,
    committedRange: null,
    page: 1,
    pageSize: 100,
    sortField: 'date_time',
    sortDirection: 'desc',
    search: vi.fn(),
    reset: vi.fn(),
    goToPage: vi.fn(),
    changePageSize: vi.fn(),
    changeSort: vi.fn(),
    refresh: vi.fn(),
    applySuggestion: vi.fn(),
    clearFilters: vi.fn(),
    ...overrides,
  }
}

describe('QueryForm', () => {
  it('renders all common filters prominently', () => {
    render(<QueryForm query={makeQuery()} />)
    const commonFilters = screen.getByRole('group', { name: 'Common filters' })
    expect(commonFilters).toBeInTheDocument()
    for (const label of ['Database user', 'Server host name', 'Server IP', 'Database name', 'SQL verb', 'Object name']) {
      expect(screen.getByLabelText(label)).toBeInTheDocument()
    }
  })

  it('shows the remaining filters under a collapsed "More filters" section', () => {
    render(<QueryForm query={makeQuery()} />)
    const details = screen.getByText('More filters').closest('details') as HTMLDetailsElement
    expect(details).toBeInTheDocument()
    expect(details.open).toBe(false)
    for (const label of ['IP address', 'Client host name', 'Client IP', 'Server type', 'Source program', 'Service name', 'OS user', 'UID chain', 'Full SQL']) {
      expect(screen.getByLabelText(label)).toBeInTheDocument()
    }
  })

  it('SQL verb is a select control with the suggested verbs', () => {
    render(<QueryForm query={makeQuery()} />)
    const select = screen.getByLabelText('SQL verb') as HTMLSelectElement
    expect(select.tagName).toBe('SELECT')
    expect(screen.getByRole('option', { name: 'DELETE' })).toBeInTheDocument()
  })

  it('calls setFilter with the exact typed value, unmodified', () => {
    const setFilter = vi.fn()
    render(<QueryForm query={makeQuery({ setFilter })} />)
    fireEvent.change(screen.getByLabelText('Database user'), { target: { value: '  engineer123  ' } })
    expect(setFilter).toHaveBeenCalledWith('db_user_name', '  engineer123  ')
  })

  it('submitting the form calls search()', () => {
    const search = vi.fn()
    render(<QueryForm query={makeQuery({ search })} />)
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    expect(search).toHaveBeenCalledTimes(1)
  })

  it('clicking Reset calls reset()', () => {
    const reset = vi.fn()
    render(<QueryForm query={makeQuery({ reset })} />)
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    expect(reset).toHaveBeenCalledTimes(1)
  })

  it('disables Search and Reset while a request is in flight', () => {
    render(<QueryForm query={makeQuery({ isRefreshing: true })} />)
    expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Reset' })).toBeDisabled()
  })

  it('date and time inputs reflect the current London-local form values', () => {
    render(<QueryForm query={makeQuery()} />)
    expect(screen.getByLabelText('Start date')).toHaveValue('2026-08-04')
    expect(screen.getByLabelText('Start time')).toHaveValue('16:40')
    expect(screen.getByLabelText('End date')).toHaveValue('2026-08-04')
    expect(screen.getByLabelText('End time')).toHaveValue('16:50')
  })
})
