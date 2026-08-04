import {
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
} from 'react'
import type { EventQueryPhase } from '../../hooks/useEventQuery'
import type { EventsQueryError } from '../../lib/eventsQuery'
import { COLUMN_LABELS, SORTABLE_FIELDS, type EventRow, type SortDirection, type SortField } from '../../lib/eventsQuery'
import { formatLondonDateTime } from '../../lib/londonTime'
import { truncateText } from '../../lib/format'

const MIN_COLUMN_WIDTH = 90
const DEFAULT_COLUMN_WIDTH = 160
const DEFAULT_FULL_SQL_WIDTH = 320

const SORTABLE_FIELD_SET = new Set<string>(SORTABLE_FIELDS)

function cellText(column: string, row: EventRow): string {
  if (column === 'date_time') return formatLondonDateTime(row.date_time)
  const value = (row as unknown as Record<string, unknown>)[column]
  return value === null || value === undefined ? '' : String(value)
}

interface ResultsTableProps {
  columns: string[]
  rows: EventRow[]
  phase: EventQueryPhase
  hasData: boolean
  error: EventsQueryError | null
  sortField: SortField
  sortDirection: SortDirection
  onSort: (field: SortField) => void
  onSelectRow: (row: EventRow) => void
}

export default function ResultsTable({
  columns,
  rows,
  phase,
  hasData,
  error,
  sortField,
  sortDirection,
  onSort,
  onSelectRow,
}: ResultsTableProps) {
  const [columnWidths, setColumnWidths] = useState<Record<string, number>>({})
  const dragState = useRef<{ column: string; startX: number; startWidth: number } | null>(null)

  function widthFor(column: string): number {
    return columnWidths[column] ?? (column === 'full_sql' ? DEFAULT_FULL_SQL_WIDTH : DEFAULT_COLUMN_WIDTH)
  }

  function handleResizeStart(column: string, event: ReactMouseEvent) {
    event.preventDefault()
    dragState.current = { column, startX: event.clientX, startWidth: widthFor(column) }

    function handleMouseMove(moveEvent: MouseEvent) {
      const drag = dragState.current
      if (!drag) return
      const delta = moveEvent.clientX - drag.startX
      const nextWidth = Math.max(MIN_COLUMN_WIDTH, drag.startWidth + delta)
      setColumnWidths((prev) => ({ ...prev, [drag.column]: nextWidth }))
    }

    function handleMouseUp() {
      dragState.current = null
      window.removeEventListener('mousemove', handleMouseMove)
      window.removeEventListener('mouseup', handleMouseUp)
    }

    window.addEventListener('mousemove', handleMouseMove)
    window.addEventListener('mouseup', handleMouseUp)
  }

  function handleRowActivate(row: EventRow) {
    onSelectRow(row)
  }

  function handleRowKeyDown(row: EventRow, event: ReactKeyboardEvent) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onSelectRow(row)
    }
  }

  const isStale = phase === 'error' && hasData
  const showLoadingOnly = phase === 'loading' && !hasData
  const showErrorOnly = phase === 'error' && !hasData

  if (showLoadingOnly) {
    return (
      <div className="query-table__message" role="status">
        Loading events…
      </div>
    )
  }

  if (showErrorOnly) {
    return (
      <div className="query-table__message query-table__message--error" role="alert">
        {error?.message ?? 'Unable to load events'}
      </div>
    )
  }

  return (
    <div className="query-table__wrapper">
      {isStale && (
        <p className="query-table__message query-table__message--stale" role="alert">
          {error?.message ?? 'Unable to refresh'} — showing results from the previous query.
        </p>
      )}

      {hasData && rows.length === 0 ? (
        <div className="query-table__message query-table__empty">No events match this query.</div>
      ) : (
        <div className="query-table__scroll">
          <table className="query-table" data-stale={isStale || undefined}>
            <colgroup>
              {columns.map((column) => (
                <col key={column} style={{ width: widthFor(column) }} />
              ))}
            </colgroup>
            <thead>
              <tr>
                {columns.map((column) => {
                  const sortable = SORTABLE_FIELD_SET.has(column)
                  const isSorted = sortField === column
                  return (
                    <th key={column} scope="col" aria-sort={isSorted ? (sortDirection === 'asc' ? 'ascending' : 'descending') : 'none'}>
                      <div className="query-table__header-cell">
                        {sortable ? (
                          <button
                            type="button"
                            className="query-table__sort-button"
                            onClick={() => onSort(column as SortField)}
                          >
                            {COLUMN_LABELS[column]}
                            {isSorted ? (sortDirection === 'asc' ? ' ▲' : ' ▼') : ''}
                          </button>
                        ) : (
                          <span>{COLUMN_LABELS[column]}</span>
                        )}
                        <span
                          className="query-table__resize-handle"
                          onMouseDown={(event) => handleResizeStart(column, event)}
                          aria-hidden="true"
                        />
                      </div>
                    </th>
                  )
                })}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr
                  key={`${row.event_id ?? ''}-${row.source_record_number ?? index}`}
                  tabIndex={0}
                  role="button"
                  aria-label={`View details for event at ${formatLondonDateTime(row.date_time)}`}
                  onClick={() => handleRowActivate(row)}
                  onKeyDown={(event) => handleRowKeyDown(row, event)}
                >
                  {columns.map((column) => (
                    <td key={column} className={column === 'full_sql' ? 'query-table__sql-cell' : undefined}>
                      {column === 'full_sql' ? truncateText(cellText(column, row)) : cellText(column, row)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
