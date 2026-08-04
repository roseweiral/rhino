import type { UseEventQueryResult } from '../../hooks/useEventQuery'
import type { EventFilters } from '../../lib/eventsQuery'
import {
  DOG_SERVERS,
  FISH_USERS,
  KNIGHT_DATABASES,
  OTHER_MARKER_SUGGESTIONS,
} from '../../lib/markerSuggestions'

interface SuggestionChipsProps {
  values: readonly string[]
  field: keyof EventFilters
  currentValue: string | undefined
  onSelect: (field: keyof EventFilters, value: string) => void
}

function SuggestionChips({ values, field, currentValue, onSelect }: SuggestionChipsProps) {
  return (
    <div className="suggested-searches__chips">
      {values.map((value) => (
        <button
          key={value}
          type="button"
          className="suggested-searches__chip"
          aria-pressed={currentValue === value}
          onClick={() => onSelect(field, value)}
        >
          {value}
        </button>
      ))}
    </div>
  )
}

export interface SuggestedSearchesProps {
  query: UseEventQueryResult
}

/**
 * "Fish in the barrel" demonstration shortcuts: each chip sets exactly one
 * exact-match filter and re-runs the query through the same
 * useEventQuery/API path as a normal Search -- there is no separate query
 * mechanism here.
 */
export default function SuggestedSearches({ query }: SuggestedSearchesProps) {
  return (
    <section className="suggested-searches" aria-label="Suggested searches">
      <h2>Suggested searches</h2>
      <p className="suggested-searches__intro">
        Try one of these known demonstration values to find planted test events.
      </p>

      <div className="suggested-searches__group">
        <h3>Fish people</h3>
        <SuggestionChips
          values={FISH_USERS}
          field="db_user_name"
          currentValue={query.filters.db_user_name}
          onSelect={query.applySuggestion}
        />
      </div>

      <div className="suggested-searches__group">
        <h3>Dog servers</h3>
        <SuggestionChips
          values={DOG_SERVERS}
          field="server_host_name"
          currentValue={query.filters.server_host_name}
          onSelect={query.applySuggestion}
        />
      </div>

      <div className="suggested-searches__group">
        <h3>Knight databases</h3>
        <SuggestionChips
          values={KNIGHT_DATABASES}
          field="database_name"
          currentValue={query.filters.database_name}
          onSelect={query.applySuggestion}
        />
      </div>

      <div className="suggested-searches__group suggested-searches__group--other">
        <h3>Other markers</h3>
        <div className="suggested-searches__chips">
          {OTHER_MARKER_SUGGESTIONS.map((suggestion) => (
            <button
              key={suggestion.label}
              type="button"
              className="suggested-searches__chip"
              aria-pressed={query.filters[suggestion.field] === suggestion.value}
              onClick={() => query.applySuggestion(suggestion.field, suggestion.value)}
            >
              {suggestion.label}
            </button>
          ))}
        </div>
      </div>

      <div className="suggested-searches__footer">
        <p className="suggested-searches__note">
          Suggestions search within the currently selected time range. Increase the range if no
          matching event is found.
        </p>
        <button type="button" className="suggested-searches__clear" onClick={query.clearFilters}>
          Clear filters
        </button>
      </div>
    </section>
  )
}
