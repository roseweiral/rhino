export const HEALTH_POLL_INTERVAL_MS = 15000

function envPort(name: keyof ImportMetaEnv, fallback: number): number {
  const raw = import.meta.env[name]
  const parsed = raw ? Number(raw) : NaN
  return Number.isFinite(parsed) ? parsed : fallback
}

export const SERVICE_PORTS = {
  fileIntake: envPort('VITE_FILE_INTAKE_PORT', 8081),
  collector: envPort('VITE_COLLECTOR_PORT', 8082),
  parquetProcessor: envPort('VITE_PARQUET_PROCESSOR_PORT', 8083),
  dataStore: envPort('VITE_DATA_STORE_PORT', 8084),
} as const

const pipelineStatsRefreshSeconds = envPort('VITE_PIPELINE_STATS_REFRESH_SECONDS', 10)
export const PIPELINE_STATS_REFRESH_INTERVAL_MS = pipelineStatsRefreshSeconds * 1000
