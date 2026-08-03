import { afterEach, describe, expect, it, vi } from 'vitest'
import { buildServiceBaseUrl, fetchHealth, postControl } from './api'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('buildServiceBaseUrl', () => {
  it('uses the current page protocol and hostname with the given port', () => {
    expect(buildServiceBaseUrl(8081)).toBe(`${window.location.protocol}//${window.location.hostname}:8081`)
  })
})

describe('fetchHealth', () => {
  it('returns the parsed JSON body on a 200 response', async () => {
    const payload = { service: 'collector', status: 'ok', checks: { database: true }, running: true }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(payload), { status: 200 })))

    const result = await fetchHealth('http://localhost:8082')
    expect(result).toEqual(payload)
  })

  it('returns the parsed JSON body on a 503 response (still a successful check)', async () => {
    const payload = { service: 'collector', status: 'unhealthy', checks: { database: false } }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(payload), { status: 503 })))

    const result = await fetchHealth('http://localhost:8082')
    expect(result).toEqual(payload)
  })

  it('throws on an unexpected non-200/503 status', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('nope', { status: 500 })))
    await expect(fetchHealth('http://localhost:8082')).rejects.toThrow()
  })
})

describe('postControl', () => {
  it('POSTs to the action path and returns the parsed body', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ service: 'collector', running: false }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await postControl('http://localhost:8082', 'stop')

    expect(fetchMock).toHaveBeenCalledWith('http://localhost:8082/stop', { method: 'POST' })
    expect(result).toEqual({ service: 'collector', running: false })
  })

  it('throws when the response is not ok', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('nope', { status: 500 })))
    await expect(postControl('http://localhost:8082', 'start')).rejects.toThrow()
  })
})
