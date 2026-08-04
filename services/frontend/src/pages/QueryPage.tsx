import { useState } from 'react'
import { Link } from 'react-router-dom'
import ColumnsControl from '../components/query/ColumnsControl'
import EventDetailsPanel from '../components/query/EventDetailsPanel'
import PaginationControls from '../components/query/PaginationControls'
import QueryForm from '../components/query/QueryForm'
import QuerySummary from '../components/query/QuerySummary'
import ResultsTable from '../components/query/ResultsTable'
import SuggestedSearches from '../components/query/SuggestedSearches'
import { SERVICE_PORTS } from '../config'
import { useEventQuery } from '../hooks/useEventQuery'
import { buildServiceBaseUrl } from '../lib/api'
import { CSV_FIELD_ORDER, DEFAULT_VISIBLE_COLUMNS, type EventRow } from '../lib/eventsQuery'

export default function QueryPage() {
  const query = useEventQuery(buildServiceBaseUrl(SERVICE_PORTS.dataStore))
  const [visibleColumns, setVisibleColumns] = useState<Set<string>>(new Set(DEFAULT_VISIBLE_COLUMNS))
  const [selectedRow, setSelectedRow] = useState<EventRow | null>(null)

  function toggleColumn(column: string) {
    setVisibleColumns((prev) => {
      const next = new Set(prev)
      if (next.has(column)) {
        next.delete(column)
      } else {
        next.add(column)
      }
      return next
    })
  }

  const orderedVisibleColumns = CSV_FIELD_ORDER.filter((field) => visibleColumns.has(field))
  const hasData = query.data !== null

  return (
    <div className="app">
      <header className="query-page__header">
        <h1>Query events</h1>
        <Link to="/" className="query-page__back-link">
          ← Back to home
        </Link>
      </header>
      <main className="app-main query-page__main">
        <QueryForm query={query} />

        <SuggestedSearches query={query} />

        <div className="query-page__results-toolbar">
          <QuerySummary
            data={query.data}
            committedRange={query.committedRange}
            isRefreshing={query.isRefreshing}
            onRefresh={query.refresh}
          />
          <ColumnsControl visibleColumns={visibleColumns} onToggle={toggleColumn} />
        </div>

        <ResultsTable
          columns={orderedVisibleColumns}
          rows={query.data?.rows ?? []}
          phase={query.phase}
          hasData={hasData}
          error={query.error}
          sortField={query.sortField}
          sortDirection={query.sortDirection}
          onSort={query.changeSort}
          onSelectRow={setSelectedRow}
        />

        {hasData && (
          <PaginationControls
            page={query.page}
            pageSize={query.pageSize}
            totalPages={query.data?.total_pages ?? 0}
            disabled={query.isRefreshing}
            onGoToPage={query.goToPage}
            onChangePageSize={query.changePageSize}
          />
        )}
      </main>

      {selectedRow && <EventDetailsPanel row={selectedRow} onClose={() => setSelectedRow(null)} />}
    </div>
  )
}
