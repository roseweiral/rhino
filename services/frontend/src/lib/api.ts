export interface HealthResponse {
  service: string
  status: 'ok' | 'unhealthy'
  checks: Record<string, boolean>
  running?: boolean
}

export interface ControlResponse {
  service: string
  running: boolean
}

/** Reuses whatever host the browser loaded this page from, so the dashboard
 * still works if it's opened via something other than "localhost". */
export function buildServiceBaseUrl(port: number): string {
  return `${window.location.protocol}//${window.location.hostname}:${port}`
}

export async function fetchHealth(baseUrl: string, signal?: AbortSignal): Promise<HealthResponse> {
  const response = await fetch(`${baseUrl}/health`, { signal })
  // /health legitimately returns 503 (with a JSON body) when a service
  // reports itself unhealthy -- that's still a successful check, not a
  // request failure, so only genuinely unexpected statuses throw here.
  if (!response.ok && response.status !== 503) {
    throw new Error(`unexpected status ${response.status}`)
  }
  return (await response.json()) as HealthResponse
}

export async function postControl(baseUrl: string, action: 'start' | 'stop'): Promise<ControlResponse> {
  const response = await fetch(`${baseUrl}/${action}`, { method: 'POST' })
  if (!response.ok) {
    throw new Error(`failed to ${action}: ${response.status}`)
  }
  return (await response.json()) as ControlResponse
}
