import type { FormEvent } from 'react'
import type { UseEventQueryResult } from '../../hooks/useEventQuery'
import { COMMON_FILTER_FIELDS, FILTER_FIELD_LABELS, MORE_FILTER_FIELDS, SQL_VERBS, type EventFilters } from '../../lib/eventsQuery'

interface FilterFieldProps {
  field: keyof EventFilters
  value: string
  onChange: (field: keyof EventFilters, value: string) => void
}

function FilterField({ field, value, onChange }: FilterFieldProps) {
  const label = FILTER_FIELD_LABELS[field]
  const inputId = `event-filter-${field}`

  if (field === 'sql_verb') {
    return (
      <div className="query-form__field">
        <label htmlFor={inputId}>{label}</label>
        <select id={inputId} value={value} onChange={(event) => onChange(field, event.target.value)}>
          <option value="">Any</option>
          {SQL_VERBS.map((verb) => (
            <option key={verb} value={verb}>
              {verb}
            </option>
          ))}
        </select>
      </div>
    )
  }

  return (
    <div className="query-form__field">
      <label htmlFor={inputId}>{label}</label>
      <input
        id={inputId}
        type="text"
        value={value}
        onChange={(event) => onChange(field, event.target.value)}
      />
    </div>
  )
}

export interface QueryFormProps {
  query: UseEventQueryResult
}

export default function QueryForm({ query }: QueryFormProps) {
  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    query.search()
  }

  function handleFilterChange(field: keyof EventFilters, value: string) {
    query.setFilter(field, value)
  }

  return (
    <form className="query-form" onSubmit={handleSubmit} aria-label="Event query filters">
      <fieldset className="query-form__range">
        <legend>Date and time range (London time)</legend>
        <div className="query-form__field">
          <label htmlFor="query-start-date">Start date</label>
          <input
            id="query-start-date"
            type="date"
            value={query.startDate}
            onChange={(event) => query.setStartDate(event.target.value)}
            required
          />
        </div>
        <div className="query-form__field">
          <label htmlFor="query-start-time">Start time</label>
          <input
            id="query-start-time"
            type="time"
            value={query.startTime}
            onChange={(event) => query.setStartTime(event.target.value)}
            required
          />
        </div>
        <div className="query-form__field">
          <label htmlFor="query-end-date">End date</label>
          <input
            id="query-end-date"
            type="date"
            value={query.endDate}
            onChange={(event) => query.setEndDate(event.target.value)}
            required
          />
        </div>
        <div className="query-form__field">
          <label htmlFor="query-end-time">End time</label>
          <input
            id="query-end-time"
            type="time"
            value={query.endTime}
            onChange={(event) => query.setEndTime(event.target.value)}
            required
          />
        </div>
      </fieldset>

      <fieldset className="query-form__common-filters">
        <legend>Common filters</legend>
        {COMMON_FILTER_FIELDS.map((field) => (
          <FilterField key={field} field={field} value={query.filters[field] ?? ''} onChange={handleFilterChange} />
        ))}
      </fieldset>

      <details className="query-form__more-filters">
        <summary>More filters</summary>
        <div className="query-form__more-filters-grid">
          {MORE_FILTER_FIELDS.map((field) => (
            <FilterField key={field} field={field} value={query.filters[field] ?? ''} onChange={handleFilterChange} />
          ))}
        </div>
      </details>

      <div className="query-form__actions">
        <button type="submit" disabled={query.isRefreshing}>
          Search
        </button>
        <button type="button" onClick={query.reset} disabled={query.isRefreshing}>
          Reset
        </button>
      </div>
    </form>
  )
}
