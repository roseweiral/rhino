import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { usePipelineStatistics } from './usePipelineStatistics'

function statsResponse(overrides: Partial<Record<string, unknown>> = {}) {
  const body = {
    generated_at: '2026-08-03T18:52:00Z',
    awaiting_ingestion: { file_count: 1, total_size_bytes: 100 },
    collected: { file_count: 2, total_size_bytes: 200 },
    processing: { file_count: 3, active_batch_count: 1, known_row_count: 300 },
    processed: { file_count: 4, total_size_bytes: 400, oldest_processed_at: null },
    failed: { file_count: 0, batch_count: 0 },
    total_files_seen: 10,
    total_events_stored: 1000,
    ...overrides,
  }
  return new Response(JSON.stringify(body), { status: 200 })
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('usePipelineStatistics', () => {
  it('loads statistics on mount', async () => {
    const fetchMock = vi.fn().mockResolvedValue(statsResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => usePipelineStatistics('http://localhost:8082', 10000))

    await waitFor(() => expect(result.current.phase).toBe('ok'))
    expect(result.current.data?.awaiting_ingestion.file_count).toBe(1)
    expect(fetchMock).toHaveBeenCalledWith(
      'http://localhost:8082/api/pipeline/statistics',
      expect.anything(),
    )
  })

  it('refreshes again after the configured interval elapses', async () => {
    vi.useFakeTimers()
    const fetchMock = vi.fn().mockResolvedValue(statsResponse())
    vi.stubGlobal('fetch', fetchMock)

    renderHook(() => usePipelineStatistics('http://localhost:8082', 10000))

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000)
    })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('does not issue overlapping requests when refresh() is called while a request is in flight', async () => {
    let resolveFirst: (value: Response) => void = () => {}
    const firstRequest = new Promise<Response>((resolve) => {
      resolveFirst = resolve
    })
    const fetchMock = vi.fn().mockReturnValueOnce(firstRequest).mockResolvedValue(statsResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => usePipelineStatistics('http://localhost:8082', 10000))

    // The initial mount poll is still in flight (its promise hasn't resolved yet).
    expect(fetchMock).toHaveBeenCalledTimes(1)

    act(() => {
      result.current.refresh()
    })
    // A second, overlapping call must be skipped entirely.
    expect(fetchMock).toHaveBeenCalledTimes(1)

    await act(async () => {
      resolveFirst(statsResponse())
      await Promise.resolve()
      await Promise.resolve()
    })

    await waitFor(() => expect(result.current.phase).toBe('ok'))
  })

  it('retains the last successful data and flips to "error" on a failed refresh', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(statsResponse()).mockRejectedValueOnce(new Error('down'))
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => usePipelineStatistics('http://localhost:8082', 10000))
    await waitFor(() => expect(result.current.phase).toBe('ok'))
    const firstData = result.current.data

    act(() => {
      result.current.refresh()
    })

    await waitFor(() => expect(result.current.phase).toBe('error'))
    expect(result.current.data).toEqual(firstData) // not cleared, not zeroed
  })

  it('cleans up the interval timer on unmount', async () => {
    vi.useFakeTimers()
    const fetchMock = vi.fn().mockResolvedValue(statsResponse())
    vi.stubGlobal('fetch', fetchMock)
    const clearIntervalSpy = vi.spyOn(window, 'clearInterval')

    const { unmount } = renderHook(() => usePipelineStatistics('http://localhost:8082', 10000))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })

    unmount()

    expect(clearIntervalSpy).toHaveBeenCalled()

    // No further polling after unmount, even once the interval would have fired.
    const callsBeforeAdvance = fetchMock.mock.calls.length
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30000)
    })
    expect(fetchMock.mock.calls.length).toBe(callsBeforeAdvance)
  })
})
