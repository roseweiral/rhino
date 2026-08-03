import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useService } from './useService'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status })
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('useService', () => {
  it('polls /health immediately on mount', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse({ service: 'collector', status: 'ok', checks: {}, running: true }))
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useService('http://localhost:8082', 15000))

    await waitFor(() => expect(result.current.state.phase).toBe('ok'))
    expect(fetchMock).toHaveBeenCalledWith('http://localhost:8082/health', expect.anything())
  })

  it('reports phase "error" when the request fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('network down')))

    const { result } = renderHook(() => useService('http://localhost:8082', 15000))

    await waitFor(() => expect(result.current.state.phase).toBe('error'))
  })

  it('polls again after the configured interval elapses', async () => {
    vi.useFakeTimers()
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse({ service: 'collector', status: 'ok', checks: {}, running: true }))
    vi.stubGlobal('fetch', fetchMock)

    renderHook(() => useService('http://localhost:8082', 15000))

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(15000)
    })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('start() posts to /start and immediately re-polls rather than waiting for the next tick', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ service: 'file-intake', status: 'ok', checks: {}, running: false }))
      .mockResolvedValueOnce(jsonResponse({ service: 'file-intake', running: true }))
      .mockResolvedValueOnce(jsonResponse({ service: 'file-intake', status: 'ok', checks: {}, running: true }))
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useService('http://localhost:8081', 15000))
    await waitFor(() => expect(result.current.state.phase).toBe('ok'))

    await act(async () => {
      result.current.start()
      await Promise.resolve()
    })

    expect(fetchMock).toHaveBeenCalledWith('http://localhost:8081/start', { method: 'POST' })
    await waitFor(() => {
      const state = result.current.state
      if (state.phase !== 'ok') throw new Error('not ok yet')
      expect(state.data.running).toBe(true)
    })
  })

  it('disables actionPending once the start action settles', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ service: 'file-intake', status: 'ok', checks: {}, running: false }))
      .mockResolvedValueOnce(jsonResponse({ service: 'file-intake', running: true }))
      .mockResolvedValueOnce(jsonResponse({ service: 'file-intake', status: 'ok', checks: {}, running: true }))
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useService('http://localhost:8081', 15000))
    await waitFor(() => expect(result.current.state.phase).toBe('ok'))

    await act(async () => {
      result.current.start()
      await Promise.resolve()
      await Promise.resolve()
      await Promise.resolve()
    })

    await waitFor(() => expect(result.current.actionPending).toBe(false))
  })
})
