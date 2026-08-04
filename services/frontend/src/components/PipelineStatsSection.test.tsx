import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import PipelineStatsSection from './PipelineStatsSection'
import type { UsePipelineStatisticsResult } from '../hooks/usePipelineStatistics'
import type { PipelineStatistics } from '../lib/pipelineStats'

afterEach(cleanup)

const SAMPLE_DATA: PipelineStatistics = {
  generated_at: '2026-08-03T18:52:00Z',
  awaiting_ingestion: { file_count: 12, total_size_bytes: 193_252_557 },
  collected: { file_count: 28, total_size_bytes: 432_852_172 },
  processing: { file_count: 46, active_batch_count: 2, known_row_count: 683_241 },
  processed: { file_count: 73, total_size_bytes: 1_932_735_283, oldest_processed_at: '2026-08-03T16:38:00Z' },
  failed: { file_count: 1, batch_count: 0 },
  total_files_seen: 160,
  total_events_stored: 4_820_193,
}

function makeStats(overrides: Partial<UsePipelineStatisticsResult> = {}): UsePipelineStatisticsResult {
  return {
    data: null,
    phase: 'loading',
    lastSuccessAt: null,
    isRefreshing: false,
    refresh: vi.fn(),
    ...overrides,
  }
}

describe('PipelineStatsSection', () => {
  it('shows a loading message before the first successful response', () => {
    render(<PipelineStatsSection stats={makeStats({ phase: 'loading', data: null })} />)
    expect(screen.getByText('Loading pipeline statistics…')).toBeInTheDocument()
  })

  it('renders all five metric cards with correctly formatted values', () => {
    render(
      <PipelineStatsSection
        stats={makeStats({ phase: 'ok', data: SAMPLE_DATA, lastSuccessAt: new Date() })}
      />,
    )

    expect(screen.getByRole('heading', { level: 3, name: 'Awaiting ingestion' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'Collected' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'Processing' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'Processed' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'Failed' })).toBeInTheDocument()

    expect(screen.getByText('12 files')).toBeInTheDocument()
    expect(screen.getByText('193.3 MB')).toBeInTheDocument() // 193,252,557 bytes -> decimal MB

    expect(screen.getByText('683,241 rows')).toBeInTheDocument()
    expect(screen.getByText('2 active batches')).toBeInTheDocument()

    expect(screen.getByText('1.9 GB retained')).toBeInTheDocument() // 1,932,735,283 bytes -> decimal GB
    expect(screen.getByText(/^Oldest: /)).toBeInTheDocument()
  })

  it('shows the lifetime totals below the card grid', () => {
    render(<PipelineStatsSection stats={makeStats({ phase: 'ok', data: SAMPLE_DATA })} />)

    expect(screen.getByText('Total files processed')).toBeInTheDocument()
    expect(screen.getByText('160')).toBeInTheDocument()
    expect(screen.getByText('Total events stored')).toBeInTheDocument()
    expect(screen.getByText('4,820,193')).toBeInTheDocument()
  })

  it('shows zero counts distinctly for an empty (but healthy) pipeline', () => {
    const empty: PipelineStatistics = {
      generated_at: '2026-08-03T18:52:00Z',
      awaiting_ingestion: { file_count: 0, total_size_bytes: 0 },
      collected: { file_count: 0, total_size_bytes: 0 },
      processing: { file_count: 0, active_batch_count: 0, known_row_count: 0 },
      processed: { file_count: 0, total_size_bytes: 0, oldest_processed_at: null },
      failed: { file_count: 0, batch_count: 0 },
      total_files_seen: 0,
      total_events_stored: 0,
    }
    render(<PipelineStatsSection stats={makeStats({ phase: 'ok', data: empty })} />)

    expect(screen.getAllByText('0 files').length).toBeGreaterThan(0)
    expect(screen.getAllByText('0 B').length).toBeGreaterThan(0)
    expect(screen.queryByText('Not connected')).not.toBeInTheDocument()
    expect(screen.queryByText('Statistics unavailable')).not.toBeInTheDocument()
  })

  it('shows an error message and no card grid when the API has never succeeded', () => {
    render(<PipelineStatsSection stats={makeStats({ phase: 'error', data: null })} />)

    expect(screen.getByText('Statistics unavailable')).toBeInTheDocument()
    expect(screen.queryByText(/files$/)).not.toBeInTheDocument()
  })

  it('shows stale data with a distinct unavailable message when a refresh fails', () => {
    const lastSuccessAt = new Date('2026-08-03T19:48:00')
    render(
      <PipelineStatsSection stats={makeStats({ phase: 'error', data: SAMPLE_DATA, lastSuccessAt })} />,
    )

    expect(screen.getByText(/Statistics unavailable — showing data from/)).toBeInTheDocument()
    // The stale values are still shown, not replaced with zero.
    expect(screen.getByText('12 files')).toBeInTheDocument()
  })

  it('calls refresh() when the manual refresh button is clicked', () => {
    const refresh = vi.fn()
    render(<PipelineStatsSection stats={makeStats({ phase: 'ok', data: SAMPLE_DATA, refresh })} />)

    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it('shows the last successful refresh time', () => {
    const lastSuccessAt = new Date('2026-08-03T19:48:00')
    render(<PipelineStatsSection stats={makeStats({ phase: 'ok', data: SAMPLE_DATA, lastSuccessAt })} />)

    expect(screen.getByText(/Updated/)).toBeInTheDocument()
  })
})
