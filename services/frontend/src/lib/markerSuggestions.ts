import type { EventFilters } from './eventsQuery'

// Mirrors services/file-intake/app/markers.py -- kept as a separate,
// independently-maintained copy (same reasoning as every other
// frontend/backend duplication in this project: these are two different
// languages/processes, and the source of truth for "what does the
// generator actually plant" is the Python module; this list only needs to
// stay in sync with it for the suggestions to stay useful, not be
// imported across a language boundary).
export const FISH_USERS = [
  'cod',
  'haddock',
  'salmon',
  'trout',
  'tuna',
  'mackerel',
  'sardine',
  'halibut',
  'marlin',
  'swordfish',
] as const

export const DOG_SERVERS = [
  'server-beagle',
  'server-boxer',
  'server-collie',
  'server-dachshund',
  'server-greyhound',
  'server-husky',
  'server-labrador',
  'server-poodle',
  'server-spaniel',
  'server-terrier',
] as const

// A curated, documented demonstration list -- not a claim to be "every"
// Knight of the Round Table. See the README's "Fish in the Barrel"
// section, and services/file-intake/app/markers.py, for the full
// rationale: Arthurian tradition has no single agreed roster, so this is
// a fixed, stable set chosen for recognisability.
export const KNIGHT_DATABASES = [
  'arthur',
  'lancelot',
  'gawain',
  'percival',
  'galahad',
  'tristan',
  'bedivere',
  'bors',
  'kay',
  'gereint',
  'lamorak',
  'gareth',
  'gaheris',
  'agravain',
  'palamedes',
] as const

export const SERVER_IP_MARKER = '1.1.1.1'
export const CLIENT_IP_MARKER = '2.2.2.2'
export const SQL_VERB_MARKER = 'BIG BAD ACTION'

export interface OtherMarkerSuggestion {
  label: string
  field: keyof EventFilters
  value: string
}

export const OTHER_MARKER_SUGGESTIONS: OtherMarkerSuggestion[] = [
  { label: `Server IP: ${SERVER_IP_MARKER}`, field: 'server_ip', value: SERVER_IP_MARKER },
  { label: `Client IP: ${CLIENT_IP_MARKER}`, field: 'client_ip', value: CLIENT_IP_MARKER },
  { label: `SQL verb: ${SQL_VERB_MARKER}`, field: 'sql_verb', value: SQL_VERB_MARKER },
]
