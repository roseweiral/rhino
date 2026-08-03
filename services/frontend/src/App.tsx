import Header from './components/Header'
import StatusCard from './components/StatusCard'

const DEFAULT_APP_NAME = 'Rhino Logging'

const SERVICES = ['File Intake', 'Collector', 'Parquet Processor', 'Data Store', 'Database']

export default function App() {
  const appName = import.meta.env.VITE_APP_NAME || DEFAULT_APP_NAME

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
          {SERVICES.map((name) => (
            <StatusCard key={name} name={name} />
          ))}
        </section>
      </main>
    </div>
  )
}
