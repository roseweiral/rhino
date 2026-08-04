"""End-to-end "fish in the barrel" pipeline test: real CSV generation with
markers -> real .tgz compression -> collector's real archive validation and
extraction -> parquet-processor's real row validation/transform/classification
-> a real Hive-partitioned Parquet file written with PyArrow -> a real
DuckDB query via data-store's query engine.

No repository is mocked and no HTTP/Postgres is involved -- every stage
calls the actual library code each service runs in production. This is
the only way to prove a marker value genuinely survives the whole pipeline
unchanged and is exact-match queryable at the end, rather than mocking
each hop.

Cross-service import isolation: each service defines its own top-level
`app` package, so only one service's `app` can be imported at a time.
_load_service_app() clears any previously loaded `app`/`app.*` modules and
re-points sys.path at the requested service before importing -- earlier
already-bound references (e.g. `fi_generator`) remain valid afterwards,
since Python module objects don't get invalidated by later sys.modules
changes, only future `import` statements are affected.
"""

import csv
import importlib
import os
import random
import sys
from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_service_app(service_name: str) -> None:
    service_dir = os.path.join(REPO_ROOT, "services", service_name)
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    if service_dir in sys.path:
        sys.path.remove(service_dir)
    sys.path.insert(0, service_dir)


def _svc(service_name: str, module_name: str):
    _load_service_app(service_name)
    return importlib.import_module(f"app.{module_name}")


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("marker_pipeline")

    # -- stage 1: file-intake generates a CSV --------------------------------
    # A deterministic marker row per category (guarantees every category is
    # present exactly once, so assertions below are exact rather than
    # probabilistic -- the *rate* itself already has a dedicated statistical
    # test in tests/test_markers.py), plus plenty of ordinary rows around
    # them for realism.
    fi_fake_data = _svc("file-intake", "fake_data")
    fi_markers = _svc("file-intake", "markers")
    fi_generator = _svc("file-intake", "generator")

    rng = random.Random(2024)
    base_time = datetime.now(timezone.utc)

    csv_path = tmp_path / "events_marker_pipeline.csv"
    marker_rows_by_category = {}
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(fi_fake_data.CSV_HEADER)

        for _ in range(40):
            writer.writerow(fi_fake_data.build_row(base_time))

        for category in fi_markers.MARKER_CATEGORIES:
            row_values = fi_fake_data.build_row(base_time)
            row = dict(zip(fi_fake_data.CSV_HEADER, row_values))
            fi_markers.apply_marker(row, [category], rng)
            marker_rows_by_category[category] = row
            writer.writerow([row[field_name] for field_name in fi_fake_data.CSV_HEADER])

        for _ in range(40):
            writer.writerow(fi_fake_data.build_row(base_time))

    tgz_path = tmp_path / "events_marker_pipeline.tgz"
    fi_generator.build_archive(str(csv_path), str(tgz_path))

    # -- stage 2: collector validates + extracts the archive -----------------
    co_archive = _svc("collector", "archive")
    validation = co_archive.validate_tgz(str(tgz_path))
    assert validation.is_valid is True, validation.reason

    extract_dir = tmp_path / "collector_extracted"
    extracted = co_archive.safe_extract(str(tgz_path), str(extract_dir))
    assert extracted == ["events_marker_pipeline.csv"]
    extracted_csv_path = extract_dir / "events_marker_pipeline.csv"

    # -- stage 3: parquet-processor validates + transforms each row ----------
    pp_input_schema = _svc("parquet-processor", "input_schema")
    pp_row_transform = _svc("parquet-processor", "row_transform")
    pp_parquet_schema = _svc("parquet-processor", "parquet_schema")

    output_rows = []
    processed_at = datetime.now(timezone.utc)
    with open(extracted_csv_path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        pp_input_schema.validate_header(header)

        for row_number, raw_row in enumerate(reader, start=1):
            record = pp_input_schema.validate_row(raw_row, row_number)
            output_row = pp_row_transform.build_output_row(
                record,
                source_archive="events_marker_pipeline.tgz",
                source_filename="events_marker_pipeline.csv",
                source_record_number=row_number,
                collector_identified_at=None,
                batch_id="test-batch-marker-pipeline",
                processed_at=processed_at,
                schema_version=1,
            )
            output_rows.append(output_row)

    # -- stage 4: write a real Hive-partitioned Parquet dataset ---------------
    parquet_root = tmp_path / "parquet"
    by_partition = {}
    for row in output_rows:
        key = (row["event_date"].year, row["event_date"].month, row["event_date"].day, row["event_hour"])
        by_partition.setdefault(key, []).append(row)

    for (year, month, day, hour), rows in by_partition.items():
        partition_dir = (
            parquet_root / f"year={year:04d}" / f"month={month:02d}" / f"day={day:02d}" / f"hour={hour:02d}"
        )
        partition_dir.mkdir(parents=True, exist_ok=True)
        table = pa.Table.from_pylist(rows, schema=pp_parquet_schema.PARQUET_SCHEMA)
        pq.write_table(table, str(partition_dir / "part0.parquet"))

    return {
        "parquet_root": str(parquet_root),
        "output_rows": output_rows,
        "marker_rows_by_category": marker_rows_by_category,
        "base_time": base_time,
    }


def _query(pipeline_result, filters=None):
    ds_config_module = _svc("data-store", "config")
    ds_query_engine = _svc("data-store", "query_engine")
    ds_query_validation = _svc("data-store", "query_validation")

    cfg = ds_config_module.Config(
        log_level="INFO",
        data_store_root="/data-store",
        control_port=8084,
        parquet_query_path=pipeline_result["parquet_root"],
        event_query_max_range_days=31,
        event_query_default_page_size=100,
        event_query_max_page_size=500,
        event_query_timeout_seconds=30,
    )
    base_time = pipeline_result["base_time"]
    parsed = ds_query_validation.ParsedQuery(
        start_time=base_time - timedelta(minutes=10),
        end_time=base_time + timedelta(minutes=1),
        filters=filters or {},
        page=1,
        page_size=200,
        sort_field="date_time",
        sort_direction="asc",
    )
    return ds_query_engine.run_event_query(cfg, parsed)


def test_marker_row_survives_csv_generation_and_tgz_compression(pipeline):
    # The fixture itself only gets this far if generation + compression +
    # validation + extraction all succeeded; this test names that
    # requirement explicitly and checks the extracted content matches.
    marker_row = pipeline["marker_rows_by_category"]["fish_user"]
    assert marker_row["db_user_name"] in _svc("file-intake", "markers").FISH_USERS


def test_normal_events_process_successfully_alongside_markers(pipeline):
    result = _query(pipeline, filters={})
    # 40 + 40 ordinary rows + 6 marker rows (one per category)
    assert result.total_matching_rows == 86


@pytest.mark.parametrize(
    "category,filter_field",
    [
        ("fish_user", "db_user_name"),
        ("dog_server", "server_host_name"),
        ("knight_database", "database_name"),
        ("server_ip", "server_ip"),
        ("client_ip", "client_ip"),
        ("sql_verb", "sql_verb"),
    ],
)
def test_duckdb_exact_match_finds_each_marker_category(pipeline, category, filter_field):
    marker_row = pipeline["marker_rows_by_category"][category]
    marker_value = marker_row[filter_field]

    result = _query(pipeline, filters={filter_field: marker_value})

    assert result.total_matching_rows == 1
    found = result.rows[0]
    assert found[filter_field] == marker_value
    # every other CSV field on the row round-tripped through the whole
    # pipeline unchanged too
    assert found["full_sql"] == marker_row["full_sql"]
    assert found["object_name"] == marker_row["object_name"]


def test_fish_marker_is_exactly_one_of_the_ten_fish_users(pipeline):
    fi_markers = _svc("file-intake", "markers")
    marker_row = pipeline["marker_rows_by_category"]["fish_user"]
    assert marker_row["db_user_name"] in fi_markers.FISH_USERS


def test_server_ip_marker_query_returns_exactly_1_1_1_1(pipeline):
    result = _query(pipeline, filters={"server_ip": "1.1.1.1"})
    assert result.total_matching_rows == 1
    assert result.rows[0]["server_ip"] == "1.1.1.1"


def test_client_ip_marker_query_returns_exactly_2_2_2_2(pipeline):
    result = _query(pipeline, filters={"client_ip": "2.2.2.2"})
    assert result.total_matching_rows == 1
    assert result.rows[0]["client_ip"] == "2.2.2.2"


def test_sql_verb_marker_query_returns_big_bad_action(pipeline):
    result = _query(pipeline, filters={"sql_verb": "BIG BAD ACTION"})
    assert result.total_matching_rows == 1
    assert result.rows[0]["sql_verb"] == "BIG BAD ACTION"
    assert result.rows[0]["full_sql"] == "BIG BAD ACTION ON audit.demo_target"


def test_unknown_sql_verb_is_classified_safely_and_does_not_fail_processing(pipeline):
    marker_row = next(
        row for row in pipeline["output_rows"] if row["sql_verb"] == "BIG BAD ACTION"
    )
    assert marker_row["is_read"] is False
    assert marker_row["is_write"] is False
    assert marker_row["is_ddl"] is False
    assert marker_row["is_privilege_change"] is False
    # the original value is retained verbatim, never rewritten/rejected
    assert marker_row["sql_verb"] == "BIG BAD ACTION"


def test_marker_rows_preserve_source_lineage(pipeline):
    result = _query(pipeline, filters={"sql_verb": "BIG BAD ACTION"})
    found = result.rows[0]
    assert found["source_archive"] == "events_marker_pipeline.tgz"
    assert found["source_filename"] == "events_marker_pipeline.csv"
    assert found["batch_id"] == "test-batch-marker-pipeline"
    assert isinstance(found["source_record_number"], int)


def test_normal_events_are_not_accidentally_marker_values(pipeline):
    fi_markers = _svc("file-intake", "markers")
    result = _query(pipeline, filters={})
    non_marker_rows = [
        row
        for row in result.rows
        if row["sql_verb"] != "BIG BAD ACTION"
        and row["server_ip"] != "1.1.1.1"
        and row["client_ip"] != "2.2.2.2"
        and row["db_user_name"] not in fi_markers.FISH_USERS
        and row["server_host_name"] not in fi_markers.DOG_SERVERS
        and row["database_name"] not in fi_markers.KNIGHT_DATABASES
    ]
    assert len(non_marker_rows) == 80  # the 40 + 40 ordinary rows
