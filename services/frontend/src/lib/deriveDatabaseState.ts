import type { ServiceState } from '../hooks/useService'

/** The frontend never talks to PostgreSQL directly -- it can't, and
 * shouldn't. "Database" health is derived from collector's own /health
 * response, which already performs a live query against Postgres as one
 * of its checks. */
export function deriveDatabaseState(collectorState: ServiceState): ServiceState {
  if (collectorState.phase !== 'ok') {
    return collectorState
  }

  const databaseOk = collectorState.data.checks.database === true

  return {
    phase: 'ok',
    data: {
      service: 'database',
      status: databaseOk ? 'ok' : 'unhealthy',
      checks: { database: databaseOk },
    },
  }
}
