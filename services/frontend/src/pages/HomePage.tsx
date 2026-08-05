import { Link } from 'react-router-dom'
import Header from '../components/Header'
import PipelineStatsSection from '../components/PipelineStatsSection'
import StatusCard from '../components/StatusCard'
import { BURST_FILE_COUNT, HEALTH_POLL_INTERVAL_MS, PIPELINE_STATS_REFRESH_INTERVAL_MS, SERVICE_PORTS } from '../config'
import { usePipelineStatistics } from '../hooks/usePipelineStatistics'
import { useService } from '../hooks/useService'
import { buildServiceBaseUrl } from '../lib/api'
import { deriveDatabaseState } from '../lib/deriveDatabaseState'

const DEFAULT_APP_NAME = 'Rhino Logging'

export default function HomePage() {
  const appName = import.meta.env.VITE_APP_NAME || DEFAULT_APP_NAME

  const fileIntake = useService(buildServiceBaseUrl(SERVICE_PORTS.fileIntake), HEALTH_POLL_INTERVAL_MS)
  const collector = useService(buildServiceBaseUrl(SERVICE_PORTS.collector), HEALTH_POLL_INTERVAL_MS)
  const parquetProcessor = useService(
    buildServiceBaseUrl(SERVICE_PORTS.parquetProcessor),
    HEALTH_POLL_INTERVAL_MS,
  )
  const dataStore = useService(buildServiceBaseUrl(SERVICE_PORTS.dataStore), HEALTH_POLL_INTERVAL_MS)
  const databaseState = deriveDatabaseState(collector.state)

  // The statistics endpoint lives on collector (it owns ingested_files) --
  // see README. PostgreSQL and this API remain authoritative: worker
  // control actions never optimistically adjust these numbers in React,
  // they just trigger a real refresh once the action has completed.
  const pipelineStats = usePipelineStatistics(
    buildServiceBaseUrl(SERVICE_PORTS.collector),
    PIPELINE_STATS_REFRESH_INTERVAL_MS,
  )

  async function withStatsRefresh<T>(action: () => Promise<T>): Promise<T> {
    const result = await action()
    pipelineStats.refresh()
    return result
  }

  return (
    <div className="app">
      <Header appName={appName} />
      <main className="app-main">
        <section className="intro">
          <h2>Platform overview</h2>
          <p>
            Rhino Logging collects, processes and stores system activity events for operational
            and audit investigation.
          </p>
          <Link to="/query" className="query-events-link">
            Query events
          </Link>
        </section>
        <section className="status-grid" aria-label="Platform service status">
          <StatusCard
            name="File Intake"
            state={fileIntake.state}
            controllable
            actionPending={fileIntake.actionPending}
            onStart={() => withStatsRefresh(fileIntake.start)}
            onStop={() => withStatsRefresh(fileIntake.stop)}
            burstLabel={`Burst ${BURST_FILE_COUNT} files`}
            burstPending={fileIntake.burstPending}
            onBurst={() => withStatsRefresh(fileIntake.burst)}
          />
          <StatusCard
            name="Collector"
            state={collector.state}
            controllable
            actionPending={collector.actionPending}
            onStart={() => withStatsRefresh(collector.start)}
            onStop={() => withStatsRefresh(collector.stop)}
          />
          <StatusCard
            name="Parquet Processor"
            state={parquetProcessor.state}
            controllable
            actionPending={parquetProcessor.actionPending}
            onStart={() => withStatsRefresh(parquetProcessor.start)}
            onStop={() => withStatsRefresh(parquetProcessor.stop)}
          />
          <StatusCard name="Data Store" state={dataStore.state} />
          <StatusCard name="Database" state={databaseState} />
        </section>
        <PipelineStatsSection stats={pipelineStats} />
      </main>
    </div>
  )
}
