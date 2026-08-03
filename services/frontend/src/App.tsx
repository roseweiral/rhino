import Header from './components/Header'
import StatusCard from './components/StatusCard'
import { HEALTH_POLL_INTERVAL_MS, SERVICE_PORTS } from './config'
import { useService } from './hooks/useService'
import { buildServiceBaseUrl } from './lib/api'
import { deriveDatabaseState } from './lib/deriveDatabaseState'

const DEFAULT_APP_NAME = 'Rhino Logging'

export default function App() {
  const appName = import.meta.env.VITE_APP_NAME || DEFAULT_APP_NAME

  const fileIntake = useService(buildServiceBaseUrl(SERVICE_PORTS.fileIntake), HEALTH_POLL_INTERVAL_MS)
  const collector = useService(buildServiceBaseUrl(SERVICE_PORTS.collector), HEALTH_POLL_INTERVAL_MS)
  const parquetProcessor = useService(
    buildServiceBaseUrl(SERVICE_PORTS.parquetProcessor),
    HEALTH_POLL_INTERVAL_MS,
  )
  const dataStore = useService(buildServiceBaseUrl(SERVICE_PORTS.dataStore), HEALTH_POLL_INTERVAL_MS)
  const databaseState = deriveDatabaseState(collector.state)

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
        </section>
        <section className="status-grid" aria-label="Platform service status">
          <StatusCard
            name="File Intake"
            state={fileIntake.state}
            controllable
            actionPending={fileIntake.actionPending}
            onStart={fileIntake.start}
            onStop={fileIntake.stop}
          />
          <StatusCard
            name="Collector"
            state={collector.state}
            controllable
            actionPending={collector.actionPending}
            onStart={collector.start}
            onStop={collector.stop}
          />
          <StatusCard
            name="Parquet Processor"
            state={parquetProcessor.state}
            controllable
            actionPending={parquetProcessor.actionPending}
            onStart={parquetProcessor.start}
            onStop={parquetProcessor.stop}
          />
          <StatusCard name="Data Store" state={dataStore.state} />
          <StatusCard name="Database" state={databaseState} />
        </section>
      </main>
    </div>
  )
}
