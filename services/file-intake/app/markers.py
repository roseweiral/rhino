"""'Fish in the Barrel' demonstration markers.

A small, configurable proportion of generated event rows get one or two
fields deliberately overwritten with recognisable, easy-to-search values,
so demos/training/testing can reliably find known rows in an otherwise
realistic dataset. See the README's "Fish in the Barrel" section for the
full rationale.

Every list here is intentionally centralised in this one module -- it's
the single source of truth the generator, and every test that asserts
against these values, both import from.
"""

import random
from dataclasses import dataclass

FISH_USERS = (
    "cod",
    "haddock",
    "salmon",
    "trout",
    "tuna",
    "mackerel",
    "sardine",
    "halibut",
    "marlin",
    "swordfish",
)

DOG_SERVERS = (
    "server-beagle",
    "server-boxer",
    "server-collie",
    "server-dachshund",
    "server-greyhound",
    "server-husky",
    "server-labrador",
    "server-poodle",
    "server-spaniel",
    "server-terrier",
)

# A curated, documented demonstration list -- NOT a claim to be "every"
# Knight of the Round Table. Arthurian tradition has no single agreed
# roster: medieval sources (and modern retellings) disagree on both
# membership and count. These fifteen names were chosen purely for being
# widely recognisable, so a demo user immediately knows they've found a
# planted value. Treat this as a fixed, stable set for searchability, not
# as historical or literary completeness.
KNIGHT_DATABASES = (
    "arthur",
    "lancelot",
    "gawain",
    "percival",
    "galahad",
    "tristan",
    "bedivere",
    "bors",
    "kay",
    "gereint",
    "lamorak",
    "gareth",
    "gaheris",
    "agravain",
    "palamedes",
)

SERVER_IP_MARKER = "1.1.1.1"
CLIENT_IP_MARKER = "2.2.2.2"

# Deliberately not a real SQL verb -- exercises the "unknown verb"
# classification path end to end (see parquet-processor's classification.py).
SQL_VERB_MARKER = "BIG BAD ACTION"
SQL_VERB_MARKER_OBJECT_NAME = "audit.demo_target"


def marker_full_sql(object_name: str = SQL_VERB_MARKER_OBJECT_NAME) -> str:
    """Recognisable, obviously-synthetic SQL text -- never intended to be
    executable, just plausible enough to look like a real logged statement."""
    return f"{SQL_VERB_MARKER} ON {object_name}"


# Every marker category a single event row can be assigned. Order here has
# no significance; kept as a tuple so selection can sample without
# replacement.
MARKER_CATEGORIES = (
    "fish_user",
    "dog_server",
    "knight_database",
    "server_ip",
    "client_ip",
    "sql_verb",
)


@dataclass
class MarkerStats:
    """Accumulates per-file marker counts for the aggregate log line --
    deliberately never logs individual rows or SQL text, only counts."""

    marker_rows: int = 0
    fish_user_markers: int = 0
    dog_server_markers: int = 0
    knight_database_markers: int = 0
    server_ip_markers: int = 0
    client_ip_markers: int = 0
    sql_verb_markers: int = 0

    def record(self, categories) -> None:
        self.marker_rows += 1
        for category in categories:
            attr = f"{category}_markers"
            setattr(self, attr, getattr(self, attr) + 1)

    def marker_percentage(self, total_rows: int) -> float:
        if total_rows == 0:
            return 0.0
        return round((self.marker_rows / total_rows) * 100, 2)

    def as_log_fields(self, total_rows: int) -> dict:
        return {
            "marker_rows": self.marker_rows,
            "marker_percentage": self.marker_percentage(total_rows),
            "fish_user_markers": self.fish_user_markers,
            "dog_server_markers": self.dog_server_markers,
            "knight_database_markers": self.knight_database_markers,
            "server_ip_markers": self.server_ip_markers,
            "client_ip_markers": self.client_ip_markers,
            "sql_verb_markers": self.sql_verb_markers,
        }


def is_marker_row(rng: random.Random, percentage: float) -> bool:
    """rng.random() is uniform on [0, 1); scaling percentage the same way
    keeps this exact for any percentage in [0, 100]."""
    return rng.random() * 100 < percentage


def choose_marker_categories(rng: random.Random, min_fields: int, max_fields: int) -> list:
    """Picks 1-2 (or as configured) *distinct* categories -- a category is
    never selected twice for the same event."""
    low = max(1, min(min_fields, len(MARKER_CATEGORIES)))
    high = max(low, min(max_fields, len(MARKER_CATEGORIES)))
    count = rng.randint(low, high)
    return rng.sample(MARKER_CATEGORIES, k=count)


def apply_marker(row: dict, categories, rng: random.Random) -> dict:
    """Overwrites only the fields corresponding to `categories` on `row`
    (a dict keyed by CSV_HEADER field names), in place, and returns it.
    Every other field is left exactly as the caller generated it."""
    for category in categories:
        if category == "fish_user":
            row["db_user_name"] = rng.choice(FISH_USERS)
        elif category == "dog_server":
            row["server_host_name"] = rng.choice(DOG_SERVERS)
        elif category == "knight_database":
            row["database_name"] = rng.choice(KNIGHT_DATABASES)
        elif category == "server_ip":
            row["server_ip"] = SERVER_IP_MARKER
        elif category == "client_ip":
            row["client_ip"] = CLIENT_IP_MARKER
        elif category == "sql_verb":
            row["sql_verb"] = SQL_VERB_MARKER
            row["object_name"] = SQL_VERB_MARKER_OBJECT_NAME
            row["full_sql"] = marker_full_sql(row["object_name"])
        else:
            raise ValueError(f"unknown marker category: {category}")
    return row
