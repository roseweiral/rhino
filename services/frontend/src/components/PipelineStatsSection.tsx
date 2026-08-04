import type { UsePipelineStatisticsResult } from '../hooks/usePipelineStatistics'
import { formatAge, formatBytes, formatCount } from '../lib/format'

interface PipelineStatsSectionProps {
  stats: UsePipelineStatisticsResult
}

function formatClockTime(date: Date | null): string {
  if (!date) return ''
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

export default function PipelineStatsSection({ stats }: PipelineStatsSectionProps) {
  const { data, phase, lastSuccessAt, isRefreshing, refresh } = stats

  return (
    <section className="pipeline-stats" aria-label="Pipeline activity">
      <div className="pipeline-stats__header">
        <h2>Pipeline activity</h2>
        <div className="pipeline-stats__controls">
          {lastSuccessAt && (
            <span className="pipeline-stats__last-refresh">Updated {formatClockTime(lastSuccessAt)}</span>
          )}
          <button type="button" onClick={refresh} disabled={isRefreshing}>
            Refresh
          </button>
        </div>
      </div>

      {phase === 'loading' && data === null && (
        <p className="pipeline-stats__message">Loading pipeline statistics…</p>
      )}

      {phase === 'error' && data === null && (
        <p className="pipeline-stats__message pipeline-stats__message--error">Statistics unavailable</p>
      )}

      {phase === 'error' && data !== null && (
        <p className="pipeline-stats__message pipeline-stats__message--stale">
          Statistics unavailable — showing data from {formatClockTime(lastSuccessAt)}
        </p>
      )}

      {data && (
        <div className="pipeline-stats__grid">
          <article className="pipeline-stat-card">
            <h3>Awaiting ingestion</h3>
            <p className="pipeline-stat-card__primary">{formatCount(data.awaiting_ingestion.file_count)} files</p>
            <p className="pipeline-stat-card__secondary">{formatBytes(data.awaiting_ingestion.total_size_bytes)}</p>
          </article>

          <article className="pipeline-stat-card">
            <h3>Collected</h3>
            <p className="pipeline-stat-card__primary">{formatCount(data.collected.file_count)} files</p>
            <p className="pipeline-stat-card__secondary">{formatBytes(data.collected.total_size_bytes)}</p>
          </article>

          <article className="pipeline-stat-card">
            <h3>Processing</h3>
            <p className="pipeline-stat-card__primary">{formatCount(data.processing.file_count)} files</p>
            <p className="pipeline-stat-card__secondary">
              {formatCount(data.processing.active_batch_count)} active batches
            </p>
            <p className="pipeline-stat-card__secondary">{formatCount(data.processing.known_row_count)} rows</p>
          </article>

          <article className="pipeline-stat-card">
            <h3>Processed</h3>
            <p className="pipeline-stat-card__primary">{formatCount(data.processed.file_count)} files</p>
            <p className="pipeline-stat-card__secondary">{formatBytes(data.processed.total_size_bytes)} retained</p>
            {data.processed.oldest_processed_at && (
              <p className="pipeline-stat-card__secondary">
                Oldest: {formatAge(data.processed.oldest_processed_at)}
              </p>
            )}
          </article>

          <article className="pipeline-stat-card pipeline-stat-card--failed">
            <h3>Failed</h3>
            <p className="pipeline-stat-card__primary">{formatCount(data.failed.file_count)} files</p>
            <p className="pipeline-stat-card__secondary">{formatCount(data.failed.batch_count)} batches</p>
          </article>
        </div>
      )}

      {data && (
        <dl className="pipeline-stats__totals">
          <div className="pipeline-stats__totals-item">
            <dt>Total files processed</dt>
            <dd>{formatCount(data.total_files_seen)}</dd>
          </div>
          <div className="pipeline-stats__totals-item">
            <dt>Total events stored</dt>
            <dd>{formatCount(data.total_events_stored)}</dd>
          </div>
        </dl>
      )}
    </section>
  )
}
