# Rhino Logging

Rhino Logging is an event processing pipeline, built up as a set of
independent Docker Compose services, with a React frontend that shows each
service's live health and can start/stop the three worker services. There
is still no query API for the event data itself, no auth, and no
navigation beyond the single dashboard page — those are later tasks.

## Services

| Container          | Purpose                                                                                     | Code |
|---------------------|-----------------------------------------------------------------------------------------------|------|
| `file-intake`       | Generates synthetic database-audit event files and publishes them as `.tgz` archives.        | [`services/file-intake/`](services/file-intake/) |
| `collector`         | Watches for those `.tgz` archives, waits for them to stop growing, copies and extracts them.  | [`services/collector/`](services/collector/) |
| `database`          | PostgreSQL. Tracks every file the collector has identified, and all batch processing metadata. | official `postgres` image + [`database/init/`](database/init/) |
| `parquet-processor` | Batches many extracted CSVs together and converts them into partitioned Parquet output.       | [`services/parquet-processor/`](services/parquet-processor/) |
| `data-store`        | Owns the persistent volume the Parquet dataset lives on. No API yet — just storage.           | [`services/data-store/`](services/data-store/) |
| `frontend`          | The Rhino Logging React dashboard: live health polling + start/stop.  | [`services/frontend/`](services/frontend/) |

Each service is a self-contained package under its own `services/<name>/`
directory — its own `Dockerfile` and, for the Python services, its own
`requirements.txt`, `app/` package, and `tests/`. Nothing is shared between
them at the code level; they only share data through Docker volumes and
Postgres. `frontend` is the one exception to "no shared code" being
relevant to it at all — it holds no business logic of its own, only a thin
HTTP client polling each backend service's own health/control endpoints
(the same pattern every backend service exposes, `control_server.py`,
duplicated per service rather than shared, same as everywhere else in this
project). If you're looking for a particular container's logic, that
container's directory is the only place to look.

```
rhino/
├── docker-compose.yml
├── .env
├── .gitignore
├── requirements-dev.txt            # Test-only deps for file-intake's tests/
├── README.md
├── database/
│   └── init/
│       ├── 001_create_ingested_files.sql          # Runs once, on first postgres startup
│       ├── 002_add_lifecycle_tracking_columns.sql # ingested_files: uncompressed_at etc.
│       ├── 003_create_parquet_processing_tables.sql # parquet_batches / _sources / _outputs
│       ├── 004_add_parquet_completed_at.sql       # ingested_files: parquet_completed_at
│       └── 005_create_service_control.sql         # Durable start/stop state per service
├── services/
│   ├── file-intake/
│   │   ├── Dockerfile
│   │   ├── requirements.txt        # psycopg2-binary (added for service_control only)
│   │   └── app/
│   │       ├── main.py             # Entrypoint: logging, dirs, signal handling, main loop
│   │       ├── config.py           # Env var parsing / defaults
│   │       ├── database.py         # Retry-aware connect() + minimal ControlRepository
│   │       ├── control_server.py   # GET /health, /status, POST /start, /stop
│   │       ├── generator.py        # CSV -> tgz -> validate -> atomic move workflow
│   │       └── fake_data.py        # Realistic random event data
│   ├── collector/
│   │   ├── Dockerfile
│   │   ├── requirements.txt        # psycopg2-binary
│   │   ├── app/
│   │   │   ├── main.py             # Entrypoint: logging, dirs, signal handling, poll loop
│   │   │   ├── config.py           # Env var parsing / defaults
│   │   │   ├── database.py         # Retry-aware connect() + PostgresFileRepository
│   │   │   ├── control_server.py   # GET /health (incl. live SELECT 1), /status, POST /start, /stop
│   │   │   ├── models.py           # IngestedFile / CandidateState / ArchiveValidationResult
│   │   │   ├── collector.py        # identify -> stability -> copy -> extract -> move state machine
│   │   │   ├── archive.py          # Safe tgz validation + extraction (no path traversal)
│   │   │   └── retention.py        # Deletes old archive/ sources and processed/ directories
│   │   └── tests/
│   │       ├── conftest.py
│   │       ├── fakes.py            # In-memory repository stand-in used by tests
│   │       ├── test_config.py
│   │       ├── test_archive.py
│   │       ├── test_retention.py
│   │       ├── test_collector.py
│   │       ├── test_database.py
│   │       └── test_control_server.py
│   ├── data-store/
│   │   ├── Dockerfile
│   │   ├── app/
│   │   │   ├── main.py             # Creates dirs, validates writable, logs ready, waits
│   │   │   └── control_server.py   # GET /health only -- no worker loop to control
│   │   └── tests/
│   │       ├── conftest.py
│   │       ├── test_main.py
│   │       └── test_control_server.py
│   ├── parquet-processor/
│   │   ├── Dockerfile
│   │   ├── requirements.txt        # psycopg2-binary, pyarrow
│   │   ├── app/
│   │   │   ├── main.py             # Entrypoint: logging, dirs, signal handling, poll loop
│   │   │   ├── config.py           # Env var parsing / defaults
│   │   │   ├── database.py         # Retry-aware connect() + ParquetRepository
│   │   │   ├── control_server.py   # GET /health (incl. live SELECT 1), /status, POST /start, /stop
│   │   │   ├── models.py           # CsvCandidate / BatchDecision / ParquetBatch(Source|Output)
│   │   │   ├── discovery.py        # Finds unclaimed CSVs, exact row counts
│   │   │   ├── batch_formation.py  # Applies the 4 batch-trigger rules
│   │   │   ├── input_schema.py     # Source CSV header/row validation
│   │   │   ├── classification.py   # sql_verb -> is_read/is_write/is_ddl/is_privilege_change
│   │   │   ├── fingerprint.py      # sql_fingerprint normalization + hash
│   │   │   ├── lineage.py          # Deterministic event_id
│   │   │   ├── row_transform.py    # Input row -> full Parquet output row
│   │   │   ├── parquet_schema.py   # PyArrow schema + row group size
│   │   │   ├── parquet_writer.py   # Streaming per-partition writer, size-targeted rollover
│   │   │   ├── batch_processor.py  # The Safe Output Workflow + rollback
│   │   │   └── recovery.py         # Startup/periodic stale-batch rollback
│   │   └── tests/
│   │       ├── conftest.py
│   │       ├── fakes.py            # In-memory repository stand-in used by tests
│   │       ├── test_config.py
│   │       ├── test_discovery.py
│   │       ├── test_batch_formation.py
│   │       ├── test_input_schema.py
│   │       ├── test_classification.py
│   │       ├── test_fingerprint.py
│   │       ├── test_lineage.py
│   │       ├── test_parquet_writer.py
│   │       ├── test_batch_processor.py
│   │       ├── test_recovery.py
│   │       └── test_control_server.py
│   └── frontend/
│       ├── Dockerfile
│       ├── package.json
│       ├── package-lock.json
│       ├── tsconfig.json
│       ├── vite.config.ts
│       ├── index.html
│       └── src/
│           ├── main.tsx
│           ├── App.tsx                 # Wires up 5 StatusCards to live polling + control
│           ├── App.css
│           ├── App.test.tsx
│           ├── config.ts               # HEALTH_POLL_INTERVAL_MS, per-service ports
│           ├── vite-env.d.ts
│           ├── assets/
│           │   └── rhino.jpg           # Mascot image (see Rhino graphic, below)
│           ├── components/
│           │   ├── Header.tsx
│           │   ├── RhinoGraphic.tsx
│           │   ├── StatusCard.tsx      # Status text, Worker: Running/Stopped, Start/Stop buttons
│           │   └── StatusCard.test.tsx
│           ├── hooks/
│           │   ├── useService.ts       # Polls /health every 15s; start()/stop() + re-poll
│           │   └── useService.test.ts
│           ├── lib/
│           │   ├── api.ts              # fetchHealth / postControl / buildServiceBaseUrl
│           │   ├── api.test.ts
│           │   ├── deriveDatabaseState.ts  # "Database" card <- collector's own health check
│           │   └── deriveDatabaseState.test.ts
│           └── test/
│               └── setup.ts
└── tests/                          # file-intake's tests
    ├── conftest.py
    ├── test_config.py
    ├── test_fake_data.py
    ├── test_generator.py
    ├── test_database.py
    └── test_control_server.py
```

## Starting the environment

```bash
docker compose up --build
```

Or in the background:

```bash
docker compose up --build -d
```

This starts all six containers. `file-intake`, `collector`, and
`parquet-processor` all wait for `database`'s healthcheck before starting
(`depends_on: condition: service_healthy`) — `file-intake` picked up this
dependency in this stage too, now that it needs Postgres for
`service_control`. `data-store` and `frontend` have no `depends_on` at
all: `data-store` doesn't touch Postgres, and the dashboard page always
renders even if every backend service is still starting — individual
cards just show `Not connected` until their poll succeeds.

Open the dashboard at [http://localhost:5173](http://localhost:5173) (or
whatever `FRONTEND_PORT` you've configured).

Stop everything with:

```bash
docker compose down
```

Containers handle `SIGTERM`/`SIGINT` cleanly — `file-intake` finishes or
safely quarantines the file it's writing, `collector` finishes its current
poll cycle before exiting, and `parquet-processor` finishes (or safely
rolls back) the batch it's working on. `docker compose down` keeps all
volumes (event data, collector data, Postgres data, the Parquet dataset).
To also remove them:

```bash
docker compose down -v
```

---

# file-intake

Invents realistic-looking database audit events, writes them as CSV,
compresses each CSV into a `.tgz` archive, and — once the archive is
verified complete — atomically publishes it into `archive/`. It simulates
an upstream system dropping event files for the collector to pick up.

## Directory layout

Storage is a named Docker volume, `rhino_data`, mounted into the container
at `/data` (configurable via `DATA_ROOT`). Four subdirectories are created
on container startup:

| Path                      | Purpose                                                                     |
|----------------------------|------------------------------------------------------------------------------|
| `/data/generator-working`  | Scratch space. CSV and `.tgz` files are created and validated here first.   |
| `/data/landing`            | Reserved for a future task. Not written to by the generator.                |
| `/data/archive`            | Where the generator publishes completed, validated `.tgz` files — the directory the `collector` service monitors. |
| `/data/logs`               | Log files generated by the service.                                        |

**Design decision — why `.tgz` files land in `archive/`, not `landing/`:**
`archive/` was defined as "files will be written here, we are pretending
this is another system" — that's exactly what the generator is: a stand-in
for an external system. `landing/` is kept in the directory structure (and
created on startup) for a possible future intake point, but nothing writes
to it yet.

## File creation workflow

For every file, the generator:

1. Writes the CSV entirely inside `generator-working/`, flushes, and `fsync`s it.
2. Builds a `.tgz` archive of that CSV, also inside `generator-working/`.
3. Opens the `.tgz` and confirms it contains exactly the expected CSV member.
4. Only if validation passes: atomically moves (`os.replace`) the `.tgz` into `archive/`, then deletes the temporary CSV.
5. If anything fails: logs the error, renames the leftover file(s) with a `.failed` suffix so they stay in `generator-working/` for investigation, and moves on to the next file rather than stopping the service.

Because `generator-working/` and `archive/` are subdirectories of the same
`rhino_data` volume mount, the move is a same-filesystem rename — atomic,
and never exposes a partially written file to anything watching `archive/`.

## CSV schema

Each CSV has this exact header, in this order:

```
date_time,server_ip,server_host_name,ip_address,client_ip,client_host_name,
server_type,source_program,database_name,service_name,db_user_name,os_user,
uid_chain,sql_verb,object_name,full_sql
```

- `date_time` — ISO 8601 UTC with microseconds, e.g. `2026-08-03T13:42:18.123456Z`. Timestamps within a file are spread across the previous few minutes.
- `server_type` — one of `PostgreSQL`, `Oracle`, `SQL Server`, `MySQL`, `MariaDB`, `DB2`.
- `source_program` — one of `psql`, `JDBC`, `ODBC`, `SQLPlus`, `DBeaver`, `PowerBI`, `Python`, `Java Application`, `.NET Application`.
- `sql_verb` — one of `SELECT`, `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `ALTER`, `DROP`, `GRANT`, `REVOKE`, `TRUNCATE`, `MERGE`, `CALL`.
- `full_sql` — generated to match the row's `sql_verb` and `object_name`.
- Every file has between 0 and 10,000 data rows (configurable); a 0-row file still contains the header.

Rows are written with Python's `csv` module, so commas, quotes, and other
special characters in `full_sql` are quoted correctly.

## "Fish in the barrel" demonstration markers

A small, configurable proportion of generated rows get one or two fields
deliberately overwritten with recognisable, easy-to-search values — the
theme is "fish in the barrel": planted test data that's trivial to find
again, mixed into an otherwise realistic dataset. This exists purely for
demos, training, and manual testing, so a user can reliably pull up a
known event via the [Query screen](#suggested-searches-fish-in-the-barrel)
instead of hunting through synthetic data for something recognisable.

**Rate**: `MARKER_EVENT_PERCENTAGE` (default `2`) — independently, for
*each* generated row, a `2`-in-`100` chance of being selected as a marker
row. This is a per-row probability, not a per-file quota: over a large
dataset the overall rate converges to ~2%, but any individual file
(especially a small one) may contain zero marker rows, and that's
expected, not a bug — see `test_small_files_are_not_required_to_contain_a_marker`
in the test suite.

**Fields per marker row**: `MARKER_MIN_FIELDS_PER_EVENT`/
`MARKER_MAX_FIELDS_PER_EVENT` (default `1`/`2`) — a selected row gets
either one or two *distinct* marker categories applied (never the same
category twice on one row), and every other field on that row is
generated completely normally. The goal is to "pepper" the dataset, not
to build obviously-artificial rows where every field looks planted.

**Marker categories**, all centrally defined in
`services/file-intake/app/markers.py`:

| Category | CSV field | Values |
|---|---|---|
| Fish database users | `db_user_name` | `cod`, `haddock`, `salmon`, `trout`, `tuna`, `mackerel`, `sardine`, `halibut`, `marlin`, `swordfish` |
| Dog-breed servers | `server_host_name` | `server-beagle`, `server-boxer`, `server-collie`, `server-dachshund`, `server-greyhound`, `server-husky`, `server-labrador`, `server-poodle`, `server-spaniel`, `server-terrier` |
| Knight databases | `database_name` | `arthur`, `lancelot`, `gawain`, `percival`, `galahad`, `tristan`, `bedivere`, `bors`, `kay`, `gereint`, `lamorak`, `gareth`, `gaheris`, `agravain`, `palamedes` |
| Server IP | `server_ip` | exactly `1.1.1.1` |
| Client IP | `client_ip` | exactly `2.2.2.2` |
| SQL verb | `sql_verb` | exactly `BIG BAD ACTION` |

**On the knight list**: Arthurian tradition has no single agreed-upon
"complete" roster of the Round Table — medieval sources (and modern
retellings) disagree on both membership and count. The fifteen names
above are a **fixed, curated demonstration list**, chosen purely for
being widely recognisable so a user immediately knows they've found a
planted value. Treat it as stable and documented, not as a claim to
historical or literary completeness.

**Server IP and client IP are independent** — selecting the server-IP
category never forces the client-IP category too, and vice versa; each
row's marker categories are chosen independently, so `server_ip` and
`client_ip` only appear together on the same row if that row happens to
be assigned both categories (e.g. as one of the two categories on a
two-marker row) by chance. A dog-breed hostname likewise has no
obligation to appear alongside the `1.1.1.1` server IP.

**`BIG BAD ACTION`**: a deliberately-not-a-real SQL verb, to exercise the
"unrecognised verb" path all the way through the pipeline. When selected,
`full_sql` is also set to a synthetic, obviously-non-executable value:
`BIG BAD ACTION ON audit.demo_target`. parquet-processor's classification
(`services/parquet-processor/app/classification.py`) already treated any
unrecognised verb safely *before* this task — it sets
`is_read`/`is_write`/`is_ddl`/`is_privilege_change` all to `false`, logs
`unknown_sql_verb`, and never rejects the row — so no parquet-processor
changes were needed to support this marker; it was already correct for
any unknown verb, and `BIG BAD ACTION` is simply the first one this
project deliberately exercises end-to-end.

**Never marker-only schema**: no new CSV column or Parquet field was
added for any of this. Marker values live in the exact same columns
normal data uses, so they're discoverable through the exact same query
path as everything else — which is the point: it exercises real
production behaviour, not a side channel.

**Aggregate-only logging**: individual marker rows and their values are
never logged (that would be excessive per-row logging). Instead, each
`event_file_created` log line carries aggregate counts for that file:

```
2026-08-04T18:54:23Z INFO event_file_created filename=events_20260804T185423_132814_0964740c.tgz rows=1583 size_bytes=79020 archive_path=/data/archive/events_20260804T185423_132814_0964740c.tgz duration_ms=26 marker_rows=310 marker_percentage=19.58 fish_user_markers=77 dog_server_markers=85 knight_database_markers=83 server_ip_markers=65 client_ip_markers=70 sql_verb_markers=80
```

(The example above is from a verification run with
`MARKER_EVENT_PERCENTAGE=20`, used deliberately to make marker rows
appear quickly — see [End-to-end verification](#end-to-end-verification)
for why, and confirmation the documented default of `2` was restored
afterward.) Category counts can sum to more than `marker_rows`, since a
two-marker row contributes to two categories at once.

**Testing**: `tests/test_markers.py` covers category selection (no
category repeated on one row, exactly the configured field-count range),
each category's value/field mapping, that normal rows are provably
untouched, CSV quoting of the marker SQL text, deterministic behaviour
via an injectable `random.Random` (every test forces specific outcomes
rather than relying on chance), file-level aggregate-count correctness,
and one statistical test with a fixed seed and a 20,000-row sample
asserting the observed rate lands within ±0.5 percentage points of the
configured 2% (a ~5-standard-deviation tolerance at that sample size —
generous enough to never flake, tight enough to catch a broken
probability). `tests_integration/test_marker_pipeline.py` (see
[Cross-service integration tests](#cross-service-integration-tests))
proves each marker category survives CSV generation, `.tgz` compression,
collector extraction, and Parquet conversion completely unchanged, and is
then found by a real DuckDB exact-match query.

## File naming

```
events_<YYYYMMDDTHHMMSS>_<microseconds>_<uuid8>.csv
events_<YYYYMMDDTHHMMSS>_<microseconds>_<uuid8>.tgz
```

e.g. `events_20260803T134218_123456_a82f19c4.tgz`, containing exactly
`events_20260803T134218_123456_a82f19c4.csv` with no extra directory
hierarchy.

## Configuration

| Variable                       | Default                    | Description                                  |
|----------------------------------|-----------------------------|------------------------------------------------|
| `LOG_LEVEL`                     | `INFO`                      | Python logging level                          |
| `DATA_ROOT`                     | `/data`                     | Root path inside the container for storage    |
| `GENERATOR_WORKING_DIRECTORY`   | `/data/generator-working`   | Scratch directory for in-progress files       |
| `LANDING_DIRECTORY`             | `/data/landing`             | Reserved for a future intake task             |
| `ARCHIVE_DIRECTORY`             | `/data/archive`             | Where completed, validated `.tgz` files go    |
| `LOGS_DIRECTORY`                | `/data/logs`                | Log output directory                          |
| `GENERATION_INTERVAL_SECONDS`   | `60`                        | Seconds between generation intervals          |
| `MIN_FILES_PER_INTERVAL`        | `1`                         | Minimum files generated per interval          |
| `MAX_FILES_PER_INTERVAL`        | `10`                        | Maximum files generated per interval          |
| `MIN_ROWS_PER_FILE`             | `0`                         | Minimum data rows per CSV                     |
| `MAX_ROWS_PER_FILE`             | `10000`                     | Maximum data rows per CSV                     |
| `MARKER_EVENT_PERCENTAGE`       | `2`                         | Chance (%) each generated row is a "fish in the barrel" marker row |
| `MARKER_MIN_FIELDS_PER_EVENT`   | `1`                         | Fewest distinct marker categories applied to a selected marker row |
| `MARKER_MAX_FIELDS_PER_EVENT`   | `2`                         | Most distinct marker categories applied to a selected marker row |
| `BURST_FILE_COUNT`              | `100`                       | Files generated by one manual burst (see below) |
| `FILE_INTAKE_CONTROL_PORT`      | `8081`                      | Port for `GET /health`, `GET /status`, `POST /start`/`/stop`/`/burst` |
| `POSTGRES_*`, `DB_CONNECT_RETRY_INTERVAL_SECONDS` | — (shared with collector) | Connection used solely for `service_control` (see frontend docs) |

## Health and worker control

file-intake now holds a Postgres connection — its first, added purely to
support the frontend's live dashboard (see the [frontend](#frontend)
section). `GET /health` reports process liveness and a live database ping;
`GET /status` reports whether the generation loop is currently active;
`POST /start`/`POST /stop` toggle it and persist the choice to
`service_control` so it survives a restart. Stopping the worker pauses
`generator.run_interval()` entirely — no new files are generated until
started again — while the container itself keeps running and stays
responsive to health checks.

## Manual burst generation

`POST /burst` generates `BURST_FILE_COUNT` files (default `100`)
immediately — this is the **Burst 100 files** button on the dashboard's
File Intake card (see [frontend](#live-status-and-worker-control)), for
quickly injecting a batch of data on demand rather than waiting for the
normal interval-based cadence.

A burst is deliberately **independent of the worker's start/stop
state** — it runs the exact same `process_single_file()` the interval
loop uses (so it also generates realistic data, including the same
["fish in the barrel" markers](#fish-in-the-barrel-demonstration-markers)
at the same configured rate), but it's an explicit one-shot action that
works whether the automatic loop is currently running or stopped. Each
file's own filename is already globally unique
(see [File naming](#file-naming)), so a burst can even safely overlap
with the interval loop generating files concurrently in the background —
nothing about running both at once is unsafe.

Only one burst can run at a time: a second `POST /burst` while one is
still in progress returns `409` rather than queuing or running
concurrently, so the reported count/duration always describes exactly
one burst (`generator._burst_lock`, an in-process lock — this is a UX
safeguard against a double click, not a correctness requirement, since
concurrent bursts would actually be safe).

```bash
curl -X POST http://localhost:8081/burst
```

```json
{ "requested": 100, "succeeded": 100, "failed": 0, "duration_ms": 8421 }
```

`succeeded`/`failed` can differ from `requested` if some files failed
validation mid-burst (quarantined with a `.failed` suffix, exactly like a
normal interval-loop failure) — a burst never stops early because of one
bad file. Logged as:

```
2026-08-04T19:05:36Z INFO burst_started file_count=100
2026-08-04T19:05:44Z INFO burst_completed requested=100 succeeded=100 failed=0 duration_ms=8421
```

## Watching logs

Logs are written to stdout (the primary mechanism) and also mirrored to
`/data/logs/file-intake.log` inside the volume:

```bash
docker compose logs -f file-intake
```

Each completed file logs a structured line, e.g.:

```
2026-08-03T13:42:18Z INFO event_file_created filename=events_20260803T134218_123456_a82f19c4.tgz rows=4821 size_bytes=938214 archive_path=/data/archive/events_20260803T134218_123456_a82f19c4.tgz duration_ms=842
```

## Inspecting generated archives

```bash
docker compose exec file-intake sh -c 'find /data/archive -type f -name "*.tgz"'
docker compose exec file-intake tar -tzf /data/archive/<example-file>.tgz
docker compose cp file-intake:/data/archive/<example-file>.tgz .
tar -tzf <example-file>.tgz
```

## Reducing the interval for local testing

Override `GENERATION_INTERVAL_SECONDS` (and optionally the file/row bounds)
without editing `.env` — e.g. via a `docker-compose.override.yml`, or:

```bash
GENERATION_INTERVAL_SECONDS=5 MAX_ROWS_PER_FILE=50 docker compose up --build
```

(Note: `env_file` values in `docker-compose.yml` are read from `.env`
directly, so shell-exported variables only take effect if you also add a
matching `environment:` override — a `docker-compose.override.yml` is the
cleanest way to do this repeatably.)

## Running the tests

Tests use `pytest` and only ever touch temporary directories (`tmp_path`),
never the real `data/` volume. `tests/test_markers.py` (25 tests) covers
the "fish in the barrel" marker system specifically — see its own section
above for what it asserts. `run_burst()` and the `/burst` endpoint are
covered in `tests/test_generator.py` and `tests/test_control_server.py`
respectively: requested-vs-succeeded-vs-failed counting, the configured
default file count, the overlap-prevention lock (`BurstAlreadyInProgress`
mapped to `409`), that markers still apply during a burst, and that
`/burst` works whether `running_event` is set or cleared.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest tests/ -v
```

---

# collector

Watches the `file-intake` service's `archive/` directory for completed
`.tgz` files, waits until each one is confirmed to have stopped growing,
then copies, validates, and extracts it into its own storage — recording
every file it sees in PostgreSQL along the way.

It does not parse or validate CSV content, and does not convert anything to
Parquet — that's future work.

## Directory lifecycle

| Path                        | Purpose                                                                 |
|-------------------------------|---------------------------------------------------------------------------|
| `/data/archive`               | The shared source directory populated by `file-intake`. The collector reads from it and, once it has fully extracted a file, is also the one thing allowed to delete from it (see Retention below). |
| `/collector-data/incoming`    | Stable `.tgz` files copied from the source directory.                     |
| `/collector-data/processing`  | Extracted CSV files, one subdirectory per archive, waiting to be claimed by `parquet-processor`. Never subject to retention. |
| `/collector-data/processed`   | One subdirectory per archive, holding its `.tgz` (placed by collector) and, once `parquet-processor` has committed its batch, its `.csv` too (placed by `parquet-processor`). Subject to retention. |
| `/collector-data/failed`      | Not written to by collector at all — this is where `parquet-processor` quarantines a CSV that failed validation. See parquet-processor's docs below. |

**Mount design decision:** the compose file mounts only the `archive`
subpath of the `rhino_data` volume into the collector, at `/data/archive`
(`volumes: - type: volume, source: rhino_data, target: /data/archive,
volume: subpath: archive`) — read-write. The collector never sees
`file-intake`'s `generator-working/`, `landing/`, or `logs/` directories at
all, and the mount is writable only because retention now needs to delete
from `archive/` once a file is safely extracted.

**Startup-ordering caveat this creates:** a subpath mount requires the
subpath to already exist inside the volume — on a brand-new, empty
`rhino_data` volume (e.g. right after `docker compose down -v`), nothing
has created `archive/` yet until `file-intake` runs its own
`ensure_directories()`. So `collector` also has
`depends_on: file-intake: condition: service_healthy` (on top of
`database`) — not because it needs anything from file-intake at runtime,
but purely so Compose delays creating collector's container (and
therefore attempting this mount) until file-intake's healthcheck confirms
it has already created that directory. Without this, `docker compose up
--build` can fail outright the very first time it's run against a fresh
volume.

A file's journey: `archive/<file>.tgz` (source) →
`incoming/<file>.tgz.partial` → `incoming/<file>.tgz` (atomic rename) →
`processing/<stem>/<file>.csv` (extracted, `uncompressed_at` recorded) →
`processed/<stem>/<file>.tgz` (atomic rename, collector's part done) →
`processed/<stem>/<file>.csv` joins it once `parquet-processor` commits the
batch containing it → both the whole `processed/<stem>/` directory *and*
the original `archive/` source are eventually deleted by retention (the
`processing/` side is already gone by then — see parquet-processor's
Source File Completion docs below).

## How file stability is checked

The collector polls the source directory every
`COLLECTOR_POLL_INTERVAL_SECONDS`. A newly seen `.tgz` file is inserted into
`ingested_files` immediately (`confirmed_not_growing = false`) and its size
is watched:

- Every poll, if at least `FILE_STABILITY_WAIT_SECONDS` has elapsed since
  the file was last checked, its current size is compared against the size
  recorded at that last check.
- **Unchanged** → the file is marked `confirmed_not_growing = true` and
  becomes eligible for copying.
- **Changed** → the new size is recorded and the timer resets; the file
  must then go a full, uninterrupted stability period with no further size
  change before it's considered stable.

Multiple files are tracked independently and concurrently — waiting on one
file's stability period never blocks polling or acting on any other file.

**On restart:** in-memory stability timers are not persisted. A file that
was mid-wait when the container restarted simply starts a fresh full
stability period rather than trusting a size observed before the restart —
simpler and safer than trying to reconstruct exact timing across a gap
where the collector wasn't watching.

## Idempotency

The `filename` uniqueness constraint on `ingested_files` prevents duplicate
rows. Beyond that, every stage checks the filesystem before acting:

- Copy is skipped if the file already exists in `incoming/` or `processed/`.
- Extraction is skipped if the file's `processing/<stem>/` directory already
  has content (never silently overwritten).
- The move to `processed/` is skipped if it's already there.
- **The `processing/<stem>/` directory is the durable "fully handled"
  marker.** It's the one artifact retention never deletes, so once it has
  content, the collector skips copy/extract/move entirely for that
  filename — even after its `processed/` copy and its `archive/` original
  have both since been deleted by retention. Without this, a source file
  (which keeps reappearing in every `archive/` scan until it's deleted)
  would be endlessly recopied and re-extracted the moment its `processed/`
  copy aged out.

So a file that's constantly visible in `archive/` on every poll is only
ever *acted on* once — polling repeatedly is safe, and so is restarting the
container mid-lifecycle. Filename is the identity key for now; the code is
structured so a checksum could be added to `insert_identified_file` /
`get_file_record` later without changing the surrounding logic.

## Copy workflow

1. Copy `archive/<file>.tgz` to `incoming/<file>.tgz.partial`.
2. Flush and `fsync` the destination.
3. Verify the copied size matches the source size.
4. Atomically rename `.partial` → the final filename.

If anything fails, the exception is logged, any leftover `.partial` file is
removed, and the file is retried on a later poll cycle. The source file in
`archive/` is never modified during copying, and is only ever deleted much
later, by retention, once it's been fully extracted (see below).

## Archive validation and extraction

Before extracting, each archive is checked for:

- opens cleanly as a gzip-compressed tar;
- contains at least one `.csv` member;
- no entry is an absolute path, contains `../`, or is a symlink/hardlink
  that would resolve outside the destination directory.

Extraction only ever writes regular files whose resolved path stays inside
`processing/<stem>/` — there's no bare `extractall()`. If validation fails,
the file is logged and left in `incoming/` (not moved to `processed/`), and
the collector moves on to the next file.

## Retention

Every poll cycle, the collector runs two independent retention passes, both
using the same `PROCESSED_RETENTION_HOURS` window (default `4`):

1. **`processed/<stem>/`** — since the parquet-processor started placing
   each source's CSV beside its `.tgz` (`processed/<stem>/<file>.tgz` +
   `.csv`), a whole per-source directory is deleted only once **all** of
   these hold: it's older than the retention window, **and** its
   `ingested_files` row has `parquet_completed_at` set. That flag is set by
   `parquet-processor`, not by the collector itself — see
   [parquet-processor's Source File Completion section](#source-file-completion)
   below for exactly what it certifies. Age alone is never enough here: a directory belonging
   to a source that's still forming/processing/failed in a batch, or that
   the parquet-processor hasn't even claimed yet, is retained no matter how
   old it is.
2. **`archive/`** — a `.tgz` source file is deleted only if *both* of these
   hold: it's older than the retention window, **and** its `ingested_files`
   row already has `uncompressed_at` set (i.e. the collector has fully
   extracted it). `deleted_from_archive_at` is recorded when it happens.

**Design decision — why collector reads a flag instead of querying the
parquet_* tables directly:** `parquet-processor` sets
`ingested_files.parquet_completed_at` as the very last thing it does for a
source, once that source's entire batch has committed. Collector's
`retention.py` only ever reads this one column — it has no knowledge of
`parquet_batches` / `parquet_batch_sources` / `parquet_batch_outputs` at
all. This keeps the two services' code fully decoupled (matching how every
other service here owns its own schema knowledge end to end) while still
giving collector a correct, safe signal.

`processing/<stem>/` — CSVs not yet claimed by a batch — and
`data-store/parquet/` are never touched by collector's retention at all.

## `ingested_files` table

Created automatically by [`database/init/`](database/init/) the first time
the `database` container starts against an empty volume. Numbered scripts
run in order — `001_create_ingested_files.sql` creates the table,
`002_add_lifecycle_tracking_columns.sql` adds the three timestamp columns
below. Further scripts can be added the same way; a real migration tool
can replace this mechanism later without changing the collector's
`database.py`.

```sql
CREATE TABLE IF NOT EXISTS ingested_files (
    id BIGSERIAL PRIMARY KEY,
    date_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    filename TEXT NOT NULL,
    identified_on_file_intake TIMESTAMPTZ NOT NULL,
    size_bytes BIGINT NOT NULL,
    confirmed_not_growing BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT ingested_files_filename_key UNIQUE (filename)
);

ALTER TABLE ingested_files
    ADD COLUMN IF NOT EXISTS uncompressed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS deleted_from_processed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS deleted_from_archive_at TIMESTAMPTZ;

ALTER TABLE ingested_files
    ADD COLUMN IF NOT EXISTS parquet_completed_at TIMESTAMPTZ;
```

| Column                       | Set when                                                          |
|---------------------------------|------------------------------------------------------------------|
| `confirmed_not_growing`      | The file's size held steady for one full stability period.        |
| `uncompressed_at`            | The archive was successfully extracted into `processing/`.        |
| `deleted_from_processed_at`  | Retention deleted its copy from `processed/`.                     |
| `deleted_from_archive_at`    | Retention deleted the original from `archive/` (only possible after `uncompressed_at` is set). |
| `parquet_completed_at`       | Set by `parquet-processor` (not by collector) once this source's entire batch has committed. Gates `processed/` retention. |

## Configuration

| Variable                            | Default            | Description                                        |
|----------------------------------------|----------------------|-------------------------------------------------------|
| `LOG_LEVEL`                          | `INFO`               | Python logging level                                  |
| `SOURCE_ARCHIVE_DIRECTORY`           | `/data/archive`      | Shared source directory to monitor (read-write; see Retention) |
| `COLLECTOR_DATA_ROOT`                | `/collector-data`    | Root of the collector's own storage                   |
| `COLLECTOR_POLL_INTERVAL_SECONDS`    | `5`                  | Seconds between scans of the source directory         |
| `FILE_STABILITY_WAIT_SECONDS`        | `60`                 | Required unchanged-size period before a file is stable|
| `PROCESSED_RETENTION_HOURS`          | `4`                  | Age after which entries in `processed/` are deleted, and after which already-extracted sources in `archive/` are deleted |
| `DB_CONNECT_RETRY_INTERVAL_SECONDS`  | `5`                  | Delay between database connection retries             |
| `POSTGRES_DB`                        | `event_processor`    | Database name                                          |
| `POSTGRES_USER`                      | `event_processor`    | Database user                                           |
| `POSTGRES_PASSWORD`                  | `change-me`          | Database password (set via `.env`, never hard-coded)   |
| `POSTGRES_HOST`                      | `database`           | Postgres hostname (the compose service name)           |
| `POSTGRES_PORT`                      | `5432`               | Postgres port                                           |
| `COLLECTOR_CONTROL_PORT`             | `8082`               | Port for `GET /health`, `GET /status`, `POST /start`/`/stop` |

## Database connection behaviour

On startup, the collector retries connecting to PostgreSQL indefinitely
(logging each failed attempt) rather than crashing if `database` isn't
ready yet. Docker Compose also gates this with a healthcheck:
`collector` has `depends_on: database: condition: service_healthy`, so it
won't even start until `pg_isready` succeeds inside the `database`
container.

## Health and worker control

`GET /health` reports process liveness and a live `SELECT 1` against
Postgres — this is also what the frontend's "Database" card reads (see the
[frontend](#frontend) section); there's no separate database-facing
endpoint anywhere. `GET /status` reports whether `poll_once()` is
currently active; `POST /start`/`POST /stop` toggle it and persist the
choice to `service_control`. Stopping the worker pauses identification,
stability checks, copying, extraction, and retention all together — the
whole poll cycle — until started again.

## Pipeline statistics

`GET /api/pipeline/statistics` is collector's newest endpoint — it exists
here (rather than as a new dedicated service) because collector already
owns `ingested_files`, where most of this state lives, and because "reuse
the existing backend/API service" was the explicit brief. Every value
comes from PostgreSQL; React never queries the database, and never
inspects any container's filesystem — that's the whole point of this
endpoint existing.

### Lifecycle model

Every logical source archive (a `.tgz` and its one extracted `.csv`,
always counted as **one** file, never two) maps to exactly one current
`ingested_files.lifecycle_status`:

```
identified -> stability_check -> collected -> processing -> processed -> retention_deleted
                                                    \
                                                     -> failed
```

| Value                | Set by              | Meaning                                                         |
|-------------------------|------------------------|----------------------------------------------------------------|
| `identified`          | collector             | Row just inserted; column default, never re-set once past it.   |
| `stability_check`     | collector             | Set immediately on identification — the stability clock starts in the same step, so there's no separate "identified but not yet watched" window in this implementation. |
| `collected`           | collector              | Confirmed stable, copied, and extracted; also the state a source is *reverted to* if a batch that had claimed it later fails or is released. |
| `waiting_for_batch`   | *(reserved, unused)*  | Kept in the `CHECK` constraint for schema completeness/future use, but this implementation never distinguishes it from `collected` — nothing happens at a "waiting" moment, so there's no event to hang a separate transition off. |
| `processing`          | parquet-processor      | Source has been claimed by a batch (`parquet_batch_sources` row exists). |
| `processed`           | parquet-processor      | That batch committed successfully.                               |
| `retention_deleted`   | collector (retention)  | The `processed/<stem>/` directory was deleted; **the database row is never deleted** — this is deliberately permanent, historical metadata. |
| `failed`              | collector or parquet-processor | Terminal. See below.                                    |

Two columns already existed for other reasons and are reused here rather
than duplicated: `uncompressed_at` (≈ "extracted"), `parquet_completed_at`
(≈ "processed"), and `deleted_from_processed_at` (≈ "retention_deleted").
Only genuinely new state was added: `lifecycle_status` itself,
`failure_message`, and `csv_size_bytes` (the extracted CSV's size was
never tracked before). `retained_source_size_bytes` is **not** a stored
column — it's computed at query time as `size_bytes + csv_size_bytes`,
so it can never drift out of sync with the two numbers it's derived from.

**Failure is now terminal, not retried forever.** Before this task,
collector retried a permanently-malformed `.tgz` on every single poll,
forever — there was no way for it to ever stop. Archive-validation and
extraction failures are content-based and deterministic: retrying the
exact same bytes will fail the exact same way every time. Both now call
`mark_collection_failed()`, which is a one-way door — `process_file()`
skips any source already `failed` on every subsequent poll. The file is
left exactly where it is (`incoming/`) for manual investigation; nothing
is auto-quarantined into a separate directory the way parquet-processor's
failures are, since this task didn't ask for that.

**A batch failure never leaves a source stuck in limbo.** When
parquet-processor claims a source, it sets `processing` immediately. If
that batch later fails or is recovered as stale, every source that isn't
the one actually responsible is *released* — and release now also reverts
`lifecycle_status` back to `collected` in the same operation (see
`ParquetRepository.release_source` in parquet-processor's own code), so it
correctly reappears under "Collected" rather than being stuck showing
"Processing" against a batch that no longer exists.

### The five dashboard statistics

| Card                 | Definition                                                                              | Fields |
|-------------------------|-----------------------------------------------------------------------------------------|--------|
| **Awaiting ingestion** | `lifecycle_status IN ('identified', 'stability_check')`                                | `file_count`, `total_size_bytes` (archive size only — no CSV exists yet) |
| **Collected**          | `lifecycle_status IN ('collected', 'waiting_for_batch')`                               | `file_count`, `total_size_bytes` (archive + csv) |
| **Processing**         | Sources claimed by a batch whose `batch_status IN ('forming', 'ready', 'processing')`  | `file_count`, `active_batch_count` (distinct batches), `known_row_count` |
| **Processed**          | `lifecycle_status = 'processed'` — committed, still sitting in `processed/` awaiting retention | `file_count`, `total_size_bytes` (archive + csv = the actual retained footprint, **not** Parquet output size), `oldest_processed_at` |
| **Failed**             | `lifecycle_status = 'failed'` sources, plus `parquet_batches.batch_status = 'failed'`   | `file_count`, `batch_count` (independent numbers — a batch can fail without any one source being "responsible", see parquet-processor's Failure and rollback docs) |

"Processing" is deliberately **not** derived from `ingested_files` alone —
it's a live join against `parquet_batch_sources`/`parquet_batches`, which
is the actual source of truth for which batch is active and how many rows
it's expected to carry. This keeps `active_batch_count` and
`known_row_count` exact rather than inferred.

Every value is produced by **one SQL statement** (CTEs, not a persisted
`CREATE VIEW`) — a single statement is inherently one consistent snapshot
under Postgres's MVCC, which is what "one logically consistent snapshot"
actually requires; wrapping several separate autocommitted statements in
an explicit transaction would have been more code for the same guarantee.
See `_PIPELINE_STATISTICS_QUERY` in `app/database.py` for the full query.

### Two lifetime counters

Alongside the five stage buckets above, the response also carries two
numbers that are deliberately **not** filtered by current
`lifecycle_status` and never shrink over the life of the deployment:

| Field | Definition |
|---|---|
| `total_files_seen` | `COUNT(*) FROM ingested_files` — every source archive collector has ever identified, in *any* state, including ones that have since failed or been retention-deleted. This is "how many `.tgz` files has this system ever seen", not "how many are currently in some particular stage". |
| `total_events_stored` | `COALESCE(SUM(row_count), 0) FROM parquet_batch_outputs` — every row ever committed to the Parquet dataset. `parquet_batch_outputs` rows are only ever written by parquet-processor *after* a batch's output has been validated and committed (see parquet-processor's Safe Output Workflow docs); a failed or rolled-back batch never reaches that point, so this can't overcount. Retention only ever deletes collector's own local `processed/` copies and the original `.tgz`, never the Parquet files themselves or their `parquet_batch_outputs` rows, so this can't undercount either — it is a true, permanent lifetime total. |

Both are read from tables collector already had access to for other
stages (`ingested_files` is collector's own table; `parquet_batch_outputs`
is read the same way `processing`'s join already reads
`parquet_batch_sources`/`parquet_batches` — all in the same one-statement
snapshot as everything else above).

### API contract

```json
{
  "generated_at": "2026-08-03T18:52:00Z",
  "awaiting_ingestion": {"file_count": 12, "total_size_bytes": 193252557},
  "collected": {"file_count": 28, "total_size_bytes": 432852172},
  "processing": {"file_count": 46, "active_batch_count": 2, "known_row_count": 683241},
  "processed": {"file_count": 73, "total_size_bytes": 1932735283, "oldest_processed_at": "2026-08-03T16:38:00Z"},
  "failed": {"file_count": 1, "batch_count": 0},
  "total_files_seen": 160,
  "total_events_stored": 4820193
}
```

All counts and byte values are plain integers; timestamps are UTC
ISO 8601 with a `Z` suffix. No formatted display strings, no database
credentials, ever. On a database failure, the endpoint returns `503` with
`{"error": "..."}` rather than crashing the control server thread.

```bash
curl http://localhost:8082/api/pipeline/statistics
```

Logged for every request (never including credentials):

```
2026-08-03T18:52:00Z INFO pipeline_statistics_requested
2026-08-03T18:52:00Z INFO pipeline_statistics_returned awaiting_ingestion=12 collected=28 processing=46 processed=73 failed=1 total_files_seen=160 total_events_stored=4820193 query_duration_ms=18 response_duration_ms=19
```

### Inspecting source lifecycle state directly

```bash
docker compose exec database psql -U event_processor -d event_processor
```

```sql
SELECT
    lifecycle_status,
    COUNT(*) AS file_count,
    SUM(COALESCE(size_bytes, 0) + COALESCE(csv_size_bytes, 0)) AS retained_size_bytes
FROM ingested_files
GROUP BY lifecycle_status
ORDER BY lifecycle_status;
```

## Watching collector logs

```bash
docker compose logs -f collector
```

Example log lines:

```
2026-08-03T14:45:10Z INFO file_identified filename=events_20260803T144500.tgz size_bytes=482910 source=/data/archive/events_20260803T144500.tgz
2026-08-03T14:46:10Z INFO file_confirmed_stable filename=events_20260803T144500.tgz size_bytes=482910
2026-08-03T14:46:10Z INFO copy_completed filename=events_20260803T144500.tgz size_bytes=482910 destination=/collector-data/incoming/events_20260803T144500.tgz
2026-08-03T14:46:10Z INFO extraction_completed filename=events_20260803T144500.tgz extracted_files=['events_20260803T144500.csv'] count=1 duration_ms=12
2026-08-03T14:46:10Z INFO archive_moved_to_processed filename=events_20260803T144500.tgz destination=/collector-data/processed/events_20260803T144500/events_20260803T144500.tgz
2026-08-03T19:02:00Z INFO processed_file_deleted filename=events_20260803T144500.tgz age_seconds=15410 retention_hours=4
2026-08-03T19:02:00Z INFO archive_file_deleted filename=events_20260803T144500.tgz age_seconds=15470 retention_hours=4
```

## Connecting to PostgreSQL

```bash
docker compose exec database psql -U event_processor -d event_processor
```

## Inspecting the `ingested_files` table

```sql
SELECT
    id,
    date_time,
    filename,
    identified_on_file_intake,
    size_bytes,
    confirmed_not_growing,
    uncompressed_at,
    deleted_from_processed_at,
    deleted_from_archive_at
FROM ingested_files
ORDER BY identified_on_file_intake DESC;
```

Or in one line from the shell:

```bash
docker compose exec database psql -U event_processor -d event_processor -c \
  "SELECT filename, confirmed_not_growing, uncompressed_at, deleted_from_processed_at, deleted_from_archive_at FROM ingested_files ORDER BY identified_on_file_intake DESC;"
```

## Running the tests

Collector tests use `pytest`, temporary directories, and an in-memory fake
repository (`tests/fakes.py`) that implements the same interface as
`PostgresFileRepository` — no live Postgres is needed to exercise the
identification / stability / copy / extraction / retention logic. Database
connection *retry* behaviour is tested with a fake `connect_func`; the
actual SQL is exercised by running the full stack and inspecting the table
as above.

```bash
python3 -m venv .venv-collector
source .venv-collector/bin/activate
pip install -r services/collector/requirements.txt -r requirements-dev.txt
pytest services/collector/tests -v
```

Run this as a separate `pytest` invocation from `file-intake`'s tests —
both services define their own top-level `app` package, so running them in
the same process would collide.

---

# data-store

Owns the persistent volume the Parquet dataset lives on: `/data-store`,
containing `working/`, `parquet/`, and `failed/`. It's a distinct
deployment and storage boundary: `file-intake` and `collector` have no
access to this volume at all; only `parquet-processor` writes to it.
data-store itself now also *reads* from it, via the event query engine
below — writing and querying are still cleanly separated, just within the
same container (see the read-only mount note there).

On startup it creates all three directories if missing, writes and deletes
a probe file in each to confirm they're actually writable, logs
`data_store_ready`, and then just waits — handling `SIGTERM`/`SIGINT`
cleanly like every other service here.

## Health check

`GET /health` on `DATA_STORE_CONTROL_PORT` (default `8084`) re-runs the
same write-and-delete probe against all three directories live and reports
`working_writable`/`parquet_writable`/`failed_writable`. There's no
`/status` or `/start`/`/stop` — data-store has no worker loop, so nothing
to pause. It's the only backend service the frontend polls that never
talks to Postgres at all.

```bash
docker compose logs -f data-store
```

## Event query engine (DuckDB over Parquet)

`POST /api/events/query` searches the Parquet event dataset directly —
this is what the frontend's [Query screen](#query-screen) calls. The flow
is exactly:

```
React Query screen -> data-store's control server -> DuckDB -> Parquet files
```

React never talks to PostgreSQL, the data-store filesystem, or DuckDB
directly, and it never submits arbitrary SQL — every request is a JSON
body validated against a fixed shape and a small set of allow-lists
(`app/query_validation.py`), and the only SQL ever executed is one of two
hardcoded `SELECT` templates built in `app/query_engine.py`.

### Read-only access to the dataset

`parquet-processor` remains the only writer to the Parquet dataset.
data-store's own container mounts the *same* named volume a second time,
at a different path, read-only:

```yaml
volumes:
  - data_store:/data-store          # existing read-write mount
  - data_store:/data-store-query:ro # dedicated to the query engine
```

`PARQUET_QUERY_PATH` (default `/data-store-query/parquet`) points at this
second mount, so the query engine can never write back into the dataset
it's reading — enforced by the OS, independent of anything the DuckDB
connection itself does. Verified for real in this task's full-stack
check: `touch`ing a file under `/data-store-query` inside the running
container fails with `Read-only file system`.

Deliberately the *whole volume* is mounted a second time, not just a
`parquet` subpath — a subpath mount resolves at container-creation time,
and on a completely fresh volume `parquet/` doesn't exist yet until
data-store's own startup creates it (the same class of race this project
hit once already with collector's `archive` subpath mount). The query
engine already has to tolerate `parquet/` not existing yet regardless,
since that's exactly what an empty data-store looks like, so there's no
extra edge case introduced by mounting the volume root instead.

On top of the OS-level read-only mount: every DuckDB connection this
engine opens is a fresh in-memory catalog (`duckdb.connect(':memory:')`)
with nothing attached — there is no persistent `.duckdb` file to open in
read-only mode the way there would be for a normal DuckDB database, so
"read-only connection" here means the engine's SQL is limited to two
fixed `SELECT ... FROM read_parquet(...)` templates; no code path in
`query_engine.py` ever builds or executes `CREATE`/`INSERT`/`COPY`/`ATTACH`.

### Partition pruning

The output dataset is Hive-partitioned by `year=/month=/day=/hour=`. Given
the requested UTC `start_time`/`end_time`, `resolve_partition_files()`
computes exactly which hourly partition directories could contain a
matching row, and globs only those directories for `.parquet` files —
never the whole dataset. A ten-minute query normally resolves to one, or
at most two, partition directories. If a directory doesn't exist yet (or
the whole dataset is empty), the resulting file list is simply empty and
the query returns `200` with zero rows without ever touching DuckDB.

The resolved file paths (not user input — built only from validated
datetime integers) are passed into `read_parquet($files, hive_partitioning
= true)` as a bound parameter, alongside every filter value and the date
range bounds, all bound the same way. Filter/sort *column names* come only
from fixed allow-lists (`FILTERABLE_FIELDS`, `SORTABLE_FIELDS`) — never
interpolated from unchecked client input.

### API contract

```json
{
  "start_time": "2026-08-04T15:40:00Z",
  "end_time": "2026-08-04T15:50:00Z",
  "filters": {
    "server_host_name": "db-server-018",
    "db_user_name": "engineer123"
  },
  "page": 1,
  "page_size": 100,
  "sort": { "field": "date_time", "direction": "desc" }
}
```

```json
{
  "generated_at": "2026-08-04T15:50:02Z",
  "query_duration_ms": 184,
  "page": 1,
  "page_size": 100,
  "total_matching_rows": 2847,
  "total_pages": 29,
  "sort": { "field": "date_time", "direction": "desc" },
  "rows": []
}
```

`start_time` is inclusive, `end_time` is exclusive
(`date_time >= start_time AND date_time < end_time`) — so consecutive
windows never double-count a row that lands exactly on the boundary.
Every populated filter combines with `AND`; blank filter values are
dropped before validation even runs. Every row includes all sixteen
original CSV fields
(`date_time`, `server_ip`, `server_host_name`, `ip_address`, `client_ip`,
`client_host_name`, `server_type`, `source_program`, `database_name`,
`service_name`, `db_user_name`, `os_user`, `uid_chain`, `sql_verb`,
`object_name`, `full_sql`) plus lineage fields
(`event_id`, `source_archive`, `source_filename`, `source_record_number`,
`batch_id`, `sql_fingerprint`). Timestamps are converted from DuckDB's
native `datetime` to UTC ISO 8601 with a trailing `Z` at the API boundary
— the same class of "don't assume the driver's native type is JSON-safe"
lesson the pipeline-statistics endpoint already had to learn the hard way
with Postgres's `Decimal`.

```bash
curl -X POST http://localhost:8084/api/events/query \
  -H "Content-Type: application/json" \
  -d '{
    "start_time": "2026-08-04T15:40:00Z",
    "end_time": "2026-08-04T15:50:00Z",
    "filters": {
      "server_host_name": "db-server-018",
      "db_user_name": "engineer123"
    },
    "page": 1,
    "page_size": 100,
    "sort": { "field": "date_time", "direction": "desc" }
  }'
```

### Validation and safety

| Rule | Enforced by |
|---|---|
| `start_time`/`end_time` mandatory, `start < end` | `query_validation.parse_query_request` |
| Range capped at `EVENT_QUERY_MAX_RANGE_DAYS` (default `31`) | same |
| Filter field names from a fixed allow-list; unknown names rejected | same |
| `page_size` from `{50, 100, 250, 500}`, capped by `EVENT_QUERY_MAX_PAGE_SIZE` | same |
| Sort field from a fixed allow-list; direction only `asc`/`desc` | same |
| Query cancelled after `EVENT_QUERY_TIMEOUT_SECONDS` (default `30`) | `query_engine._execute_with_timeout`, via `DuckDBPyConnection.interrupt()` from a watchdog thread |

The frontend independently enforces the same range/page-size rules before
ever calling the API — purely for immediate feedback. It is not the
security boundary; every rule above is re-checked server-side regardless
of what the frontend sent.

On a validation failure the API returns `400` with `{"error": "..."}`; on
timeout, `504`; on an unexpected DuckDB failure, `500` with a generic
message — the real DuckDB error (which could otherwise echo back file
paths or SQL fragments) is logged server-side only, never returned to the
client.

### Configuration

| Variable | Default | Description |
|---|---|---|
| `PARQUET_QUERY_PATH` | `/data-store-query/parquet` | Root of the read-only Parquet mount the query engine reads |
| `EVENT_QUERY_MAX_RANGE_DAYS` | `31` | Maximum allowed `end_time - start_time` |
| `EVENT_QUERY_DEFAULT_PAGE_SIZE` | `100` | Page size used when the request omits `page_size` |
| `EVENT_QUERY_MAX_PAGE_SIZE` | `500` | Also caps which of `{50,100,250,500}` are accepted |
| `EVENT_QUERY_TIMEOUT_SECONDS` | `30` | Wall-clock budget per request, shared across its count + page queries |

### Logging

```
2026-08-04T15:50:02Z INFO event_query_received start_time=2026-08-04T15:40:00Z end_time=2026-08-04T15:50:00Z filters=db_user_name,server_host_name page=1 page_size=100 sort_field=date_time sort_direction=desc
2026-08-04T15:50:02Z INFO event_query_completed start_time=2026-08-04T15:40:00Z end_time=2026-08-04T15:50:00Z filters=db_user_name,server_host_name page=1 page_size=100 matches=2847 returned=100 duration_ms=184
```

Only *filter field names* are logged, never their values (which could be
sensitive — a `db_user_name` or `full_sql` value, for instance). Full SQL
event content is never logged anywhere.

### Running the tests

```bash
python3 -m venv .venv-data-store
source .venv-data-store/bin/activate
pip install -r services/data-store/requirements.txt -r requirements-dev.txt
pytest services/data-store/tests -v
```

`tests/test_query_engine.py` is the important one: it writes real Parquet
files with PyArrow into real Hive-partitioned directories under `tmp_path`
and runs the actual DuckDB-backed engine against them — including a test
that plants a corrupt, unopenable file in a partition *outside* the
requested range to prove pruning genuinely restricts which files DuckDB
ever sees, not just that filtering happens to hide the extra rows. Fake
repositories (used everywhere else in this project) would never exercise
DuckDB's own type conversions or Hive-partition file discovery, which is
exactly the class of gap that let a Decimal-vs-int mismatch slip past
mocked tests in the pipeline-statistics feature earlier — the same reason
this suite insists on real files.

---

# parquet-processor

Converts the CSVs the collector has extracted into a partitioned Parquet
dataset. It does not parse CSVs one at a time and write one Parquet file
per CSV — see below for why, and what it does instead. It does not
implement a query API, authentication, Parquet compaction, or anomaly
detection — those are separate, later tasks.

## Source-file processing vs. batch processing

Earlier services in this pipeline (`file-intake`, `collector`) each act on
one file at a time: generate one archive, copy one archive, extract one
archive. `parquet-processor` is different by design — **the batch, not the
individual CSV, is the unit of work.** It waits until it has a batch's
worth of CSVs (by one of four rules below), then reads every CSV in that
batch, combines their rows by event hour, and writes as few Parquet files
as make sense for the data — routinely far fewer files than there were
input CSVs, with rows from many different `.tgz` archives sitting side by
side in the same Parquet file. Every row still carries exactly which CSV
and which archive it came from (see Source lineage, below) — batching
changes how data is grouped for storage, not what can be traced back about
any individual event.

## How batches are triggered

`parquet-processor` polls `/collector-data/processing` every
`PARQUET_PROCESSOR_POLL_INTERVAL_SECONDS` for CSVs nobody has claimed yet.
A batch starts as soon as **any one** of these becomes true:

| Trigger            | Condition                                                            |
|----------------------|--------------------------------------------------------------------|
| `max_files`         | `MAX_CSV_FILES_PER_BATCH` (default `100`) CSVs are waiting.          |
| `max_rows`          | The accumulated row count would reach `MAX_ROWS_PER_BATCH` (default `1,000,000`). |
| `max_wait`          | The oldest waiting CSV has been sitting for `MAX_BATCH_WAIT_SECONDS` (default `600`), even if neither cap was reached. |
| `oversized_source`  | The single oldest waiting CSV *alone* already exceeds `MAX_ROWS_PER_BATCH`. It becomes its own one-file batch immediately, rather than blocking behind normal batch formation or being permanently skipped. |

Row counts used for these thresholds are **exact**, not estimated — each
candidate CSV is scanned once with a fast byte-level newline count (no CSV
parsing) before it's considered, so `MAX_ROWS_PER_BATCH` is a hard,
precisely-enforced cap: a batch never deliberately contains more than
`MAX_CSV_FILES_PER_BATCH` files or `MAX_ROWS_PER_BATCH` rows. If nothing
has been triggered, `parquet-processor` just logs what it's waiting on and
polls again.

`TARGET_PARQUET_FILE_SIZE_MB` (default `128`) is the fourth configuration
value, but it doesn't gate *when* a batch starts — it controls how output
within an already-triggered batch is chunked into files (see Target file
sizing, below).

## How multiple CSV files combine into shared Parquet output

Once a batch is claimed, every one of its CSVs is read (in bounded chunks,
not all at once — see Memory bounds), and every row is routed to a
partition buffer keyed by that row's own `date_time` (year/month/day/hour).
Rows from different source CSVs — and different `.tgz` archives — landing
in the same hour are simply appended to the same in-progress buffer, and
end up in the same Parquet file when that buffer is flushed. A four-CSV
batch spanning two hours might produce:

```
/data-store/parquet/year=2026/month=08/day=03/hour=15/
    part-<batch-id>-0001.parquet   # rows from file-a.csv, file-b.csv, file-c.csv
/data-store/parquet/year=2026/month=08/day=03/hour=16/
    part-<batch-id>-0001.parquet   # rows from file-b.csv, file-d.csv
    part-<batch-id>-0002.parquet   # more hour=16 rows, once the first file hit its target size
```

Rows from different hours are never mixed into the same file, no matter
how small the resulting file ends up.

## Event-time partitioning

Output is partitioned by each row's **own** `date_time` —
`year=/month=/day=/hour=` — never by CSV creation time, archive creation
time, `collector_identified_at`, or batch creation time. A single batch
commonly writes into several hour partitions if its source rows span more
than one hour.

## Target Parquet file sizing

Rows for a given partition are buffered (as a PyArrow table, so `.nbytes`
gives an accurate estimate) and flushed to a `.parquet.partial` file once
that estimate reaches `TARGET_PARQUET_FILE_SIZE_MB`. This is a target, not
a guarantee — a partition with too little data, or the tail end of a
batch, produces a smaller final file rather than being padded, merged
across batches, or held back. To bound memory use, buffers are also
re-checked periodically while still reading through a batch's CSVs (every
5,000 rows read, across all sources), not only once the whole batch has
been read — so one very active partition can't grow unbounded across a
1,000,000-row batch.

Within each Parquet file, `server_type`, `source_program`, `sql_verb`,
`database_name`, and `service_name` use dictionary encoding (small,
repeated value sets), and rows are grouped into row groups of 65,536 rows —
a middle ground between per-row-group overhead (too small) and predicate
pushdown granularity for filtering by `date_time` or `server_host_name`
(too large). See `app/parquet_schema.py` for the full schema and the
reasoning inline.

## Source lineage

Every Parquet row carries, unconditionally:

| Field                       | Meaning                                                              |
|--------------------------------|---------------------------------------------------------------------|
| `source_archive`             | The originating `.tgz` filename.                                     |
| `source_filename`             | The originating CSV filename.                                        |
| `source_record_number`       | 1-based row number within that CSV (data rows only, header excluded).|
| `collector_identified_at`    | When `collector` first saw that archive (`ingested_files.identified_on_file_intake`). |
| `batch_id`                  | Which batch produced this row.                                       |
| `schema_version`             | The Parquet schema version this row was written under.                |

Combined with `parquet_batch_sources` and `parquet_batch_outputs` in
Postgres, any row can be traced: Parquet row → `batch_id` → its
`parquet_batches` row → its `parquet_batch_sources` rows → the exact source
CSV and `.tgz` archive → `source_record_number` back to the exact original
CSV line.

### Deterministic `event_id`

`event_id` is a SHA-256 hex digest over `source_archive`, `source_filename`,
`source_record_number`, `date_time`, `server_host_name`, `db_user_name`,
and `full_sql`, joined with `|` (see `app/lineage.py`). It is **not** a
random UUID — reprocessing the exact same source row (say, after the crash
recovery scenario described below) always produces the same `event_id`,
which makes any resulting duplicate rows trivially detectable/de-duplicable
by a downstream consumer.

### `sql_fingerprint`

A stable fingerprint for "the same query shape regardless of literal
values." Exact algorithm (see `app/fingerprint.py`, `normalize_sql()`):

1. Lowercase the entire string.
2. Replace every quoted string literal (`'...'` or `"..."`) with a single `?`.
3. Replace every standalone numeric literal with a single `?` (digits that
   are part of an identifier, like `table2`, are left alone).
4. Collapse all whitespace runs to a single space and trim the ends.
5. Strip one trailing semicolon, if present.
6. SHA-256 hex digest of the result.

So `SELECT * FROM customers WHERE customer_id = 1234;` and
`select * from customers where customer_id = 9876` produce the same
fingerprint. This is deliberately simple textual normalization, not a SQL
parser — see `services/parquet-processor/tests/test_fingerprint.py` for the
exact behavior this guarantees (and doesn't — e.g. SQL-style doubled-quote
escaping inside a literal isn't specially handled).

### SQL classification

`is_read` / `is_write` / `is_ddl` / `is_privilege_change` are derived from
`sql_verb` (`app/classification.py`):

| Category           | Verbs                                                    |
|-----------------------|----------------------------------------------------------|
| Read                | `SELECT`, `SHOW`, `DESCRIBE`, `EXPLAIN`                    |
| Write               | `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `TRUNCATE`, `CALL`  |
| DDL                 | `CREATE`, `ALTER`, `DROP`, `RENAME`, `COMMENT`             |
| Privilege change    | `GRANT`, `REVOKE`                                          |

An unrecognised verb keeps its original value in `sql_verb`, gets all four
classification flags set to `false`, logs a warning, and never fails the
batch.

## Database tables

Created by [`database/init/003_create_parquet_processing_tables.sql`](database/init/003_create_parquet_processing_tables.sql).
PostgreSQL stores processing metadata only — individual event rows live
exclusively in Parquet, never in the database.

- **`parquet_batches`** — one row per batch: status (`forming` → `ready` →
  `processing` → `completed`/`failed`), trigger, row/file counts, timing,
  `error_message`.
- **`parquet_batch_sources`** — one row per claimed CSV: which batch, which
  `ingested_files` row, status (`claimed` → `processing` →
  `completed`/`failed`), row count, and — on failure — `error_row_number` +
  `error_message`. `UNIQUE (source_archive, source_filename)` is the
  concurrency-safety mechanism (see Database-backed claiming, below).
- **`parquet_batch_outputs`** — one row per final Parquet file: which
  batch, its `year`/`month`/`day`/`hour` partition, its path, row count,
  size. `parquet_path` is `UNIQUE` — the database, like the filesystem,
  never records the same final file twice.

## Database-backed claiming

A CSV is claimed with `INSERT INTO parquet_batch_sources (...) ON CONFLICT
(source_archive, source_filename) DO NOTHING RETURNING id`. This is chosen
over `SELECT ... FOR UPDATE SKIP LOCKED` deliberately: `SKIP LOCKED` is the
right tool when there's a pre-populated queue table of "available" rows to
lock and skip past; here, a file's availability is defined by the *absence*
of a `parquet_batch_sources` row, which `SKIP LOCKED` has nothing to lock.
`ON CONFLICT DO NOTHING` is the standard, documented PostgreSQL idiom for
"insert if not already claimed, safely under concurrency" — the exact same
approach `collector` already uses for `ingested_files`. Even though only
one `parquet-processor` instance runs today, this guarantees a source CSV
can never belong to more than one active batch, regardless of how many
instances are ever run.

## Failure and rollback

`parquet-processor` never writes into `/data-store/parquet/` (final
storage) or marks anything `completed` in the database until the **entire**
batch — every claimed source, every partition output — has been fully read
and validated. Until that single commit point, everything lives under
`/data-store/working/<batch-id>/`, including a `manifest.json` (batch id,
trigger, and every claimed source's path and expected row count, for
diagnostics). That's the whole rollback strategy: there is nothing to undo
in final storage, because nothing was ever written there before the batch
proved good end to end.

If any source CSV fails header or row validation (a single invalid row
fails its whole CSV, which fails the whole batch — malformed rows are never
silently skipped):

1. The batch's `parquet_batches` row is marked `failed`, with the error
   recorded.
2. The one responsible source is marked `failed` in `parquet_batch_sources`
   (with `error_row_number` and `error_message`), and its CSV is moved to
   `/collector-data/failed/<source-archive-name>/source.csv`, alongside an
   `error.json` (batch id, source archive/filename, row number, error
   category, message, timestamp).
3. Every *other* claimed source for that batch is released — its
   `parquet_batch_sources` row is deleted outright, making it immediately
   claimable again by a future batch. A CSV is never moved to the failure
   area just because a sibling CSV in the same batch failed.
4. The batch's working directory is discarded.

The same rollback path also covers infrastructure-level problems (a
Parquet file that fails to validate after writing, an input/output row
count mismatch, or any unexpected exception) — in those cases no single
source is "responsible," so all claimed sources are released rather than
any one of them being quarantined.

## Restart recovery

Checked every poll cycle (including the first one after startup), not just
once at boot: any batch that has been sitting in `forming`/`ready`/
`processing` for longer than `PARQUET_STALE_BATCH_MINUTES` (default `30`)
is treated as abandoned and rolled back — marked `failed`, all its claimed
sources released, its working directory removed.

This is safe because of the same commit-point design described above: a
batch found non-`completed` was interrupted before ever writing to final
storage in the overwhelming majority of cases, so there is nothing in
`/data-store/parquet/` for recovery to reconcile — just a working directory
of temporary files to discard.

**Known accepted edge case:** a crash landing in the narrow window *during*
the final commit loop — after some partition files were already atomically
moved into final storage and recorded in `parquet_batch_outputs`, but
before the batch itself reached `completed` — leaves those already-written
files exactly where they are. They are valid, self-contained Parquet data,
and recovery **never deletes or overwrites** them, even though the batch's
own row ends up `failed`. Recovery still releases that batch's sources, so
a later batch reprocesses them — and because `event_id` is a deterministic
hash of stable source fields (not `batch_id`), any resulting duplicate rows
carry the *same* `event_id` as the ones already committed, so they're
trivially de-duplicable downstream. This trade-off keeps recovery simple
and never risks corrupting or losing already-committed data, at the cost of
a small, detectable chance of duplicate rows after a crash in that specific
window. See `app/recovery.py` for the full reasoning in code.

## Source File Completion

Once a batch fully commits, each of its source CSVs is moved from
`/collector-data/processing/<stem>/<file>.csv` to
`/collector-data/processed/<stem>/<file>.csv` — beside the `.tgz` the
collector already placed there — and its now-empty `processing/<stem>/`
directory is removed. Only after that move does `parquet-processor` set
`ingested_files.parquet_completed_at`, the flag collector's own retention
reads (see collector's Retention section above) to know it's finally safe
to delete `processed/<stem>/` once it's old enough.

## Memory bounds

Source CSVs are read with Python's standard `csv` module in a streaming
fashion (one row at a time, never the whole file into memory), and
partition buffers are periodically flushed well before a whole batch's
worth of rows would ever need to sit in memory at once (every 5,000 rows
read, checked against `TARGET_PARQUET_FILE_SIZE_MB`) — see Target file
sizing, above, and `app/batch_processor.py`'s `CHUNK_SIZE`.

## Configuration

| Variable                              | Default                          | Description                                    |
|------------------------------------------|-------------------------------------|---------------------------------------------------|
| `LOG_LEVEL`                            | `INFO`                              | Python logging level                               |
| `PROCESSING_DIRECTORY`                | `/collector-data/processing`        | Where collector leaves extracted CSVs              |
| `PROCESSED_DIRECTORY`                 | `/collector-data/processed`         | Where completed CSVs are moved beside their `.tgz` |
| `FAILED_DIRECTORY`                    | `/collector-data/failed`            | Where invalid CSVs are quarantined                 |
| `DATA_STORE_ROOT`                     | `/data-store`                       | Root of the data-store volume                       |
| `MAX_CSV_FILES_PER_BATCH`             | `100`                               | Batch file-count trigger / hard cap                |
| `MAX_ROWS_PER_BATCH`                  | `1000000`                           | Batch row-count trigger / hard cap                 |
| `MAX_BATCH_WAIT_SECONDS`              | `600`                               | Max wait before batching whatever is available     |
| `TARGET_PARQUET_FILE_SIZE_MB`         | `128`                               | Target (not guaranteed) size per output file       |
| `PARQUET_PROCESSOR_POLL_INTERVAL_SECONDS` | `5`                              | Seconds between scans of `processing/`             |
| `PARQUET_COMPRESSION`                 | `snappy`                            | Parquet compression codec                          |
| `PARQUET_SCHEMA_VERSION`              | `1`                                 | Written into every row and `parquet_batches`       |
| `PARQUET_STALE_BATCH_MINUTES`         | `30`                                | Age before an unfinished batch is recovered/rolled back |
| `POSTGRES_*`, `DB_CONNECT_RETRY_INTERVAL_SECONDS` | — (shared with collector)  | Same connection-retry behaviour as collector       |
| `PARQUET_PROCESSOR_CONTROL_PORT`      | `8083`                              | Port for `GET /health`, `GET /status`, `POST /start`/`/stop` |

## Health and worker control

Same pattern as collector: `GET /health` includes a live Postgres ping,
`GET /status` reports whether the poll loop (recovery scan + batch
discovery/formation/processing) is active, and `POST /start`/`POST /stop`
toggle it and persist to `service_control`. Stopping mid-batch never
happens mid-flight — `poll_once()` is only skipped *between* cycles, the
same way `PARQUET_STALE_BATCH_MINUTES` recovery already works safely (see
Restart recovery, above) — so a stop always lands between a completed
batch and the next one starting, never in the middle of one.

## Watching logs

```bash
docker compose logs -f parquet-processor
```

```
2026-08-03T16:20:00Z INFO batch_trigger_met trigger=max_files candidate_files=100
2026-08-03T16:20:00Z INFO files_claimed batch_id=20260803T162000-a82f19c4 count=100 source_rows=814322
2026-08-03T16:20:01Z INFO partitions_selected batch_id=20260803T162000-a82f19c4 partitions=[(2026, 8, 3, 15), (2026, 8, 3, 16), (2026, 8, 3, 17)]
2026-08-03T16:20:18Z INFO final_parquet_file_created batch_id=20260803T162000-a82f19c4 path=/data-store/parquet/year=2026/month=08/day=03/hour=16/part-20260803T162000-a82f19c4-0001.parquet rows=132048 size_bytes=71288214
2026-08-03T16:30:10Z INFO batch_completed batch_id=20260803T162000-a82f19c4 source_files=100 source_rows=814322 parquet_rows=814322 parquet_files=6 partitions=3 total_size_bytes=427819210 trigger=max_files duration_ms=18230
```

## Inspecting batch records

```bash
docker compose exec database \
  psql -U event_processor -d event_processor \
  -c "SELECT * FROM parquet_batches ORDER BY created_at DESC;"

docker compose exec database psql -U event_processor -d event_processor -c \
  "SELECT source_archive, source_filename, processing_status, source_row_count FROM parquet_batch_sources ORDER BY created_at DESC;"

docker compose exec database psql -U event_processor -d event_processor -c \
  "SELECT parquet_path, partition_year, partition_month, partition_day, partition_hour, row_count FROM parquet_batch_outputs ORDER BY created_at DESC;"
```

## Inspecting Parquet output

```bash
find data-store/parquet -type f -name "*.parquet"
```

With [DuckDB](https://duckdb.org/) (no separate query service needed for
local inspection — reads the files directly):

```sql
SELECT *
FROM read_parquet(
    '/data-store/parquet/year=*/month=*/day=*/hour=*/*.parquet',
    hive_partitioning = true
)
WHERE date_time BETWEEN
    TIMESTAMP '2026-08-03 15:00:00'
    AND TIMESTAMP '2026-08-03 16:00:00'
AND server_host_name = 'db-server-018'
ORDER BY date_time;
```

## Running the tests

Like collector's, these tests use `pytest`, temporary directories, and an
in-memory fake repository (`tests/fakes.py`) implementing the same
interface as `ParquetRepository` — including its `ON CONFLICT`-style claim
semantics — so the full identify → claim → validate → write → commit →
rollback → recovery logic is exercised without a live Postgres or a real
multi-container stack.

```bash
python3 -m venv .venv-parquet-processor
source .venv-parquet-processor/bin/activate
pip install -r services/parquet-processor/requirements.txt -r requirements-dev.txt
pytest services/parquet-processor/tests -v
```

Run this as its own `pytest` invocation, separate from `file-intake`'s and
`collector`'s tests, for the same reason as before: each service defines
its own top-level `app` package.

---

# Cross-service integration tests

`tests_integration/` (repo root, alongside `tests/` and `services/`) holds
tests that exercise more than one service's real code in a single process
— currently just `test_marker_pipeline.py`, proving that a "fish in the
barrel" marker value genuinely survives the entire pipeline unchanged and
ends up exact-match queryable, using each service's actual library code
rather than a mock at every hop:

```
file-intake (real CSV + .tgz generation, with markers)
  -> collector (real archive validation + extraction)
    -> parquet-processor (real row validation, transform, classification)
      -> a real Hive-partitioned Parquet file, written with PyArrow
        -> data-store's real DuckDB query engine
```

No Postgres and no HTTP server is involved anywhere in this suite — it
calls straight into each service's Python modules with real files on a
`tmp_path`, which is enough to prove the whole data path end to end.

**The cross-service import problem, and how it's solved**: every service
defines its own top-level `app` package (`app.generator`, `app.archive`,
`app.query_engine`, ...), which is fine when each runs in its own
container, but means only one of them can be `import`ed as `app` at a
time in a single test process. `_load_service_app()` in
`test_marker_pipeline.py` clears any previously loaded `app`/`app.*`
entries from `sys.modules`, repoints `sys.path` at the requested service's
directory, and only then imports the needed submodule — the caller keeps
its own local reference (e.g. `fi_generator`) which stays valid even
after a later call swaps `app` out for a different service, since Python
module objects aren't invalidated by future `sys.modules` changes, only
future `import` statements are affected by what's currently cached.

```bash
python3 -m venv .venv-integration
source .venv-integration/bin/activate
pip install -r services/file-intake/requirements.txt \
            -r services/collector/requirements.txt \
            -r services/parquet-processor/requirements.txt \
            -r services/data-store/requirements.txt \
            -r requirements-dev.txt
pytest tests_integration -v
```

---

# frontend

The Rhino Logging dashboard — a React + TypeScript + Vite single-page app.
It polls every backend container's health every 15 seconds and can start
or stop the three services that have a worker loop, directly from the UI.
It has one additional screen, [Query](#query-screen), for searching the
Parquet event dataset. It still does not query PostgreSQL directly, run
any business logic beyond formatting/validation, or implement
auth/authorisation — those remain separate, later tasks.

## Routing

Client-side routing via `react-router-dom` (`BrowserRouter` in
`main.tsx`; `App.tsx` is just a `<Routes>` shell). Two routes:

| Path | Page |
|---|---|
| `/` | `pages/HomePage.tsx` — the platform status dashboard (everything described below, up to "Query screen") |
| `/query` | `pages/QueryPage.tsx` — the event search screen |

Note: `react-router-dom` is pinned to `^7.18.2`, not the newest
patch-range npm would otherwise resolve to. `npm audit` currently flags
two disjoint advisory sets for this package: everything below `7.18.2`
(SSR/RSC XSS, DoS, and a few open-redirect issues, several of which touch
plain `<Link>`/`useNavigate` usage), and one advisory at `7.18.2` itself
("RSC Mode CSRF Bypass") with no patched release yet. `7.18.2` was chosen
deliberately: it has by far the smaller exposure, and its one remaining
advisory is specifically about React Server Components / framework
data-mode server actions — a mode this app never uses (plain client-side
`BrowserRouter`, no loaders, no actions, no RSC). Revisit this pin when a
release exists above `8.2.0`.

## Product name

The product is called **Rhino Logging**. The name is not hard-coded in
multiple places in the source — it comes from the `VITE_APP_NAME`
environment variable (`App.tsx`), with `"Rhino Logging"` as the fallback
if the variable is ever unset:

```tsx
const appName = import.meta.env.VITE_APP_NAME || DEFAULT_APP_NAME
```

## Rhino graphic

The mascot (`components/RhinoGraphic.tsx`) renders `src/assets/rhino.jpg`
as a plain `<img>`, with descriptive `alt` text standing in for the SVG
`title`/`description` pattern the project otherwise defaults to for
locally-authored graphics. This deviates from the project's usual
"original inline SVG, no external asset" approach: the image is a
pre-existing illustration the project owner supplied directly (not fetched
from the internet, not a large base64 blob — it's bundled as a normal
static asset, hashed and served as its own file by Vite, e.g.
`dist/assets/rhino-<hash>.jpg`) and confirmed as usable in this project.
See `App.test.tsx`'s `'shows an accessible rhino mascot graphic'` test for
how its accessibility is verified (`getByRole('img', { name: /rhino
logging mascot/i })`).

## Layout and visual style

A single page: `Header` (mascot + `h1` product name + tagline) above
`main`, which holds an intro paragraph and a responsive grid of five
`StatusCard`s — one per platform service. The grid
(`grid-template-columns: repeat(auto-fit, minmax(220px, 1fr))`) collapses
to a single column on narrow viewports without a media query; a small
breakpoint at 480px adjusts header/page padding for mobile. Styling is one
plain CSS file (`App.css`, no CSS Modules needed at this size) using CSS
custom properties for a neutral cream background, rounded cards with a
hairline border and a restrained shadow, and one consistent accent colour
(a warm amber, `--color-accent`) used for the card top-border accent and
the Start/Stop button outline.

## Live status and worker control

Every card polls its own service's `GET /health` every 15 seconds
(`HEALTH_POLL_INTERVAL_MS` in `src/config.ts`) via the `useService` hook
(`src/hooks/useService.ts`), and shows one of: `Checking...` (before the
first poll resolves), `Healthy` / `Unhealthy` (a resolved response), or
`Not connected` (the request itself failed — service down, wrong port,
CORS blocked, etc.).

- **File Intake, Collector, Parquet Processor** — the three services with
  an actual worker loop. Their cards also show `Worker: Running` /
  `Worker: Stopped` and have **Start**/**Stop** buttons that `POST` to
  that service's own `/start` or `/stop`. Clicking a button immediately
  re-polls that service rather than waiting for the next scheduled tick,
  so the card updates right away.
- **File Intake** additionally has a **Burst `N` files** button (`N` from
  `VITE_BURST_FILE_COUNT`, mirroring file-intake's own `BURST_FILE_COUNT`
  default of `100` — purely a label, the count actually enforced always
  comes from the backend) that `POST`s to file-intake's `/burst` — see
  [file-intake's own docs](#manual-burst-generation) for exactly what that
  does. It works regardless of whether File Intake's worker is currently
  started or stopped, and is tracked by its own `burstPending` state
  (`src/hooks/useService.ts`), independent of `actionPending` — a burst
  can take several seconds, and there's no reason Start/Stop should be
  disabled while one is still running, only a second overlapping burst
  needs preventing (the button shows "Injecting…" and disables itself
  while in flight; the backend also independently rejects a second
  concurrent burst with `409`). Like Start/Stop, a completed burst
  triggers an immediate pipeline-statistics refresh (`withStatsRefresh` in
  `HomePage.tsx`) so the "Awaiting ingestion" count visibly reflects the
  newly injected files without waiting for the next scheduled poll.
- **Data Store** — health only. It has no worker loop to pause, so no
  buttons.
- **Database** — the frontend never talks to Postgres directly (it can't;
  browsers don't speak the wire protocol, and even server-side this project
  keeps direct DB access inside each Python service's own code). This card
  is *derived* from Collector's own `/health` response, which already runs
  a live `SELECT 1` as one of its checks (`src/lib/deriveDatabaseState.ts`)
  — so there's no separate `/health` call or port for "Database" at all.

Backend side: each of the three controllable services persists its
start/stop state to a new `service_control` table in Postgres
(`service_name` primary key, `desired_state` of `running`/`stopped`,
created by [`database/init/005_create_service_control.sql`](database/init/005_create_service_control.sql))
— `POST /start` or `/stop` updates both an in-process flag (so the change
takes effect on the very next poll of that service's own loop) and that
row, so a stop made from the UI survives a container restart rather than
silently resetting to "running". `file-intake` gained its first-ever
Postgres connection purely
to support this — it has no other reason to talk to the database.

## Pipeline activity

Below the service-status grid, a second section titled "Pipeline
activity" shows five cards summarizing what the pipeline is actually
doing, sourced entirely from collector's `GET /api/pipeline/statistics`
(see collector's own [Pipeline statistics](#pipeline-statistics)
section for exactly what each number means) — the frontend never
computes these figures itself, it only formats numbers the API already
returns as plain integers.

- **Awaiting ingestion**, **Collected**, **Processing**, **Processed**,
  **Failed** — in that order, matching the pipeline's actual flow, with
  Failed visually set apart (a distinct red-tinted card) since it's not a
  step every file passes through.
- Underneath the five cards, two lifetime totals — **Total files
  processed** (`total_files_seen`) and **Total events stored**
  (`total_events_stored`) — rendered as a small `<dl>` strip, visually
  distinct from the card grid since they're a different kind of number
  (a running lifetime count, never filtered by current stage, and never
  decreasing) rather than a live snapshot of one pipeline stage.
- Polled independently of the health cards, every
  `VITE_PIPELINE_STATS_REFRESH_SECONDS` seconds (default `10`, see
  Configuration below) via `usePipelineStatistics`
  (`src/hooks/usePipelineStatistics.ts`) — the same in-flight/overlap
  guard and `AbortController`-based cleanup pattern as `useService`, so a
  slow response is never double-requested.
- A manual **Refresh** button re-triggers the same fetch on demand, and
  starting or stopping any of the three worker services (see above)
  automatically re-fetches statistics right after that action completes
  — always by asking the API again, never by guessing or incrementing
  numbers on the client. See `withStatsRefresh` in `App.tsx`.

**States**, distinguished by both wording and layout so colour is never
the only signal:

| State | Shown when | Appearance |
|---|---|---|
| Loading | No successful response yet | "Loading pipeline statistics…", no card grid |
| Empty (healthy) | A successful response where every count is genuinely `0` | Normal card grid, `0 files` / `0 B` shown like any other value — not treated as an error |
| Stale | A refresh failed, but an earlier response succeeded | Card grid still shows the **last good** data (never blanked or zeroed), plus "Statistics unavailable — showing data from …" |
| Error | The very first request fails, so there is no prior data to fall back to | "Statistics unavailable", no card grid |

**Formatting** (`src/lib/format.ts`) — the API itself always stays raw
integers and ISO 8601 timestamps; only the display layer formats:

- `formatBytes` — decimal (1000-based, i.e. KB/MB/GB, not binary
  KiB/MiB/GiB) to match how the numbers are described in this project's
  own spec; whole numbers for B/KB, one decimal place from MB up (e.g.
  `193.3 MB`, `1.9 GB`).
- `formatCount` — thousands separators (`683,241`).
- `formatAge` — `"Xh Ym"` once an hour has passed, `"Ym"` under an hour,
  computed against the browser's current time, used for Processed's
  "oldest still retained" figure.

## Query screen

`/query` (`pages/QueryPage.tsx`) searches the Parquet event dataset via
data-store's `POST /api/events/query` (see
[data-store's own docs](#event-query-engine-duckdb-over-parquet) for the
API contract and DuckDB architecture). Reached from the home page's
**Query events** button; a **← Back to home** link returns.

### Default search

On open, the form is pre-filled with the last ten minutes (see London
time below) and the query runs immediately — there is no empty page
waiting for a first manual submit. Default page size is `100`, default
sort is `date_time` descending, matching the API's own defaults.

### London local time, UTC underneath

The user always enters and sees times in **Europe/London**. This is
deliberately *forced* via `Intl.DateTimeFormat`'s `timeZone` option
throughout `lib/londonTime.ts`, rather than trusting the browser's actual
local timezone — the task only says the browser is "expected to be"
London time, and forcing it explicitly keeps behaviour identical (and
tests deterministic) regardless of what timezone a given machine, CI
runner, or Docker container actually has configured. London itself moves
between GMT (UTC+0) and BST (UTC+1) across the year;
`londonInputsToUtcIso()` resolves the correct offset from Intl's own
IANA tzdata (a guess-then-recheck pass, so it's still correct right at a
DST transition) rather than a hardcoded rule.

The frontend converts every submitted start/end into a UTC ISO 8601
string before calling the API; the API and the Parquet dataset itself
only ever see UTC. Table cells and the event details view show London
local time; the details view additionally shows the original UTC
timestamp, since that's what's actually stored.

### Date range rules

Both a start and end date/time are mandatory. `start` must be earlier
than `end`, and the range cannot exceed 31 days
(`EVENT_QUERY_MAX_RANGE_DAYS`, mirrored client-side as `MAX_RANGE_DAYS` in
`hooks/useEventQuery.ts`). The frontend checks this immediately, before
even calling the API, purely for fast feedback — the API independently
re-validates every one of these rules regardless of what the frontend
sent; the frontend check is not the security boundary.

### Filters

Optional exact-match filters for all fifteen fields the API supports (see
its own docs for the full list and labels). All populated filters combine
with `AND`; blanks are never sent. `db_user_name` ("Database user") is
the engineer-identity filter for this version — deliberately not combined
with `os_user`/`uid_chain` into one search box; those stay independently
filterable. **SQL verb** is a `<select>` of the suggested verbs
(`SELECT`, `INSERT`, `DELETE`, …) rather than free text, one value at a
time.

The six most commonly used filters — Database user, Server host name,
Server IP, Database name, SQL verb, Object name — sit directly on the
form. The remaining nine are under a collapsed native `<details>`
labelled **More filters**, so the form doesn't default to visually
overwhelming.

**Search** applies the current form values (including any filter edits)
and resets to page 1. **Reset** clears every filter, restores the
ten-minute default range, resets sort/page size to their defaults, resets
to page 1, and re-runs — mirroring the screen's initial state exactly.

### Suggested searches ("fish in the barrel")

Below the form, `components/query/SuggestedSearches.tsx` gives one-click
access to the [demonstration markers](#fish-in-the-barrel-demonstration-markers)
file-intake plants into ~2% of generated rows, so a user (or a demo) can
reliably pull up a known event instead of hunting through realistic-but-
arbitrary synthetic data. Four groups, expanded by default: **Fish
people** (the ten `db_user_name` values), **Dog servers** (the ten
`server_host_name` values), **Knight databases** (the fifteen curated
`database_name` values — see file-intake's own docs for why this list is
explicitly *curated*, not a claim to Arthurian completeness), and **Other
markers** (the fixed `1.1.1.1` server IP, `2.2.2.2` client IP, and
`BIG BAD ACTION` SQL verb).

Each suggestion is a real `<button>` chip (`aria-pressed` reflects whether
its value is the field's current value; visible `:focus-visible` outline;
wraps responsively). Selecting one calls the same `useEventQuery` hook
every other action on this screen uses — there is no separate query path
for suggestions, they go through the identical `POST /api/events/query`
call as a manual Search:

1. sets *only* that one filter field, replacing any previous value already
   in it;
2. leaves every other populated filter untouched, so results combine with
   `AND` exactly like a manual multi-filter search — e.g. selecting
   **salmon** after already typing `server-beagle` into Server host name
   searches for both together, and because a marker row usually only
   carries one or two marker fields, a combined search like that can
   legitimately return zero rows;
3. leaves the current date/time range untouched;
4. resets to page 1;
5. runs immediately.

A note under the chips — "Suggestions search within the currently
selected time range. Increase the range if no matching event is found." —
exists because the default range is only the last ten minutes, and
markers appear probabilistically; the screen never silently widens the
range on the user's behalf.

**Clear filters**, next to that note, resets every optional filter to
blank (but leaves the date range exactly as it is) and re-runs from page
1 — the fast way to back out of a suggestion (or several) without losing
the time window you were looking at.

### Pagination and sorting

Server-side pagination; page size is one of `50/100/250/500` (default
`100`), enforced by the same allow-list the API enforces. Changing the
date range, a filter, the sort column, or the page size always resets to
page 1 — only clicking a pagination control changes `page` without
resetting anything else. Sorting is entirely backend-driven: clicking a
sortable column header re-issues the query with that `sort.field`/
`sort.direction`; nothing is ever re-sorted client-side against a partial
page. Only the seven columns the API allows
(`date_time`, `server_host_name`, `client_host_name`, `database_name`,
`db_user_name`, `sql_verb`, `object_name`) render as clickable headers —
the rest are plain, unsortable `<th>`s.

Pagination-changing actions (page/page-size/sort) replay the **last
successfully issued** request with just that one field overridden — never
the live form fields, which may hold filter/date edits the user hasn't
pressed Search on yet. Only Search and Reset read the live form fields.

### Results table

A wide, Excel-like table (`components/query/ResultsTable.tsx`): sticky
header row, horizontal scroll, compact row density, alternating row
backgrounds, a resizable-column drag handle on every header (plain mouse
event tracking against `<colgroup>` widths — no extra dependency), and
accessible semantics (`<table>`/`<th scope="col">`, `aria-sort` on sorted
headers). Default visible columns:
`date_time`, `server_host_name`, `server_ip`, `client_host_name`,
`client_ip`, `database_name`, `db_user_name`, `os_user`, `sql_verb`,
`object_name`, `full_sql`. A **Columns** control
(`components/query/ColumnsControl.tsx`) shows/hides any of the sixteen
original fields, including default ones — hiding a column is purely a
display-layer filter; every row returned by the API always keeps every
field, so nothing is ever discarded or needs re-fetching when a column is
toggled back on.

`full_sql` is shown as a shortened preview (`lib/format.ts`'s
`truncateText`, 80 characters) so one very long statement can't blow out
a row's height; the complete value is always in the row data and the
event details view.

Selecting a row (click, or `Enter`/`Space` while it's focused — every row
is a keyboard-reachable `role="button"`) opens
`components/query/EventDetailsPanel.tsx`: every original field, the
complete untruncated SQL in a monospaced `<pre><code>` block, the
timestamp in both London and UTC, and any lineage fields the API
returned. It's a real `role="dialog"`/`aria-modal="true"`, dismissible via
its close button, `Escape`, or (implicitly) by never trapping focus
outside itself; opening it never issues another backend request, since
every field it shows was already present in the row the table already
had. Focus moves to the dialog on open and returns to the previously
focused element on close.

### Query summary, loading, and errors

Above the table, `components/query/QuerySummary.tsx` shows the matching
count, the queried range in London time, the current page, and how long
the query took — e.g. "2,847 matching events / 4 August 2026, 16:40 to
16:50 / Page 1 of 29 / Query completed in 184 ms". A manual **Refresh**
re-runs the exact query currently shown.

Unlike pipeline statistics, results **never** auto-refresh on an
interval — they only change when the user presses Search, Reset,
Refresh, changes page, page size, or sort. While any of those is in
flight, Search/Reset/pagination controls disable and a second identical
request is never issued (the hook no-ops if one is already in flight,
mirroring `usePipelineStatistics`'s overlap guard). The previous results
stay visible and usable while a new query runs; if that new query fails,
the *old* results remain on screen with a distinct "showing results from
the previous query" warning rather than being blanked or silently
replaced with something that doesn't match the new filters.

Distinguished error states, all rendered without ever showing a raw
stack trace or SQL: a client-side validation message (invalid range, no
API call made at all), a `400` from the API (server-side validation), a
`504` (query timeout — "please narrow the date range or filters"), a
network failure (backend unavailable), and any other non-2xx response
(generic "unexpected server error"). An empty result set (`total_matching_rows: 0`) is rendered as a clear, distinct "No events match this
query" message — never confused with an error.

### Running the tests

```bash
cd services/frontend
docker run --rm -v "$(pwd)":/app -w /app node:22-slim npm run test
```

Query-screen-specific files: `lib/londonTime.test.ts` (BST/GMT-aware
conversion, including a midnight-crossing default range),
`lib/eventsQuery.test.ts` (filter trimming/blank-dropping, and every
HTTP-status-to-error-kind mapping), and `hooks/useEventQuery.test.ts` (the
hook is the natural integration point for request building) covering the
initial auto-query, AND filter combination, blank-filter omission,
Search/Reset page-reset behaviour, sort toggling,
validation/timeout/network error states, no auto-refresh, manual refresh,
and overlapping-request prevention.
Component-level tests: `QueryForm`, `ResultsTable` (loading/empty/error/
stale states, truncation, keyboard row selection, sortable-vs-plain
headers), `ColumnsControl`, `PaginationControls`, `EventDetailsPanel`
(dialog semantics, Escape/close, all fields, London+UTC), `QuerySummary`,
and `SuggestedSearches` (every marker list rendered in full, each chip
calling `applySuggestion` with the right field/value, `aria-pressed`
reflecting the current filter, keyboard focusability, `Clear filters`).
`useEventQuery.test.ts` also covers `applySuggestion`/`clearFilters`
directly: exact field replacement, other filters retained (AND
combination), date range untouched, page reset to 1.
`pages/QueryPage.test.tsx` and `App.test.tsx` cover the screen wired
together end-to-end, including routing from the home page and clicking a
real suggestion chip through to a re-issued request.

## Accessibility

- Exactly one `h1` (the product name); `h2` for "Platform overview"; `h3`
  per status card name — a real heading hierarchy, not styled `div`s.
- The mascot has an accessible name via `alt` text (see above).
- `header`, `main`, `section` are real semantic landmarks.
- Start/Stop are native `<button>` elements, keyboard-reachable and
  operable by default, with a visible `:focus-visible` outline and
  `disabled` (not just visually dimmed) while an action is in flight or
  already in that state.
- Status colour (`data-tone` on the status text) is never the only signal
  — the word itself (`Healthy` / `Unhealthy` / `Not connected` /
  `Checking...`) always carries the meaning too.
- Verified at narrow widths via the CSS grid's natural single-column
  collapse (see Layout, above).

## Configuration

| Variable                    | Default          | Description                                      |
|--------------------------------|--------------------|-----------------------------------------------------|
| `FRONTEND_PORT`              | `5173`             | Host port the Vite dev server is published on       |
| `VITE_APP_NAME`              | `Rhino Logging`    | Product name shown in the header (fallback applies if unset) |
| `VITE_FILE_INTAKE_PORT`      | `8081`             | Port the browser polls for file-intake's health/control |
| `VITE_COLLECTOR_PORT`        | `8082`             | Port the browser polls for collector's health/control |
| `VITE_PARQUET_PROCESSOR_PORT`| `8083`             | Port the browser polls for parquet-processor's health/control |
| `VITE_DATA_STORE_PORT`       | `8084`             | Port the browser polls for data-store's health       |
| `VITE_PIPELINE_STATS_REFRESH_SECONDS` | `10`      | Seconds between polls of collector's `/api/pipeline/statistics` |
| `VITE_BURST_FILE_COUNT`      | `100`              | Display-only label for the File Intake burst button — mirror file-intake's own `BURST_FILE_COUNT` if you change it |

The Vite dev server binds `0.0.0.0` (`vite --host 0.0.0.0`, also set in
`vite.config.ts`) so it's reachable from outside the container, and does
not `depends_on` any other service — the page always renders even if every
backend service is down; individual cards just show `Not connected`.

Each backend service's health/control port is requested from
`window.location.hostname` at the port above (`buildServiceBaseUrl` in
`src/lib/api.ts`), not a hardcoded `localhost` — so the dashboard still
works if it's opened via something other than `localhost` (e.g. a LAN IP).
Every backend service responds with permissive CORS
(`Access-Control-Allow-Origin: *`) specifically so the browser can call
them directly from the page served on a different port.

## Health check

```yaml
healthcheck:
  test: ["CMD", "node", "-e", "fetch('http://localhost:5173').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"]
```

Uses Node's built-in `fetch` (no `curl`/`wget` dependency added to the
image) to confirm the dev server returns a successful response from inside
the container itself.

## Watching logs

```bash
docker compose logs -f frontend
```

## Running the tests

Tests use Vitest + React Testing Library, split across:

- `src/App.test.tsx` — render success, the `Rhino Logging` `h1`, the
  supporting description, the accessible mascot graphic, all five service
  cards present, live `Healthy` status once polling resolves (and
  `Not connected` for every card when every service is unreachable), only
  the three controllable services show Start/Stop, the Database card is
  derived from collector's own check, the `VITE_APP_NAME` fallback
  (and override) behaviour, and that a Stop click `POST`s to the right
  service's `/stop`.
- `src/hooks/useService.test.ts` — polls on mount, polls again after
  `HEALTH_POLL_INTERVAL_MS` elapses (fake timers), reports `error` on a
  failed request, and `start()` posts then immediately re-polls.
- `src/components/StatusCard.test.tsx` — each status/tone rendering,
  buttons present only when `controllable`, both buttons disabled while
  `actionPending`.
- `src/lib/api.test.ts` and `src/lib/deriveDatabaseState.test.ts` — the
  fetch wrapper's 200/503/error handling and the Database-from-collector
  derivation logic in isolation.
- `src/lib/format.test.ts` — `formatBytes`/`formatCount`/`formatAge`
  edge cases (zero/negative, unit boundaries, sub-hour vs. hour-plus
  ages).
- `src/hooks/usePipelineStatistics.test.ts` — loads on mount, refreshes
  on the configured interval (fake timers), skips overlapping requests,
  retains stale data and flips to `error` on a failed refresh, and clears
  its interval on unmount.
- `src/components/PipelineStatsSection.test.tsx` — loading/empty/stale/
  error states, all five cards with correctly formatted values, and the
  manual Refresh button calling `refresh()`.
- `src/App.test.tsx` also covers: the Pipeline activity section and its
  cards render, and a worker-control action triggers an extra statistics
  fetch afterward.

Run everything inside a container — no local Node install required:

```bash
cd services/frontend
docker run --rm -v "$(pwd)":/app -w /app node:22-slim npm install
docker run --rm -v "$(pwd)":/app -w /app node:22-slim npm run test
docker run --rm -v "$(pwd)":/app -w /app node:22-slim npm run build
```

Or, if you have Node 22+ installed locally:

```bash
cd services/frontend
npm install
npm run test
npm run build
```

`npm run build` runs `tsc` (type-check, no emit) followed by `vite build`
— both must succeed with zero errors.
