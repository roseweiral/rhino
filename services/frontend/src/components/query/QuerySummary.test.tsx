import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import QuerySummary from './QuerySummary'
import type { EventsQueryResponse } from '../../lib/eventsQuery'

afterEach(cleanup)

const SAMPLE_DATA: EventsQueryResponse = {
  generated_at: '2026-08-04T15:50:02Z',
  query_duration_ms: 184,
  page: 1,
  page_size: 100,
  total_matching_rows: 2847,
  total_pages: 29,
  sort: { field: 'date_time', direction: 'desc' },
  rows: [],
}

describe('QuerySummary', () => {
  it('shows the matching event count, London range, page and duration', () => {
    render(
      <QuerySummary
        data={SAMPLE_DATA}
        committedRange={{ startTime: '2026-08-04T15:40:00Z', endTime: '2026-08-04T15:50:00Z' }}
        isRefreshing={false}
        onRefresh={vi.fn()}
      />,
    )
    expect(screen.getByText('2,847 matching events')).toBeInTheDocument()
    expect(screen.getByText('4 August 2026, 16:40 to 16:50')).toBeInTheDocument()
    expect(screen.getByText('Page 1 of 29')).toBeInTheDocument()
    expect(screen.getByText('Query completed in 184 ms')).toBeInTheDocument()
  })

  it('calls onRefresh when the Refresh button is clicked', () => {
    const onRefresh = vi.fn()
    render(
      <QuerySummary
        data={SAMPLE_DATA}
        committedRange={{ startTime: '2026-08-04T15:40:00Z', endTime: '2026-08-04T15:50:00Z' }}
        isRefreshing={false}
        onRefresh={onRefresh}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(onRefresh).toHaveBeenCalledTimes(1)
  })

  it('disables Refresh while a request is in flight', () => {
    render(
      <QuerySummary data={SAMPLE_DATA} committedRange={null} isRefreshing={true} onRefresh={vi.fn()} />,
    )
    expect(screen.getByRole('button', { name: 'Refresh' })).toBeDisabled()
  })
})
