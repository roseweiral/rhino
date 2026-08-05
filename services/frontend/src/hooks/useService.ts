import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchHealth, postBurst, postControl, type BurstResponse, type HealthResponse } from '../lib/api'

export type ServiceState =
  | { phase: 'loading' }
  | { phase: 'ok'; data: HealthResponse }
  | { phase: 'error' }

export interface UseServiceResult {
  state: ServiceState
  actionPending: boolean
  burstPending: boolean
  start: () => Promise<void>
  stop: () => Promise<void>
  burst: () => Promise<BurstResponse | void>
}

/** Polls {baseUrl}/health every intervalMs while mounted, and exposes
 * start()/stop() which POST to the same base URL's control endpoints and
 * immediately re-poll afterwards rather than waiting for the next tick.
 *
 * burst() is deliberately tracked by its own `burstPending` flag, separate
 * from start/stop's `actionPending` -- a burst can take several seconds
 * (generating up to BURST_FILE_COUNT files), and there's no reason
 * starting/stopping the worker loop should be blocked while one is still
 * running; only a second overlapping burst should be prevented (which the
 * backend itself also enforces, returning 409). */
export function useService(baseUrl: string, intervalMs: number): UseServiceResult {
  const [state, setState] = useState<ServiceState>({ phase: 'loading' })
  const [actionPending, setActionPending] = useState(false)
  const [burstPending, setBurstPending] = useState(false)
  const pollRef = useRef<() => Promise<void>>(async () => {})

  useEffect(() => {
    let cancelled = false
    const controller = new AbortController()

    async function poll() {
      try {
        const data = await fetchHealth(baseUrl, controller.signal)
        if (!cancelled) setState({ phase: 'ok', data })
      } catch {
        if (!cancelled) setState({ phase: 'error' })
      }
    }

    pollRef.current = poll
    void poll()
    const id = window.setInterval(poll, intervalMs)

    return () => {
      cancelled = true
      controller.abort()
      window.clearInterval(id)
    }
  }, [baseUrl, intervalMs])

  const runAction = useCallback(
    async (action: 'start' | 'stop') => {
      setActionPending(true)
      try {
        await postControl(baseUrl, action)
        await pollRef.current()
      } catch {
        // Surfaced to the user via the card staying on its last known
        // state; the next scheduled poll will reconcile either way.
      } finally {
        setActionPending(false)
      }
    },
    [baseUrl],
  )

  const burst = useCallback(async () => {
    if (burstPending) return // extra client-side guard; the backend also rejects overlapping bursts
    setBurstPending(true)
    try {
      const result = await postBurst(baseUrl)
      await pollRef.current()
      return result
    } catch {
      // Same reconciliation story as start/stop -- the next poll picks
      // up whatever actually happened.
    } finally {
      setBurstPending(false)
    }
  }, [baseUrl, burstPending])

  return {
    state,
    actionPending,
    burstPending,
    start: () => runAction('start'),
    stop: () => runAction('stop'),
    burst,
  }
}
