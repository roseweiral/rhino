import io
import tarfile

from app import archive


def make_tgz(path, files: dict):
    with tarfile.open(path, "w:gz") as tar:
        for name, content in files.items():
            data = content.encode("utf-8")
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


def test_valid_tgz_passes_validation_and_extracts(tmp_path):
    tgz_path = tmp_path / "events.tgz"
    make_tgz(tgz_path, {"events.csv": "date_time,server_ip\n2026-01-01T00:00:00Z,10.0.0.1\n"})

    dest_dir = tmp_path / "out"
    result = archive.validate_tgz(str(tgz_path), dest_dir=str(dest_dir))
    assert result.is_valid is True
    assert result.csv_members == ["events.csv"]

    extracted = archive.safe_extract(str(tgz_path), str(dest_dir))
    assert extracted == ["events.csv"]
    assert (dest_dir / "events.csv").read_text().startswith("date_time,server_ip")


def test_archive_with_no_csv_is_rejected(tmp_path):
    tgz_path = tmp_path / "no_csv.tgz"
    make_tgz(tgz_path, {"readme.txt": "hello"})

    result = archive.validate_tgz(str(tgz_path), dest_dir=str(tmp_path / "out"))
    assert result.is_valid is False
    assert "csv" in result.reason.lower()


def test_archive_with_relative_traversal_is_rejected(tmp_path):
    tgz_path = tmp_path / "evil.tgz"
    make_tgz(tgz_path, {"../evil.csv": "a,b\n1,2\n"})

    result = archive.validate_tgz(str(tgz_path), dest_dir=str(tmp_path / "out"))
    assert result.is_valid is False
    assert "unsafe" in result.reason.lower()


def test_archive_with_absolute_path_is_rejected(tmp_path):
    tgz_path = tmp_path / "evil_abs.tgz"
    make_tgz(tgz_path, {"/etc/evil.csv": "a,b\n1,2\n"})

    result = archive.validate_tgz(str(tgz_path), dest_dir=str(tmp_path / "out"))
    assert result.is_valid is False
    assert "unsafe" in result.reason.lower()


def test_archive_with_symlink_is_rejected(tmp_path):
    tgz_path = tmp_path / "evil_symlink.tgz"
    with tarfile.open(tgz_path, "w:gz") as tar:
        csv_data = b"a,b\n1,2\n"
        csv_info = tarfile.TarInfo(name="events.csv")
        csv_info.size = len(csv_data)
        tar.addfile(csv_info, io.BytesIO(csv_data))

        link_info = tarfile.TarInfo(name="link.csv")
        link_info.type = tarfile.SYMTYPE
        link_info.linkname = "/etc/passwd"
        tar.addfile(link_info)

    result = archive.validate_tgz(str(tgz_path), dest_dir=str(tmp_path / "out"))
    assert result.is_valid is False
    assert "unsafe" in result.reason.lower()


def test_unopenable_file_is_rejected(tmp_path):
    bogus_path = tmp_path / "not_a_tgz.tgz"
    bogus_path.write_text("this is not a gzip tar file")

    result = archive.validate_tgz(str(bogus_path), dest_dir=str(tmp_path / "out"))
    assert result.is_valid is False
    assert result.reason is not None
