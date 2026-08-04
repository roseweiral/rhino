import { useCallback, useEffect, useRef, useState } from 'react'
import {
  buildFilters,
  EventsQueryError,
  postEventsQuery,
  type EventFilters,
  type EventsQueryRequest,
  type EventsQueryResponse,
  type SortDirection,
  type SortField,
} from '../lib/eventsQuery'
import { getDefaultLondonRangeInputs, londonInputsToUtcIso } from '../lib/londonTime'

export const DEFAULT_PAGE_SIZE = 100
export const DEFAULT_SORT_FIELD: SortField = 'date_time'
export const DEFAULT_SORT_DIRECTION: SortDirection = 'desc'
export const MAX_RANGE_DAYS = 31

export type EventQueryPhase = 'loading' | 'ok' | 'error'

function buildDefaultRequest(): EventsQueryRequest {
  const range = getDefaultLondonRangeInputs()
  return {
    start_time: londonInputsToUtcIso(range.startDate, range.startTime),
    end_time: londonInputsToUtcIso(range.endDate, range.endTime),
    filters: {},
    page: 1,
    page_size: DEFAULT_PAGE_SIZE,
    sort: { field: DEFAULT_SORT_FIELD, direction: DEFAULT_SORT_DIRECTION },
  }
}

function validateRange(startIso: string, endIso: string): string | null {
  const start = new Date(startIso).getTime()
  const end = new Date(endIso).getTime()
  if (Number.isNaN(start) || Number.isNaN(end)) return 'Enter a valid start and end date/time'
  if (start >= end) return 'Start must be earlier than end'
  const rangeDays = (end - start) / (24 * 60 * 60 * 1000)
  if (rangeDays > MAX_RANGE_DAYS) return `Query range must not exceed ${MAX_RANGE_DAYS} days`
  return null
}

export interface UseEventQueryResult {
  // Form fields -- always reflect exactly what the user has typed/selected,
  // independent of what was last actually queried.
  startDate: string
  startTime: string
  endDate: string
  endTime: string
  setStartDate: (value: string) => void
  setStartTime: (value: string) => void
  setEndDate: (value: string) => void
  setEndTime: (value: string) => void
  filters: EventFilters
  setFilter: (field: keyof EventFilters, value: string) => void

  // Result state.
  phase: EventQueryPhase
  data: EventsQueryResponse | null
  error: EventsQueryError | null
  isRefreshing: boolean
  committedRange: { startTime: string; endTime: string } | null

  // The page/pageSize/sort currently applied (or being applied) to the
  // result set -- independent of the free-text form fields above.
  page: number
  pageSize: number
  sortField: SortField
  sortDirection: SortDirection

  // Actions.
  search: () => void
  reset: () => void
  goToPage: (page: number) => void
  changePageSize: (size: number) => void
  changeSort: (field: SortField) => void
  refresh: () => void
  applySuggestion: (field: keyof EventFilters, value: string) => void
  clearFilters: () => void
}

/**
 * Owns the Query screen's entire request/response lifecycle: the editable
 * form fields, the currently-applied page/size/sort, and the fetch itself.
 *
 * Deliberately does NOT auto-refresh on an interval (unlike
 * usePipelineStatistics) -- results only change when the user acts, per
 * the task spec. The one automatic fetch is the very first one, on mount,
 * for the default latest-ten-minutes range.
 *
 * Pagination/sort/page-size changes replay the *last successfully issued*
 * request (see lastRequestRef) with just that one field overridden --
 * never the live form fields, which may hold unsaved filter/date edits
 * the user hasn't pressed Search on yet. Only search() and reset() read
 * the live form fields, since applying those edits is the whole point of
 * pressing Search.
 */
export function useEventQuery(baseUrl: string): UseEventQueryResult {
  const initialRange = getDefaultLondonRangeInputs()
  const [startDate, setStartDate] = useState(initialRange.startDate)
  const [startTime, setStartTime] = useState(initialRange.startTime)
  const [endDate, setEndDate] = useState(initialRange.endDate)
  const [endTime, setEndTime] = useState(initialRange.endTime)
  const [filters, setFilters] = useState<EventFilters>({})

  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)
  const [sortField, setSortField] = useState<SortField>(DEFAULT_SORT_FIELD)
  const [sortDirection, setSortDirection] = useState<SortDirection>(DEFAULT_SORT_DIRECTION)

  const [phase, setPhase] = useState<EventQueryPhase>('loading')
  const [data, setData] = useState<EventsQueryResponse | null>(null)
  const [error, setError] = useState<EventsQueryError | null>(null)
  const [isRefreshing, setIsRefreshing] = useState(false)
  // The UTC range of the query that actually produced `data` -- the API
  // response itself doesn't echo start_time/end_time back, so this is the
  // only source for "what range is currently being shown" (used by the
  // query summary line). Only updated alongside `data`, on success.
  const [committedRange, setCommittedRange] = useState<{ startTime: string; endTime: string } | null>(null)

  const inFlightRef = useRef(false)
  const lastRequestRef = useRef<EventsQueryRequest | null>(null)
  const baseUrlRef = useRef(baseUrl)
  baseUrlRef.current = baseUrl
  const mountedRef = useRef(true)
  const activeControllerRef = useRef<AbortController | null>(null)

  const runQuery = useCallback((request: EventsQueryRequest) => {
    if (inFlightRef.current) return
    inFlightRef.current = true
    setIsRefreshing(true)

    const controller = new AbortController()
    activeControllerRef.current = controller

    postEventsQuery(baseUrlRef.current, request, controller.signal)
      .then((result) => {
        lastRequestRef.current = request
        if (!mountedRef.current) return
        setData(result)
        setPhase('ok')
        setError(null)
        setCommittedRange({ startTime: request.start_time, endTime: request.end_time })
        setPage(result.page)
        setPageSize(result.page_size)
        setSortField(result.sort.field)
        setSortDirection(result.sort.direction)
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return
        lastRequestRef.current = request
        if (!mountedRef.current) return
        const eventsError =
          err instanceof EventsQueryError ? err : new EventsQueryError('unexpected error', 'server')
        setError(eventsError)
        setPhase('error')
        // `data` is intentionally left untouched -- the previous results
        // stay visible, and the caller distinguishes "stale" from "fresh"
        // via `phase`/`error`, exactly like usePipelineStatistics.
      })
      .finally(() => {
        inFlightRef.current = false
        if (mountedRef.current) setIsRefreshing(false)
      })
  }, [])

  // Tracks whether the hook is still mounted, so a response that arrives
  // after unmount never calls setState -- and aborts whatever request is
  // still in flight at that point.
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      activeControllerRef.current?.abort()
    }
  }, [])

  // The one automatic query: latest ten minutes, on mount.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => {
    runQuery(buildDefaultRequest())
  }, [runQuery])

  // Shared by search(), applySuggestion(), and clearFilters(): builds a
  // request from the current date/time fields plus the given filters,
  // validates the range client-side (fast feedback only -- the API
  // independently re-validates), and runs it from page 1.
  const runFromForm = useCallback(
    (nextFilters: EventFilters) => {
      const request: EventsQueryRequest = {
        start_time: londonInputsToUtcIso(startDate, startTime),
        end_time: londonInputsToUtcIso(endDate, endTime),
        filters: buildFilters(nextFilters),
        page: 1,
        page_size: pageSize,
        sort: { field: sortField, direction: sortDirection },
      }
      const validationMessage = validateRange(request.start_time, request.end_time)
      if (validationMessage) {
        setPhase('error')
        setError(new EventsQueryError(validationMessage, 'validation'))
        return
      }
      setPage(1)
      runQuery(request)
    },
    [startDate, startTime, endDate, endTime, pageSize, sortField, sortDirection, runQuery],
  )

  const search = useCallback(() => {
    runFromForm(filters)
  }, [filters, runFromForm])

  // Sets exactly one filter field (replacing any previous value in that
  // same field), keeps every other populated filter and the current date
  // range untouched, and runs immediately from page 1 -- used by the
  // Suggested searches chips.
  const applySuggestion = useCallback(
    (field: keyof EventFilters, value: string) => {
      const nextFilters = { ...filters, [field]: value }
      setFilters(nextFilters)
      runFromForm(nextFilters)
    },
    [filters, runFromForm],
  )

  // Clears every optional filter but keeps the current date range, then
  // re-runs from page 1.
  const clearFilters = useCallback(() => {
    setFilters({})
    runFromForm({})
  }, [runFromForm])

  const reset = useCallback(() => {
    const range = getDefaultLondonRangeInputs()
    setStartDate(range.startDate)
    setStartTime(range.startTime)
    setEndDate(range.endDate)
    setEndTime(range.endTime)
    setFilters({})
    setPage(1)
    setPageSize(DEFAULT_PAGE_SIZE)
    setSortField(DEFAULT_SORT_FIELD)
    setSortDirection(DEFAULT_SORT_DIRECTION)
    runQuery(buildDefaultRequest())
  }, [runQuery])

  const replayLastRequest = useCallback(
    (overrides: Partial<EventsQueryRequest>) => {
      const base = lastRequestRef.current ?? buildDefaultRequest()
      const request: EventsQueryRequest = {
        ...base,
        ...overrides,
        sort: overrides.sort ?? base.sort,
        filters: overrides.filters ?? base.filters,
      }
      runQuery(request)
    },
    [runQuery],
  )

  const goToPage = useCallback(
    (newPage: number) => {
      setPage(newPage)
      replayLastRequest({ page: newPage })
    },
    [replayLastRequest],
  )

  const changePageSize = useCallback(
    (size: number) => {
      setPageSize(size)
      setPage(1)
      replayLastRequest({ page_size: size, page: 1 })
    },
    [replayLastRequest],
  )

  const changeSort = useCallback(
    (field: SortField) => {
      const direction: SortDirection = field === sortField && sortDirection === 'asc' ? 'desc' : 'asc'
      setSortField(field)
      setSortDirection(direction)
      setPage(1)
      replayLastRequest({ sort: { field, direction }, page: 1 })
    },
    [sortField, sortDirection, replayLastRequest],
  )

  const refresh = useCallback(() => {
    replayLastRequest({})
  }, [replayLastRequest])

  const setFilter = useCallback((field: keyof EventFilters, value: string) => {
    setFilters((prev) => ({ ...prev, [field]: value }))
  }, [])

  return {
    startDate,
    startTime,
    endDate,
    endTime,
    setStartDate,
    setStartTime,
    setEndDate,
    setEndTime,
    filters,
    setFilter,
    phase,
    data,
    error,
    isRefreshing,
    committedRange,
    page,
    pageSize,
    sortField,
    sortDirection,
    search,
    reset,
    goToPage,
    changePageSize,
    changeSort,
    refresh,
    applySuggestion,
    clearFilters,
  }
}
