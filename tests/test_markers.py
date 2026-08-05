import csv
import random

import pytest

from app import config as config_module
from app import fake_data
from app import generator
from app import markers


def make_config(tmp_path, **overrides):
    working = tmp_path / "generator-working"
    landing = tmp_path / "landing"
    archive = tmp_path / "archive"
    logs = tmp_path / "logs"
    for directory in (working, landing, archive, logs):
        directory.mkdir(exist_ok=True)

    defaults = dict(
        log_level="INFO",
        data_root=str(tmp_path),
        generator_working_directory=str(working),
        landing_directory=str(landing),
        archive_directory=str(archive),
        logs_directory=str(logs),
        generation_interval_seconds=60,
        min_files_per_interval=1,
        max_files_per_interval=1,
        min_rows_per_file=0,
        max_rows_per_file=10000,
        marker_event_percentage=2,
        marker_min_fields_per_event=1,
        marker_max_fields_per_event=2,
        burst_file_count=100,
        control_port=8081,
        postgres_db="db",
        postgres_user="user",
        postgres_password="pw",
        postgres_host="host",
        postgres_port=5432,
        db_connect_retry_interval_seconds=5,
    )
    defaults.update(overrides)
    return config_module.Config(**defaults)


def read_csv_rows(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.reader(fh))


# -- configuration -------------------------------------------------------------------


def test_marker_percentage_defaults_to_2_percent():
    cfg = config_module.from_env({})
    assert cfg.marker_event_percentage == 2
    assert cfg.marker_min_fields_per_event == 1
    assert cfg.marker_max_fields_per_event == 2


def test_marker_percentage_is_configurable():
    cfg = config_module.from_env(
        {
            "MARKER_EVENT_PERCENTAGE": "10",
            "MARKER_MIN_FIELDS_PER_EVENT": "2",
            "MARKER_MAX_FIELDS_PER_EVENT": "2",
        }
    )
    assert cfg.marker_event_percentage == 10
    assert cfg.marker_min_fields_per_event == 2
    assert cfg.marker_max_fields_per_event == 2


# -- centrally defined, stable marker lists -------------------------------------------


def test_marker_lists_are_stable_and_centrally_defined():
    assert markers.FISH_USERS == (
        "cod", "haddock", "salmon", "trout", "tuna",
        "mackerel", "sardine", "halibut", "marlin", "swordfish",
    )
    assert markers.DOG_SERVERS == (
        "server-beagle", "server-boxer", "server-collie", "server-dachshund",
        "server-greyhound", "server-husky", "server-labrador", "server-poodle",
        "server-spaniel", "server-terrier",
    )
    assert len(markers.KNIGHT_DATABASES) == 15
    assert "arthur" in markers.KNIGHT_DATABASES
    assert "lancelot" in markers.KNIGHT_DATABASES
    assert all(name == name.lower() for name in markers.KNIGHT_DATABASES)
    assert markers.SERVER_IP_MARKER == "1.1.1.1"
    assert markers.CLIENT_IP_MARKER == "2.2.2.2"
    assert markers.SQL_VERB_MARKER == "BIG BAD ACTION"
    assert set(markers.MARKER_CATEGORIES) == {
        "fish_user", "dog_server", "knight_database", "server_ip", "client_ip", "sql_verb",
    }


# -- deterministic selection (forceable via an injected RNG) --------------------------


def test_is_marker_row_is_deterministic_given_a_seeded_rng():
    always_marker = random.Random()
    always_marker.random = lambda: 0.0  # forces a marker row regardless of percentage
    assert markers.is_marker_row(always_marker, percentage=2) is True

    never_marker = random.Random()
    never_marker.random = lambda: 0.999999
    assert markers.is_marker_row(never_marker, percentage=2) is False


def test_choose_marker_categories_respects_min_and_max_field_count():
    rng = random.Random(42)
    for _ in range(200):
        categories = markers.choose_marker_categories(rng, min_fields=1, max_fields=2)
        assert 1 <= len(categories) <= 2


def test_choose_marker_categories_never_repeats_a_category():
    rng = random.Random(7)
    for _ in range(200):
        categories = markers.choose_marker_categories(rng, min_fields=2, max_fields=2)
        assert len(categories) == len(set(categories))


def test_forcing_exactly_one_marker_field():
    rng = random.Random(1)
    categories = markers.choose_marker_categories(rng, min_fields=1, max_fields=1)
    assert len(categories) == 1


def test_forcing_exactly_two_marker_fields():
    rng = random.Random(1)
    categories = markers.choose_marker_categories(rng, min_fields=2, max_fields=2)
    assert len(categories) == 2


# -- category -> field/value mapping ---------------------------------------------------


def test_fish_marker_populates_db_user_name():
    row = {"db_user_name": "app_customer", "server_host_name": "db-server-001"}
    markers.apply_marker(row, ["fish_user"], random.Random(0))
    assert row["db_user_name"] in markers.FISH_USERS
    assert row["server_host_name"] == "db-server-001"  # untouched


def test_dog_marker_populates_server_host_name():
    row = {"server_host_name": "db-server-001", "database_name": "customer_db"}
    markers.apply_marker(row, ["dog_server"], random.Random(0))
    assert row["server_host_name"] in markers.DOG_SERVERS
    assert row["database_name"] == "customer_db"  # untouched


def test_knight_marker_populates_database_name():
    row = {"database_name": "customer_db"}
    markers.apply_marker(row, ["knight_database"], random.Random(0))
    assert row["database_name"] in markers.KNIGHT_DATABASES


def test_server_ip_marker_is_exactly_1_1_1_1():
    row = {"server_ip": "10.0.0.1"}
    markers.apply_marker(row, ["server_ip"], random.Random(0))
    assert row["server_ip"] == "1.1.1.1"


def test_client_ip_marker_is_exactly_2_2_2_2():
    row = {"client_ip": "10.0.0.2"}
    markers.apply_marker(row, ["client_ip"], random.Random(0))
    assert row["client_ip"] == "2.2.2.2"


def test_server_ip_and_client_ip_markers_are_independent():
    row = {"server_ip": "10.0.0.1", "client_ip": "10.0.0.2"}
    markers.apply_marker(row, ["server_ip"], random.Random(0))
    assert row["server_ip"] == "1.1.1.1"
    assert row["client_ip"] == "10.0.0.2"  # not automatically set


def test_sql_verb_marker_is_exactly_big_bad_action():
    row = {"sql_verb": "SELECT", "object_name": "public.customers", "full_sql": "SELECT 1"}
    markers.apply_marker(row, ["sql_verb"], random.Random(0))
    assert row["sql_verb"] == "BIG BAD ACTION"
    assert row["object_name"] == markers.SQL_VERB_MARKER_OBJECT_NAME
    assert row["full_sql"] == "BIG BAD ACTION ON audit.demo_target"


def test_two_marker_categories_only_touch_their_own_fields():
    row = {
        "server_host_name": "db-server-001",
        "database_name": "customer_db",
        "db_user_name": "app_customer",
        "server_ip": "10.0.0.1",
    }
    markers.apply_marker(row, ["dog_server", "knight_database"], random.Random(0))
    assert row["server_host_name"] in markers.DOG_SERVERS
    assert row["database_name"] in markers.KNIGHT_DATABASES
    assert row["db_user_name"] == "app_customer"  # untouched
    assert row["server_ip"] == "10.0.0.1"  # untouched, e.g. beagle host need not be 1.1.1.1


# -- end-to-end generation: normal rows unaffected, marker rows correctly shaped ------


def test_normal_rows_unchanged_when_not_selected_as_markers(tmp_path):
    cfg = make_config(tmp_path, marker_event_percentage=0)
    csv_path = tmp_path / "normal.csv"
    stats = generator.generate_csv(str(csv_path), 200, cfg, rng=random.Random(1))

    assert stats.marker_rows == 0
    rows = read_csv_rows(csv_path)[1:]
    for row in rows:
        record = dict(zip(fake_data.CSV_HEADER, row))
        assert record["db_user_name"] not in markers.FISH_USERS
        assert record["server_host_name"] not in markers.DOG_SERVERS
        assert record["database_name"] not in markers.KNIGHT_DATABASES
        assert record["server_ip"] != markers.SERVER_IP_MARKER
        assert record["client_ip"] != markers.CLIENT_IP_MARKER
        assert record["sql_verb"] != markers.SQL_VERB_MARKER


def test_all_rows_marked_when_percentage_is_100(tmp_path):
    cfg = make_config(tmp_path, marker_event_percentage=100)
    csv_path = tmp_path / "all_markers.csv"
    stats = generator.generate_csv(str(csv_path), 50, cfg, rng=random.Random(2))

    assert stats.marker_rows == 50


def test_marker_rows_have_one_or_two_marker_fields_and_valid_other_fields(tmp_path):
    cfg = make_config(tmp_path, marker_event_percentage=100, marker_min_fields_per_event=1, marker_max_fields_per_event=2)
    csv_path = tmp_path / "markers.csv"
    generator.generate_csv(str(csv_path), 300, cfg, rng=random.Random(3))

    rows = read_csv_rows(csv_path)[1:]
    marker_field_names = {"db_user_name", "server_host_name", "database_name", "server_ip", "client_ip", "sql_verb"}
    for row in rows:
        record = dict(zip(fake_data.CSV_HEADER, row))
        marked_fields = 0
        if record["db_user_name"] in markers.FISH_USERS:
            marked_fields += 1
        if record["server_host_name"] in markers.DOG_SERVERS:
            marked_fields += 1
        if record["database_name"] in markers.KNIGHT_DATABASES:
            marked_fields += 1
        if record["server_ip"] == markers.SERVER_IP_MARKER:
            marked_fields += 1
        if record["client_ip"] == markers.CLIENT_IP_MARKER:
            marked_fields += 1
        if record["sql_verb"] == markers.SQL_VERB_MARKER:
            marked_fields += 1
        assert 1 <= marked_fields <= 2

        # every other field must still be non-empty / realistic, never blanked out
        for field_name in fake_data.CSV_HEADER:
            if field_name in marker_field_names:
                continue
            assert record[field_name] != ""


def test_csv_quoting_still_works_for_marker_sql_text(tmp_path):
    cfg = make_config(tmp_path, marker_event_percentage=100, marker_min_fields_per_event=1, marker_max_fields_per_event=1)
    csv_path = tmp_path / "quoting.csv"
    generator.generate_csv(str(csv_path), 20, cfg, rng=random.Random(9))

    rows = read_csv_rows(csv_path)[1:]
    verb_markers = [dict(zip(fake_data.CSV_HEADER, row)) for row in rows]
    verb_markers = [r for r in verb_markers if r["sql_verb"] == markers.SQL_VERB_MARKER]
    assert len(verb_markers) > 0
    for record in verb_markers:
        assert record["full_sql"] == "BIG BAD ACTION ON audit.demo_target"


def test_zero_row_file_works_normally_with_high_marker_percentage(tmp_path):
    cfg = make_config(tmp_path, marker_event_percentage=100)
    csv_path = tmp_path / "empty.csv"
    stats = generator.generate_csv(str(csv_path), 0, cfg, rng=random.Random(4))

    assert stats.marker_rows == 0
    assert read_csv_rows(csv_path) == [fake_data.CSV_HEADER]


def test_small_files_are_not_required_to_contain_a_marker(tmp_path):
    # At the default 2% rate, a 1-row file legitimately contains zero
    # markers most of the time -- across many seeds, at least one produces
    # no marker at all (i.e. it's never *forced*).
    saw_a_file_with_no_markers = False
    for seed in range(50):
        cfg = make_config(tmp_path, marker_event_percentage=2)
        csv_path = tmp_path / f"small_{seed}.csv"
        stats = generator.generate_csv(str(csv_path), 1, cfg, rng=random.Random(seed))
        if stats.marker_rows == 0:
            saw_a_file_with_no_markers = True
            break
    assert saw_a_file_with_no_markers


def test_file_level_marker_summary_counts_are_correct(tmp_path):
    cfg = make_config(tmp_path, marker_event_percentage=100, marker_min_fields_per_event=2, marker_max_fields_per_event=2)
    csv_path = tmp_path / "summary.csv"
    stats = generator.generate_csv(str(csv_path), 500, cfg, rng=random.Random(5))

    assert stats.marker_rows == 500
    fields = stats.as_log_fields(total_rows=500)
    assert fields["marker_rows"] == 500
    assert fields["marker_percentage"] == 100.0
    category_total = (
        fields["fish_user_markers"]
        + fields["dog_server_markers"]
        + fields["knight_database_markers"]
        + fields["server_ip_markers"]
        + fields["client_ip_markers"]
        + fields["sql_verb_markers"]
    )
    # every row has exactly 2 marker fields here, so counts sum to 2x rows
    assert category_total == 1000


def test_marker_percentage_calculation_handles_zero_rows():
    stats = markers.MarkerStats()
    assert stats.marker_percentage(total_rows=0) == 0.0


# -- statistical test: observed rate close to the configured percentage, fixed seed --


def test_observed_marker_rate_is_close_to_configured_percentage(tmp_path):
    cfg = make_config(tmp_path, marker_event_percentage=2)
    csv_path = tmp_path / "stats.csv"
    total_rows = 20000
    stats = generator.generate_csv(str(csv_path), total_rows, cfg, rng=random.Random(12345))

    observed_percentage = stats.marker_percentage(total_rows)
    # Binomial std dev at p=0.02, n=20000 is ~0.099pp -- an 0.5 percentage
    # point tolerance is roughly 5 standard deviations, generous enough to
    # never flake while still catching a badly broken probability.
    assert abs(observed_percentage - 2.0) < 0.5
