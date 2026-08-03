import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import App from './App'

const SERVICE_NAMES = ['File Intake', 'Collector', 'Parquet Processor', 'Data Store', 'Database']

afterEach(() => {
  cleanup()
  vi.unstubAllEnvs()
})

describe('App', () => {
  it('renders without crashing', () => {
    render(<App />)
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
  })

  it('shows "Rhino Logging" as the main h1 heading', () => {
    render(<App />)
    const headings = screen.getAllByRole('heading', { level: 1 })
    expect(headings).toHaveLength(1)
    expect(headings[0]).toHaveTextContent('Rhino Logging')
  })

  it('shows the supporting product description', () => {
    render(<App />)
    expect(
      screen.getByText(/collects, processes and stores system activity events/i),
    ).toBeInTheDocument()
  })

  it('shows an accessible rhino mascot graphic', () => {
    render(<App />)
    const image = screen.getByRole('img', { name: /rhino logging mascot/i })
    expect(image).toBeInTheDocument()
  })

  it('displays all five platform service cards', () => {
    render(<App />)
    for (const name of SERVICE_NAMES) {
      expect(screen.getByRole('heading', { level: 3, name })).toBeInTheDocument()
    }
  })

  it('shows "Not connected" for every service card, and only that many', () => {
    render(<App />)
    expect(screen.getAllByText('Not connected')).toHaveLength(SERVICE_NAMES.length)
  })

  it('falls back to the default app name when VITE_APP_NAME is unset', () => {
    vi.stubEnv('VITE_APP_NAME', '')
    render(<App />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Rhino Logging')
  })

  it('uses VITE_APP_NAME when it is provided', () => {
    vi.stubEnv('VITE_APP_NAME', 'Custom Rhino Name')
    render(<App />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Custom Rhino Name')
  })

  it('renders the initial page without making any network requests', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    render(<App />)
    expect(fetchSpy).not.toHaveBeenCalled()
    fetchSpy.mockRestore()
  })
})
