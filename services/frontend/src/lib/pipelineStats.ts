export interface PipelineStageStats {
  file_count: number
  total_size_bytes: number
}

export interface ProcessingStats {
  file_count: number
  active_batch_count: number
  known_row_count: number
}

export interface ProcessedStats {
  file_count: number
  total_size_bytes: number
  oldest_processed_at: string | null
}

export interface FailedStats {
  file_count: number
  batch_count: number
}

export interface PipelineStatistics {
  generated_at: string
  awaiting_ingestion: PipelineStageStats
  collected: PipelineStageStats
  processing: ProcessingStats
  processed: ProcessedStats
  failed: FailedStats
  // Lifetime counters -- unlike the five stage buckets above, these never
  // shrink (see collector's README section on pipeline statistics).
  total_files_seen: number
  total_events_stored: number
}

export async function fetchPipelineStatistics(
  baseUrl: string,
  signal?: AbortSignal,
): Promise<PipelineStatistics> {
  const response = await fetch(`${baseUrl}/api/pipeline/statistics`, { signal })
  if (!response.ok) {
    throw new Error(`unexpected status ${response.status}`)
  }
  return (await response.json()) as PipelineStatistics
}
