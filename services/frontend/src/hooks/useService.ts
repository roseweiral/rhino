import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchHealth, postControl, type HealthResponse } from '../lib/api'

export type ServiceState =
  | { phase: 'loading' }
  | { phase: 'ok'; data: HealthResponse }
  | { phase: 'error' }

export interface UseServiceResult {
  state: ServiceState
  actionPending: boolean
  start: () => Promise<void>
  stop: () => Promise<void>
}

/** Polls {baseUrl}/health every intervalMs while mounted, and exposes
 * start()/stop() which POST to the same base URL's control endpoints and
 * immediately re-poll afterwards rather than waiting for the next tick. */
export function useService(baseUrl: string, intervalMs: number): UseServiceResult {
  const [state, setState] = useState<ServiceState>({ phase: 'loading' })
  const [actionPending, setActionPending] = useState(false)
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

  return {
    state,
    actionPending,
    start: () => runAction('start'),
    stop: () => runAction('stop'),
  }
}
