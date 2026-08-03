import os
import tarfile

from app.models import ArchiveValidationResult


def _is_safe_member(member: tarfile.TarInfo, dest_dir: str) -> bool:
    if member.isdev():
        return False
    if member.issym() or member.islnk():
        return False
    if os.path.isabs(member.name):
        return False

    dest_dir = os.path.realpath(dest_dir)
    target_path = os.path.realpath(os.path.join(dest_dir, member.name))
    if target_path != dest_dir and not target_path.startswith(dest_dir + os.sep):
        return False

    return True


def validate_tgz(tgz_path: str, dest_dir: str = None) -> ArchiveValidationResult:
    """Validate that tgz_path is a safe, well-formed gzip tar archive containing CSVs.

    dest_dir is only used to evaluate path-traversal safety of entries; it
    does not need to exist yet.
    """
    dest_dir = dest_dir or os.path.dirname(tgz_path) or "."

    try:
        with tarfile.open(tgz_path, "r:gz") as tar:
            members = tar.getmembers()
    except (tarfile.TarError, OSError) as exc:
        return ArchiveValidationResult(is_valid=False, reason=f"cannot open archive: {exc}", csv_members=[])

    if not members:
        return ArchiveValidationResult(is_valid=False, reason="archive is empty", csv_members=[])

    csv_members = []
    for member in members:
        if not _is_safe_member(member, dest_dir):
            return ArchiveValidationResult(
                is_valid=False, reason=f"unsafe archive entry: {member.name}", csv_members=[]
            )
        if member.isreg() and member.name.lower().endswith(".csv"):
            csv_members.append(member.name)

    if not csv_members:
        return ArchiveValidationResult(is_valid=False, reason="archive contains no CSV files", csv_members=[])

    return ArchiveValidationResult(is_valid=True, reason=None, csv_members=csv_members)


def safe_extract(tgz_path: str, dest_dir: str) -> list:
    """Extract only the safe, regular CSV members of tgz_path into dest_dir.

    Assumes validate_tgz() has already been called and returned is_valid=True.
    """
    os.makedirs(dest_dir, exist_ok=True)
    extracted = []

    with tarfile.open(tgz_path, "r:gz") as tar:
        for member in tar.getmembers():
            if not _is_safe_member(member, dest_dir):
                raise ValueError(f"refusing to extract unsafe archive entry: {member.name}")
            if not (member.isreg() and member.name.lower().endswith(".csv")):
                continue

            target_path = os.path.realpath(os.path.join(dest_dir, member.name))
            os.makedirs(os.path.dirname(target_path), exist_ok=True)

            source = tar.extractfile(member)
            if source is None:
                continue
            with source, open(target_path, "wb") as out_file:
                out_file.write(source.read())

            extracted.append(os.path.relpath(target_path, dest_dir))

    return extracted
