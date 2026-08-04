import type { EventsQueryResponse } from '../../lib/eventsQuery'
import { formatCount } from '../../lib/format'
import { formatLondonRange } from '../../lib/londonTime'

interface QuerySummaryProps {
  data: EventsQueryResponse | null
  committedRange: { startTime: string; endTime: string } | null
  isRefreshing: boolean
  onRefresh: () => void
}

export default function QuerySummary({ data, committedRange, isRefreshing, onRefresh }: QuerySummaryProps) {
  return (
    <div className="query-summary">
      <div className="query-summary__text">
        {data && (
          <>
            <p className="query-summary__count">{formatCount(data.total_matching_rows)} matching events</p>
            {committedRange && (
              <p>{formatLondonRange(committedRange.startTime, committedRange.endTime)}</p>
            )}
            <p>
              Page {data.page} of {Math.max(data.total_pages, 1)}
            </p>
            <p>Query completed in {data.query_duration_ms} ms</p>
          </>
        )}
      </div>
      <button type="button" onClick={onRefresh} disabled={isRefreshing}>
        Refresh
      </button>
    </div>
  )
}
