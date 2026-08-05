/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_APP_NAME?: string
  readonly VITE_FILE_INTAKE_PORT?: string
  readonly VITE_COLLECTOR_PORT?: string
  readonly VITE_PARQUET_PROCESSOR_PORT?: string
  readonly VITE_DATA_STORE_PORT?: string
  readonly VITE_PIPELINE_STATS_REFRESH_SECONDS?: string
  readonly VITE_BURST_FILE_COUNT?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
