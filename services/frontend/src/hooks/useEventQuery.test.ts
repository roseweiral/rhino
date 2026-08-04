import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useEventQuery } from './useEventQuery'

function queryResponse(overrides: Partial<Record<string, unknown>> = {}) {
  const body = {
    generated_at: '2026-08-04T15:50:00Z',
    query_duration_ms: 12,
    page: 1,
    page_size: 100,
    total_matching_rows: 0,
    total_pages: 0,
    sort: { field: 'date_time', direction: 'desc' },
    rows: [],
    ...overrides,
  }
  return new Response(JSON.stringify(body), { status: 200 })
}

function errorResponse(status: number, message: string) {
  return new Response(JSON.stringify({ error: message }), { status })
}

function lastRequestBody(fetchMock: ReturnType<typeof vi.fn>) {
  const call = fetchMock.mock.calls[fetchMock.mock.calls.length - 1]
  return JSON.parse((call[1] as RequestInit).body as string)
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('useEventQuery', () => {
  it('runs the initial query automatically covering the latest ten minutes', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-08-04T15:50:00Z'))
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    renderHook(() => useEventQuery('http://localhost:8084'))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const body = lastRequestBody(fetchMock)
    expect(body.start_time).toBe('2026-08-04T15:40:00Z')
    expect(body.end_time).toBe('2026-08-04T15:50:00Z')
  })

  it('uses a default page size of 100', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('ok'))

    expect(result.current.pageSize).toBe(100)
    expect(lastRequestBody(fetchMock).page_size).toBe(100)
  })

  it('sends all populated filters together, combined for the backend to AND', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('ok'))

    act(() => {
      result.current.setFilter('db_user_name', 'engineer123')
      result.current.setFilter('server_host_name', 'db-server-018')
      result.current.setFilter('sql_verb', 'DELETE')
    })
    act(() => {
      result.current.search()
    })
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))

    const body = lastRequestBody(fetchMock)
    expect(body.filters).toEqual({
      db_user_name: 'engineer123',
      server_host_name: 'db-server-018',
      sql_verb: 'DELETE',
    })
  })

  it('does not send blank filters', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('ok'))

    act(() => {
      result.current.setFilter('db_user_name', '   ')
      result.current.setFilter('object_name', 'orders.customers')
    })
    act(() => {
      result.current.search()
    })
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))

    expect(lastRequestBody(fetchMock).filters).toEqual({ object_name: 'orders.customers' })
  })

  it('search() resets to page 1', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse({ page: 1, total_pages: 3, total_matching_rows: 12 }))
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('ok'))

    act(() => {
      result.current.goToPage(3)
    })
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect(result.current.page).toBe(3)

    act(() => {
      result.current.search()
    })
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3))
    expect(lastRequestBody(fetchMock).page).toBe(1)
  })

  it('reset() restores the latest ten-minute range and default page size, and clears filters', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-08-04T15:50:00Z'))
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })

    act(() => {
      result.current.setFilter('db_user_name', 'engineer123')
      result.current.setStartDate('2020-01-01')
    })
    act(() => {
      result.current.changePageSize(250)
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })

    act(() => {
      result.current.reset()
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })

    expect(result.current.filters).toEqual({})
    expect(result.current.startDate).toBe('2026-08-04')
    expect(result.current.pageSize).toBe(100)
    expect(result.current.page).toBe(1)

    const body = lastRequestBody(fetchMock)
    expect(body.start_time).toBe('2026-08-04T15:40:00Z')
    expect(body.end_time).toBe('2026-08-04T15:50:00Z')
    expect(body.filters).toEqual({})
    expect(body.page_size).toBe(100)
  })

  it('changeSort() sends the selected field and direction, and resets to page 1', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('ok'))

    act(() => {
      result.current.changeSort('object_name')
    })
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))

    const body = lastRequestBody(fetchMock)
    expect(body.sort).toEqual({ field: 'object_name', direction: 'asc' })
    expect(body.page).toBe(1)
  })

  it('clicking the same sort column again toggles direction', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('ok'))

    act(() => result.current.changeSort('object_name'))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    act(() => result.current.changeSort('object_name'))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3))

    expect(lastRequestBody(fetchMock).sort).toEqual({ field: 'object_name', direction: 'desc' })
  })

  it('shows a validation error and does not call the API for an invalid range', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('ok'))

    act(() => {
      result.current.setStartDate('2026-08-04')
      result.current.setStartTime('16:00')
      result.current.setEndDate('2026-08-04')
      result.current.setEndTime('15:00') // before start
    })
    act(() => {
      result.current.search()
    })

    expect(result.current.phase).toBe('error')
    expect(result.current.error?.kind).toBe('validation')
    expect(fetchMock).toHaveBeenCalledTimes(1) // only the initial mount query
  })

  it('shows a backend-unavailable error on network failure', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'))
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('error'))
    expect(result.current.error?.kind).toBe('network')
  })

  it('shows a timeout error distinctly from other errors', async () => {
    const fetchMock = vi.fn().mockResolvedValue(errorResponse(504, 'query timed out'))
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('error'))
    expect(result.current.error?.kind).toBe('timeout')
  })

  it('retains previous results when a later request fails', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(queryResponse({ total_matching_rows: 5 }))
      .mockResolvedValueOnce(errorResponse(500, 'unexpected server error'))
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('ok'))
    const firstData = result.current.data

    act(() => {
      result.current.refresh()
    })
    await waitFor(() => expect(result.current.phase).toBe('error'))

    expect(result.current.data).toEqual(firstData)
    expect(result.current.data?.total_matching_rows).toBe(5)
  })

  it('does not automatically refresh on an interval', async () => {
    vi.useFakeTimers()
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    renderHook(() => useEventQuery('http://localhost:8084'))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5 * 60 * 1000)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('refresh() reruns the current query', async () => {
    const fetchMock = vi.fn().mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    await waitFor(() => expect(result.current.phase).toBe('ok'))

    act(() => {
      result.current.refresh()
    })
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
  })

  it('does not issue overlapping requests', async () => {
    let resolveFirst: (value: Response) => void = () => {}
    const firstRequest = new Promise<Response>((resolve) => {
      resolveFirst = resolve
    })
    const fetchMock = vi.fn().mockReturnValueOnce(firstRequest).mockResolvedValue(queryResponse())
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
    expect(fetchMock).toHaveBeenCalledTimes(1)

    act(() => {
      result.current.refresh()
    })
    expect(fetchMock).toHaveBeenCalledTimes(1) // second call skipped -- one already in flight

    await act(async () => {
      resolveFirst(queryResponse())
      await Promise.resolve()
      await Promise.resolve()
    })
    await waitFor(() => expect(result.current.phase).toBe('ok'))
  })

  describe('applySuggestion (Suggested searches)', () => {
    it('sets exactly the given field, retains other populated filters, and runs', async () => {
      const fetchMock = vi.fn().mockResolvedValue(queryResponse())
      vi.stubGlobal('fetch', fetchMock)

      const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
      await waitFor(() => expect(result.current.phase).toBe('ok'))

      act(() => {
        result.current.setFilter('server_host_name', 'db-server-018')
      })
      act(() => {
        result.current.applySuggestion('db_user_name', 'salmon')
      })
      await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))

      const body = lastRequestBody(fetchMock)
      expect(body.filters).toEqual({ server_host_name: 'db-server-018', db_user_name: 'salmon' })
      expect(result.current.filters).toEqual({ server_host_name: 'db-server-018', db_user_name: 'salmon' })
    })

    it('replaces any previous value already in that same field', async () => {
      const fetchMock = vi.fn().mockResolvedValue(queryResponse())
      vi.stubGlobal('fetch', fetchMock)

      const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
      await waitFor(() => expect(result.current.phase).toBe('ok'))

      act(() => {
        result.current.setFilter('db_user_name', 'app_sales')
      })
      act(() => {
        result.current.applySuggestion('db_user_name', 'salmon')
      })
      await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))

      expect(lastRequestBody(fetchMock).filters).toEqual({ db_user_name: 'salmon' })
    })

    it('retains the current date range unchanged', async () => {
      const fetchMock = vi.fn().mockResolvedValue(queryResponse())
      vi.stubGlobal('fetch', fetchMock)

      const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
      await waitFor(() => expect(result.current.phase).toBe('ok'))

      act(() => {
        result.current.setStartDate('2026-08-04')
        result.current.setStartTime('10:00')
        result.current.setEndDate('2026-08-04')
        result.current.setEndTime('10:30')
      })
      act(() => {
        result.current.applySuggestion('sql_verb', 'BIG BAD ACTION')
      })
      await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))

      const body = lastRequestBody(fetchMock)
      expect(body.start_time).toBe('2026-08-04T09:00:00Z')
      expect(body.end_time).toBe('2026-08-04T09:30:00Z')
    })

    it('resets pagination to page 1', async () => {
      const fetchMock = vi.fn().mockResolvedValue(queryResponse({ total_pages: 5, total_matching_rows: 500 }))
      vi.stubGlobal('fetch', fetchMock)

      const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
      await waitFor(() => expect(result.current.phase).toBe('ok'))

      act(() => result.current.goToPage(4))
      await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
      expect(result.current.page).toBe(4)

      act(() => result.current.applySuggestion('db_user_name', 'salmon'))
      await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3))

      expect(lastRequestBody(fetchMock).page).toBe(1)
    })
  })

  describe('clearFilters', () => {
    it('removes every optional filter but keeps the current date range', async () => {
      const fetchMock = vi.fn().mockResolvedValue(queryResponse())
      vi.stubGlobal('fetch', fetchMock)

      const { result } = renderHook(() => useEventQuery('http://localhost:8084'))
      await waitFor(() => expect(result.current.phase).toBe('ok'))

      act(() => {
        result.current.setFilter('db_user_name', 'salmon')
        result.current.setFilter('server_host_name', 'server-beagle')
        result.current.setStartDate('2026-08-04')
        result.current.setStartTime('10:00')
        result.current.setEndDate('2026-08-04')
        result.current.setEndTime('10:30')
      })
      act(() => {
        result.current.clearFilters()
      })
      await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))

      expect(result.current.filters).toEqual({})
      const body = lastRequestBody(fetchMock)
      expect(body.filters).toEqual({})
      expect(body.start_time).toBe('2026-08-04T09:00:00Z')
      expect(body.end_time).toBe('2026-08-04T09:30:00Z')
    })
  })
})
