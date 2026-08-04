import { PAGE_SIZE_OPTIONS } from '../../lib/eventsQuery'

interface PaginationControlsProps {
  page: number
  pageSize: number
  totalPages: number
  disabled: boolean
  onGoToPage: (page: number) => void
  onChangePageSize: (size: number) => void
}

export default function PaginationControls({
  page,
  pageSize,
  totalPages,
  disabled,
  onGoToPage,
  onChangePageSize,
}: PaginationControlsProps) {
  const canGoBack = page > 1 && !disabled
  const canGoForward = page < totalPages && !disabled

  return (
    <nav className="query-pagination" aria-label="Results pagination">
      <button type="button" onClick={() => onGoToPage(1)} disabled={!canGoBack}>
        First
      </button>
      <button type="button" onClick={() => onGoToPage(page - 1)} disabled={!canGoBack}>
        Previous
      </button>
      <span className="query-pagination__status">
        Page {page} of {Math.max(totalPages, 1)}
      </span>
      <button type="button" onClick={() => onGoToPage(page + 1)} disabled={!canGoForward}>
        Next
      </button>
      <button type="button" onClick={() => onGoToPage(totalPages)} disabled={!canGoForward}>
        Last
      </button>
      <label className="query-pagination__page-size">
        Page size
        <select
          value={pageSize}
          disabled={disabled}
          onChange={(event) => onChangePageSize(Number(event.target.value))}
        >
          {PAGE_SIZE_OPTIONS.map((size) => (
            <option key={size} value={size}>
              {size}
            </option>
          ))}
        </select>
      </label>
    </nav>
  )
}
