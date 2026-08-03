import os

from app import main as main_module


def test_ensure_directories_creates_all_three(tmp_path):
    working, parquet, failed = main_module.ensure_directories(str(tmp_path))
    assert os.path.isdir(working)
    assert os.path.isdir(parquet)
    assert os.path.isdir(failed)
    assert working.endswith("working")
    assert parquet.endswith("parquet")
    assert failed.endswith("failed")


def test_is_writable_true_for_writable_directory(tmp_path):
    assert main_module.is_writable(str(tmp_path)) is True


def test_is_writable_false_for_missing_directory(tmp_path):
    missing = tmp_path / "does-not-exist"
    assert main_module.is_writable(str(missing)) is False


def test_validate_writable_leaves_no_probe_files_behind(tmp_path):
    main_module.validate_writable(str(tmp_path))
    assert os.listdir(tmp_path) == []
