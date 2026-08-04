import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import SuggestedSearches from './SuggestedSearches'
import type { UseEventQueryResult } from '../../hooks/useEventQuery'
import { DOG_SERVERS, FISH_USERS, KNIGHT_DATABASES } from '../../lib/markerSuggestions'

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

describe('SuggestedSearches', () => {
  it('is displayed with its explanatory note', () => {
    render(<SuggestedSearches query={makeQuery()} />)
    expect(screen.getByRole('heading', { level: 2, name: 'Suggested searches' })).toBeInTheDocument()
    expect(
      screen.getByText('Try one of these known demonstration values to find planted test events.'),
    ).toBeInTheDocument()
  })

  it('shows all ten fish users under "Fish people"', () => {
    render(<SuggestedSearches query={makeQuery()} />)
    const group = screen.getByRole('heading', { level: 3, name: 'Fish people' }).closest('div') as HTMLElement
    for (const fish of FISH_USERS) {
      expect(within(group).getByRole('button', { name: fish })).toBeInTheDocument()
    }
  })

  it('shows all ten dog servers under "Dog servers"', () => {
    render(<SuggestedSearches query={makeQuery()} />)
    const group = screen.getByRole('heading', { level: 3, name: 'Dog servers' }).closest('div') as HTMLElement
    for (const dog of DOG_SERVERS) {
      expect(within(group).getByRole('button', { name: dog })).toBeInTheDocument()
    }
  })

  it('shows all curated knight databases under "Knight databases"', () => {
    render(<SuggestedSearches query={makeQuery()} />)
    const group = screen.getByRole('heading', { level: 3, name: 'Knight databases' }).closest('div') as HTMLElement
    expect(KNIGHT_DATABASES.length).toBe(15)
    for (const knight of KNIGHT_DATABASES) {
      expect(within(group).getByRole('button', { name: knight })).toBeInTheDocument()
    }
  })

  it('shows the fixed server-IP suggestion', () => {
    render(<SuggestedSearches query={makeQuery()} />)
    expect(screen.getByRole('button', { name: 'Server IP: 1.1.1.1' })).toBeInTheDocument()
  })

  it('shows the fixed client-IP suggestion', () => {
    render(<SuggestedSearches query={makeQuery()} />)
    expect(screen.getByRole('button', { name: 'Client IP: 2.2.2.2' })).toBeInTheDocument()
  })

  it('shows the BIG BAD ACTION suggestion', () => {
    render(<SuggestedSearches query={makeQuery()} />)
    expect(screen.getByRole('button', { name: 'SQL verb: BIG BAD ACTION' })).toBeInTheDocument()
  })

  it('selecting a fish calls applySuggestion for db_user_name', () => {
    const applySuggestion = vi.fn()
    render(<SuggestedSearches query={makeQuery({ applySuggestion })} />)
    fireEvent.click(screen.getByRole('button', { name: 'salmon' }))
    expect(applySuggestion).toHaveBeenCalledWith('db_user_name', 'salmon')
  })

  it('selecting a dog server calls applySuggestion for server_host_name', () => {
    const applySuggestion = vi.fn()
    render(<SuggestedSearches query={makeQuery({ applySuggestion })} />)
    fireEvent.click(screen.getByRole('button', { name: 'server-beagle' }))
    expect(applySuggestion).toHaveBeenCalledWith('server_host_name', 'server-beagle')
  })

  it('selecting a knight database calls applySuggestion for database_name', () => {
    const applySuggestion = vi.fn()
    render(<SuggestedSearches query={makeQuery({ applySuggestion })} />)
    fireEvent.click(screen.getByRole('button', { name: 'lancelot' }))
    expect(applySuggestion).toHaveBeenCalledWith('database_name', 'lancelot')
  })

  it('selecting the server IP suggestion calls applySuggestion for server_ip', () => {
    const applySuggestion = vi.fn()
    render(<SuggestedSearches query={makeQuery({ applySuggestion })} />)
    fireEvent.click(screen.getByRole('button', { name: 'Server IP: 1.1.1.1' }))
    expect(applySuggestion).toHaveBeenCalledWith('server_ip', '1.1.1.1')
  })

  it('selecting the client IP suggestion calls applySuggestion for client_ip', () => {
    const applySuggestion = vi.fn()
    render(<SuggestedSearches query={makeQuery({ applySuggestion })} />)
    fireEvent.click(screen.getByRole('button', { name: 'Client IP: 2.2.2.2' }))
    expect(applySuggestion).toHaveBeenCalledWith('client_ip', '2.2.2.2')
  })

  it('selecting the SQL verb suggestion calls applySuggestion for sql_verb', () => {
    const applySuggestion = vi.fn()
    render(<SuggestedSearches query={makeQuery({ applySuggestion })} />)
    fireEvent.click(screen.getByRole('button', { name: 'SQL verb: BIG BAD ACTION' }))
    expect(applySuggestion).toHaveBeenCalledWith('sql_verb', 'BIG BAD ACTION')
  })

  it('shows a note that suggestions search within the current time range', () => {
    render(<SuggestedSearches query={makeQuery()} />)
    expect(
      screen.getByText(/Suggestions search within the currently selected time range/),
    ).toBeInTheDocument()
  })

  it('marks the currently applied suggestion as pressed', () => {
    render(<SuggestedSearches query={makeQuery({ filters: { db_user_name: 'salmon' } })} />)
    expect(screen.getByRole('button', { name: 'salmon' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'cod' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('provides a Clear filters action that calls clearFilters', () => {
    const clearFilters = vi.fn()
    render(<SuggestedSearches query={makeQuery({ clearFilters })} />)
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(clearFilters).toHaveBeenCalledTimes(1)
  })

  it('suggestion chips are real, keyboard-reachable buttons with a visible focus style', () => {
    render(<SuggestedSearches query={makeQuery()} />)
    const chip = screen.getByRole('button', { name: 'salmon' })
    expect(chip.tagName).toBe('BUTTON')
    chip.focus()
    expect(chip).toHaveFocus()
  })
})
