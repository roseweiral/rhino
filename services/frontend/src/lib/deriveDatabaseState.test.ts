import { describe, expect, it } from 'vitest'
import { deriveDatabaseState } from './deriveDatabaseState'

describe('deriveDatabaseState', () => {
  it('passes through the loading state unchanged', () => {
    expect(deriveDatabaseState({ phase: 'loading' })).toEqual({ phase: 'loading' })
  })

  it('passes through the error state unchanged', () => {
    expect(deriveDatabaseState({ phase: 'error' })).toEqual({ phase: 'error' })
  })

  it('reports database ok when collector\'s database check passes', () => {
    const result = deriveDatabaseState({
      phase: 'ok',
      data: { service: 'collector', status: 'ok', checks: { process: true, database: true } },
    })
    expect(result).toEqual({ phase: 'ok', data: { service: 'database', status: 'ok', checks: { database: true } } })
  })

  it('reports database unhealthy when collector\'s database check fails, even if collector itself is otherwise ok', () => {
    const result = deriveDatabaseState({
      phase: 'ok',
      data: { service: 'collector', status: 'ok', checks: { process: true, database: false } },
    })
    expect(result).toEqual({
      phase: 'ok',
      data: { service: 'database', status: 'unhealthy', checks: { database: false } },
    })
  })
})
