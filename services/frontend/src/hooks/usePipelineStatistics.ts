import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchPipelineStatistics, type PipelineStatistics } from '../lib/pipelineStats'

export type PipelineStatsPhase = 'loading' | 'ok' | 'error'

export interface UsePipelineStatisticsResult {
  data: PipelineStatistics | null
  phase: PipelineStatsPhase
  lastSuccessAt: Date | null
  isRefreshing: boolean
  refresh: () => void
}

/**
 * Polls {baseUrl}/api/pipeline/statistics every intervalMs while mounted.
 *
 * On failure, `data` from the last successful response is deliberately
 * left in place (phase flips to 'error', data does not get cleared or
 * zeroed) -- callers can tell "stale" apart from "empty pipeline" by
 * checking phase, not by checking whether counts happen to be zero.
 *
 * Overlap prevention: both the interval tick and refresh() call the same
 * poll() function, which no-ops if a request is already in flight.
 */
export function usePipelineStatistics(baseUrl: string, intervalMs: number): UsePipelineStatisticsResult {
  const [data, setData] = useState<PipelineStatistics | null>(null)
  const [phase, setPhase] = useState<PipelineStatsPhase>('loading')
  const [lastSuccessAt, setLastSuccessAt] = useState<Date | null>(null)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const inFlightRef = useRef(false)
  const pollRef = useRef<() => Promise<void>>(async () => {})

  useEffect(() => {
    let cancelled = false
    const controller = new AbortController()

    async function poll() {
      if (inFlightRef.current) return
      inFlightRef.current = true
      setIsRefreshing(true)
      try {
        const result = await fetchPipelineStatistics(baseUrl, controller.signal)
        if (!cancelled) {
          setData(result)
          setPhase('ok')
          setLastSuccessAt(new Date())
        }
      } catch {
        if (!cancelled) {
          setPhase('error')
        }
      } finally {
        inFlightRef.current = false
        if (!cancelled) setIsRefreshing(false)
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

  const refresh = useCallback(() => {
    void pollRef.current()
  }, [])

  return { data, phase, lastSuccessAt, isRefreshing, refresh }
}
