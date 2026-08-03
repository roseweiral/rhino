import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import StatusCard from './StatusCard'

afterEach(cleanup)

describe('StatusCard', () => {
  it('shows "Checking..." while loading', () => {
    render(<StatusCard name="Collector" state={{ phase: 'loading' }} />)
    expect(screen.getByText('Checking...')).toBeInTheDocument()
  })

  it('shows "Not connected" on error', () => {
    render(<StatusCard name="Collector" state={{ phase: 'error' }} />)
    expect(screen.getByText('Not connected')).toBeInTheDocument()
  })

  it('shows "Healthy" when status is ok', () => {
    render(
      <StatusCard
        name="Collector"
        state={{ phase: 'ok', data: { service: 'collector', status: 'ok', checks: {} } }}
      />,
    )
    expect(screen.getByText('Healthy')).toBeInTheDocument()
  })

  it('shows "Unhealthy" when status is not ok', () => {
    render(
      <StatusCard
        name="Collector"
        state={{
          phase: 'ok',
          data: { service: 'collector', status: 'unhealthy', checks: { database: false } },
        }}
      />,
    )
    expect(screen.getByText('Unhealthy')).toBeInTheDocument()
  })

  it('does not show start/stop buttons when not controllable', () => {
    render(
      <StatusCard
        name="Data Store"
        state={{ phase: 'ok', data: { service: 'data-store', status: 'ok', checks: {} } }}
      />,
    )
    expect(screen.queryByRole('button', { name: 'Start' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Stop' })).not.toBeInTheDocument()
  })

  it('shows start/stop buttons and running state when controllable', () => {
    render(
      <StatusCard
        name="Collector"
        controllable
        state={{ phase: 'ok', data: { service: 'collector', status: 'ok', checks: {}, running: true } }}
      />,
    )
    expect(screen.getByText('Worker: Running')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Start' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Stop' })).toBeEnabled()
  })

  it('calls onStop when the Stop button is clicked', () => {
    const onStop = vi.fn()
    render(
      <StatusCard
        name="Collector"
        controllable
        state={{ phase: 'ok', data: { service: 'collector', status: 'ok', checks: {}, running: true } }}
        onStop={onStop}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(onStop).toHaveBeenCalledTimes(1)
  })

  it('disables both buttons while an action is pending', () => {
    render(
      <StatusCard
        name="Collector"
        controllable
        actionPending
        state={{ phase: 'ok', data: { service: 'collector', status: 'ok', checks: {}, running: true } }}
      />,
    )
    expect(screen.getByRole('button', { name: 'Start' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Stop' })).toBeDisabled()
  })
})
