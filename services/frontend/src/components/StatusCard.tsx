import type { ServiceState } from '../hooks/useService'

interface StatusCardProps {
  name: string
  state: ServiceState
  controllable?: boolean
  actionPending?: boolean
  onStart?: () => void
  onStop?: () => void
  burstLabel?: string
  burstPending?: boolean
  onBurst?: () => void
}

function describeStatus(state: ServiceState): string {
  if (state.phase === 'loading') return 'Checking...'
  if (state.phase === 'error') return 'Not connected'
  return state.data.status === 'ok' ? 'Healthy' : 'Unhealthy'
}

function statusTone(state: ServiceState): 'loading' | 'ok' | 'unhealthy' | 'error' {
  if (state.phase === 'loading') return 'loading'
  if (state.phase === 'error') return 'error'
  return state.data.status === 'ok' ? 'ok' : 'unhealthy'
}

export default function StatusCard({
  name,
  state,
  controllable = false,
  actionPending = false,
  onStart,
  onStop,
  burstLabel,
  burstPending = false,
  onBurst,
}: StatusCardProps) {
  const running = state.phase === 'ok' ? state.data.running : undefined

  return (
    <article className="status-card">
      <h3 className="status-card__name">{name}</h3>
      <p className="status-card__status">
        Status:{' '}
        <span className="status-card__status-value" data-tone={statusTone(state)}>
          {describeStatus(state)}
        </span>
      </p>
      {controllable && running !== undefined && (
        <p className="status-card__running">Worker: {running ? 'Running' : 'Stopped'}</p>
      )}
      {controllable && (
        <div className="status-card__actions">
          <button type="button" onClick={onStart} disabled={actionPending || running === true}>
            Start
          </button>
          <button type="button" onClick={onStop} disabled={actionPending || running === false}>
            Stop
          </button>
        </div>
      )}
      {onBurst && (
        <div className="status-card__actions status-card__actions--burst">
          <button type="button" onClick={onBurst} disabled={burstPending}>
            {burstPending ? 'Injecting…' : burstLabel}
          </button>
        </div>
      )}
    </article>
  )
}
