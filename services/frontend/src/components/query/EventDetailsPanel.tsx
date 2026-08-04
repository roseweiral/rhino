import { Fragment, useEffect, useRef } from 'react'
import { CSV_FIELD_ORDER, COLUMN_LABELS, type EventRow } from '../../lib/eventsQuery'
import { formatLondonDateTime, formatUtcDateTime } from '../../lib/londonTime'

const LINEAGE_FIELDS: { key: keyof EventRow; label: string }[] = [
  { key: 'event_id', label: 'Event ID' },
  { key: 'source_archive', label: 'Source archive' },
  { key: 'source_filename', label: 'Source filename' },
  { key: 'source_record_number', label: 'Source record number' },
  { key: 'batch_id', label: 'Batch ID' },
  { key: 'sql_fingerprint', label: 'SQL fingerprint' },
]

interface EventDetailsPanelProps {
  row: EventRow
  onClose: () => void
}

/**
 * Renders fields already present in `row` -- opening this panel never
 * issues another backend request, since the query response already
 * carries every field a selected row could need.
 */
export default function EventDetailsPanel({ row, onClose }: EventDetailsPanelProps) {
  const dialogRef = useRef<HTMLDivElement>(null)
  const previouslyFocused = useRef<HTMLElement | null>(null)

  useEffect(() => {
    previouslyFocused.current = document.activeElement as HTMLElement | null
    dialogRef.current?.focus()

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        onClose()
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('keydown', handleKeyDown)
      previouslyFocused.current?.focus()
    }
  }, [onClose])

  const lineageEntries = LINEAGE_FIELDS.filter(({ key }) => row[key] !== undefined && row[key] !== null)

  return (
    <div className="event-details-backdrop" onClick={onClose}>
      <div
        className="event-details-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="event-details-heading"
        tabIndex={-1}
        ref={dialogRef}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="event-details-panel__header">
          <h2 id="event-details-heading">Event details</h2>
          <button type="button" onClick={onClose} aria-label="Close event details">
            ×
          </button>
        </div>

        <dl className="event-details-panel__fields">
          <dt>Date/time (London)</dt>
          <dd>{formatLondonDateTime(row.date_time)}</dd>
          <dt>Date/time (UTC)</dt>
          <dd>{formatUtcDateTime(row.date_time)}</dd>

          {CSV_FIELD_ORDER.filter((field) => field !== 'date_time' && field !== 'full_sql').map((field) => (
            <Fragment key={field}>
              <dt>{COLUMN_LABELS[field]}</dt>
              <dd>{String(row[field] ?? '')}</dd>
            </Fragment>
          ))}
        </dl>

        <h3>Full SQL</h3>
        <pre className="event-details-panel__sql">
          <code>{row.full_sql}</code>
        </pre>

        {lineageEntries.length > 0 && (
          <>
            <h3>Lineage</h3>
            <dl className="event-details-panel__fields">
              {lineageEntries.map(({ key, label }) => (
                <Fragment key={key}>
                  <dt>{label}</dt>
                  <dd>{String(row[key])}</dd>
                </Fragment>
              ))}
            </dl>
          </>
        )}
      </div>
    </div>
  )
}
