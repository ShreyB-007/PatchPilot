import json
import logging
import re
import shutil
from collections.abc import Iterator
from pathlib import Path

from patchpilot.storage.atomic import write_json_atomic
from patchpilot.storage.manifest import MANIFEST_FILENAME
from patchpilot.storage.errors import (
    SnapshotCorruptError,
    UnsafeSnapshotDeletionError
)


logger = logging.getLogger(__name__)

PAGE_FILENAME_PATTERN = re.compile(r"^page_([0-9]+)\.json$")
VALID_OWNER_PATTERN = re.compile(r"^[A-Za-z0-9-]+$")
VALID_REPO_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")


# Validating the manifest's completed-page pointer
def _validate_pointer(last_completed_page: int) -> None:

    if isinstance(last_completed_page, bool) or not isinstance(last_completed_page, int):
        raise TypeError("last_completed_page must be an integer")

    if last_completed_page < 0:
        raise ValueError("last_completed_page cannot be negative")


# Read a page that the manifest says must exist
def _read_required_page(snapshot_dir: Path, page_number: int) -> list:
    try:
        return read_page(snapshot_dir, page_number)

    except FileNotFoundError as e:
        path = page_path(snapshot_dir, page_number)

        raise SnapshotCorruptError(
            f"Missing snapshot page {page_number}: {path}"
        ) from e


# Building a validated, lowercase snapshot directory path
def snapshot_path(root: Path, owner: str, repo: str) -> Path:

    if(
        not isinstance(owner, str)
        or not owner
        or len(owner) > 39
        or not VALID_OWNER_PATTERN.fullmatch(owner)
    ):
        raise ValueError(f"Invalid GitHub owner name: {owner!r}")

    if(
        not isinstance(repo, str)
        or not repo
        or len(repo) > 100
        or not VALID_REPO_PATTERN.fullmatch(repo)
        or repo in {".", ".."}
    ):
        raise ValueError(f"Invalid GitHub repository name: {repo!r}")

    return Path(root) / f"{owner.lower()}__{repo.lower()}"


# Building the canonical path for a snapshot page
def page_path(snapshot_dir: Path, page_number: int) -> Path:

    if isinstance(page_number, bool) or not isinstance(page_number, int):
        raise TypeError("page_number must be an integer")

    if page_number < 1:
        raise ValueError("page_number must be at least 1")

    return Path(snapshot_dir) / "pages" / f"page_{page_number:04d}.json"


# Atomically writing a list of items to a snapshot page
def write_page(snapshot_dir: Path, page_number: int, items: list) -> None:

    if not isinstance(items, list):
        raise TypeError("items must be a list")

    path = page_path(snapshot_dir, page_number)
    write_json_atomic(path, items)


# Reading and validateing a snapshot page
def read_page(snapshot_dir: Path, page_number: int) -> list:

    path = page_path(snapshot_dir, page_number)

    try:
        raw_content = path.read_text(encoding="utf-8")

    except UnicodeDecodeError as e:
        raise SnapshotCorruptError(
            f"Snapshot page contains invalid UTF-8: {path}"
        ) from e


    try:
        data = json.loads(raw_content)

    except json.JSONDecodeError as e:
        raise SnapshotCorruptError(
            f"Snapshot page contains invalid JSON: {path}"
        ) from e

    if not isinstance(data, list):
        raise SnapshotCorruptError(
            f"Snapshot page must contain a JSON list: {path}"
        )

    return data


# Returning canonical page numbers in ascending order
def list_page_numbers(snapshot_dir: Path) -> list[int]:

    pages_dir = Path(snapshot_dir) / "pages"

    if not pages_dir.exists():
        return []

    page_numbers = []

    for path in pages_dir.iterdir():
        if not path.is_file():
            continue

        match = PAGE_FILENAME_PATTERN.fullmatch(path.name)

        if match is None:
            continue

        page_number = int(match.group(1))

        if page_number < 1:
            continue

        if path.name != f"page_{page_number:04d}.json":
            continue

        page_numbers.append(page_number)

    return sorted(page_numbers)


# Removing abandoned temporary files from the snapshot directory
def cleanup_temp_files(snapshot_dir: Path) -> int:

    snapshot_dir = Path(snapshot_dir)

    directories = [
        snapshot_dir, snapshot_dir / "pages"
    ]

    removed_count = 0

    for directory in directories:
        if not directory.exists():
            continue

        for path in directory.glob("*.tmp"):
            if path.is_file():
                path.unlink()
                removed_count += 1

    return removed_count


# Verifying that every page up to the manifest pointer exists and is valid
def verify_pages(
        snapshot_dir: Path,
        last_completed_page: int,
        *,
        is_complete: bool = False
) -> None:

    _validate_pointer(last_completed_page)

    for page_number in range(1, last_completed_page + 1):

        _read_required_page(snapshot_dir, page_number)

    if is_complete:
        extra_pages = [
            page_number
            for page_number in list_page_numbers(snapshot_dir)
            if page_number > last_completed_page
        ]

        if extra_pages:
            logger.warning(
                "Complete snapshot contains pages beyond its "
                "last completed page (%s): %s",
                last_completed_page,
                extra_pages
            )


# Lazily iterating through pages up to the manifest pointer
def iter_pages(
    snapshot_dir: Path,
    last_completed_page: int
) -> Iterator[tuple[int, list]]:

    _validate_pointer(last_completed_page)

    def generate_pages() -> Iterator[tuple[int, list]]:
        for page_number in range(1, last_completed_page + 1):
            items = _read_required_page(snapshot_dir, page_number)
            yield page_number, items

    return generate_pages()


# Deleting an existing snapshot directory after validating its identity.
def delete_snapshot(root: Path, owner: str, repo: str) -> bool:
    snapshot_dir = snapshot_path(root, owner, repo)

    if not snapshot_dir.exists():
        return False

    if not snapshot_dir.is_dir():
        raise UnsafeSnapshotDeletionError(
            f"Snapshot path is not a directory: {snapshot_dir}"
        )

    entries = list(snapshot_dir.iterdir())

    has_manifest = (snapshot_dir / MANIFEST_FILENAME).is_file()
    has_pages = (snapshot_dir / "pages").is_dir()

    contains_only_temporary_files = all(
        entry.is_file() and entry.suffix == ".tmp"
        for entry in entries
    )

    if not (
        has_manifest
        or has_pages
        or contains_only_temporary_files
    ):
        raise UnsafeSnapshotDeletionError(
            f"Refusing to delete unrecognized directory: {snapshot_dir}"
        )

    shutil.rmtree(snapshot_dir)
    return True