import { COLUMN_LABELS, CSV_FIELD_ORDER } from '../../lib/eventsQuery'

interface ColumnsControlProps {
  visibleColumns: Set<string>
  onToggle: (column: string) => void
}

/**
 * Purely a display-layer filter: toggling a column here never re-fetches
 * or discards data -- every row the API returned always retains every
 * field, this just controls which ones are rendered as <td>s.
 */
export default function ColumnsControl({ visibleColumns, onToggle }: ColumnsControlProps) {
  return (
    <details className="query-columns-control">
      <summary>Columns</summary>
      <div className="query-columns-control__list">
        {CSV_FIELD_ORDER.map((field) => (
          <label key={field} className="query-columns-control__item">
            <input
              type="checkbox"
              checked={visibleColumns.has(field)}
              onChange={() => onToggle(field)}
            />
            {COLUMN_LABELS[field]}
          </label>
        ))}
      </div>
    </details>
  )
}
