import json
import logging

import pytest

from patchpilot.storage.errors import (
    SnapshotCorruptError,
    UnsafeSnapshotDeletionError
)
from patchpilot.storage.snapshots import (
    snapshot_path,
    page_path,
    write_page,
    read_page,
    list_page_numbers,
    cleanup_temp_files,
    verify_pages,
    iter_pages,
    delete_snapshot
)


def test_snapshot_path_lowercases_names(tmp_path):
    result = snapshot_path(tmp_path, "Pallets", "Flask")

    assert result == tmp_path / "pallets__flask"


@pytest.mark.parametrize(
    "owner, repo, message",
    [
        ("../../something", "flask", "owner name"),
        ("pallets", "../something", "repository name"),
        ("pallets/", "flask", "owner name"),
        ("pallets", "flask/subdir", "repository name"),
        ("pallets_test", "flask", "owner name"),
        ("pallets", "", "repository name"),
        ("", "flask", "owner name"),
        ("pallets test", "flask", "owner name"),
        ("pallets", "flask test", "repository name"),
        (r"pallets\x", "flask", "owner name"),
        ("pallets", r"flask\x", "repository name"),
        (None, "flask", "owner name"),
        ("pallets", None, "repository name"),
        ("a" * 40, "flask", "owner name"),
        ("pallets", "a" * 101, "repository name"),
        ("pallets", "..", "repository name"),
        ("pallets", ".", "repository name")
    ],
)
def test_snapshot_path_rejects_invalid_names(
    tmp_path, owner, repo, message
):
    with pytest.raises(ValueError, match=message):
        snapshot_path(tmp_path, owner, repo)


def test_snapshot_path_accepts_underscore_in_repo(tmp_path):
    result = snapshot_path(tmp_path, "pallets", "my_repo")

    assert result == tmp_path / "pallets__my_repo"


def test_page_path_uses_zero_padding(tmp_path):
    result = page_path(tmp_path, 7)

    assert result == tmp_path / "pages" / "page_0007.json"


@pytest.mark.parametrize("page_number", [True, "3"])
def test_page_path_rejects_non_integer_page_number(
    tmp_path, page_number
):
    with pytest.raises(TypeError, match="page_number must be an integer"):
        page_path(tmp_path, page_number)


@pytest.mark.parametrize("page_number", [0, -1, -100])
def test_page_path_rejects_invalid_page_numbers(tmp_path, page_number):
    with pytest.raises(ValueError):
        page_path(tmp_path, page_number)


def test_list_page_numbers_ignores_noncanonical_filenames(tmp_path):
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()

    filenames = [
        "page_0000.json",
        "page_1.json",
        "page_01.json",
        "page_0001.json",
    ]

    for filename in filenames:
        (pages_dir / filename).write_text("[]", encoding="utf-8")

    assert list_page_numbers(tmp_path) == [1]


def test_write_and_read_page_round_trip(tmp_path):
    items = [
        {"number": 1, "title": "First issue"},
        {"number": 2, "title": "Second issue"},
    ]

    write_page(tmp_path, 1, items)
    loaded = read_page(tmp_path, 1)

    assert loaded == items


def test_write_page_creates_parent_directories(tmp_path):
    snapshot_directory = tmp_path / "pallets__flask"

    write_page(snapshot_directory, 1, [{"number": 1}])

    assert (snapshot_directory / "pages" / "page_0001.json").exists()


def test_read_page_rejects_invalid_utf8(tmp_path):
    path = page_path(tmp_path, 1)
    path.parent.mkdir(parents=True)

    path.write_bytes(b"\xff\xfe")

    with pytest.raises(
        SnapshotCorruptError,
        match="invalid UTF-8",
    ):
        read_page(tmp_path, 1)


def test_write_page_rejects_non_list_items(tmp_path):
    with pytest.raises(TypeError, match="items must be a list"):
        write_page(tmp_path, 1, {"number": 1}) # type: ignore[arg-type]


def test_write_page_overwrites_existing_page(tmp_path):
    write_page(tmp_path, 1, [{"id": 1}])
    write_page(tmp_path, 1, [{"id": 2}])

    assert read_page(tmp_path, 1) == [{"id": 2}]

    pages = list((tmp_path / "pages").iterdir())

    assert len(pages) == 1
    assert pages[0].name == "page_0001.json"


def test_list_page_numbers_ignores_junk_and_sorts_numerically(tmp_path):
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()

    filenames = [
        "page_0003.json",
        "page_0001.json",
        "page_10000.json",
        "page_9999.json",
        "page_0002.tmp",
        "random.json",
        "page_invalid.json",
    ]

    for filename in filenames:
        (pages_dir / filename).write_text("{}", encoding="utf-8")

    (pages_dir / "page_0005.json").mkdir()

    assert list_page_numbers(tmp_path) == [1, 3, 9999, 10000]


def test_list_page_numbers_returns_empty_when_pages_directory_missing(tmp_path):
    assert list_page_numbers(tmp_path) == []


def test_read_page_rejects_corrupt_json(tmp_path):
    path = page_path(tmp_path, 1)
    path.parent.mkdir(parents=True)

    path.write_text("{invalid json", encoding="utf-8")

    with pytest.raises(SnapshotCorruptError, match="invalid JSON"):
        read_page(tmp_path, 1)


def test_read_page_rejects_non_list_json(tmp_path):
    path = page_path(tmp_path, 1)
    path.parent.mkdir(parents=True)

    path.write_text(
        json.dumps({"number": 1}),
        encoding="utf-8"
    )

    with pytest.raises(SnapshotCorruptError, match="JSON list"):
        read_page(tmp_path, 1)


def test_read_page_raises_file_not_found_for_missing_page(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_page(tmp_path, 1)


def test_cleanup_temp_files_removes_files_from_both_directories(tmp_path):
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()

    (tmp_path / "tmp_manifest.tmp").write_text("temporary")
    (tmp_path / "another.tmp").write_text("temporary")

    (pages_dir / "tmp_page.tmp").write_text("temporary")

    (tmp_path / "manifest.json").write_text("{}")
    (pages_dir / "page_0001.json").write_text("[]")

    removed = cleanup_temp_files(tmp_path)

    assert removed == 3
    assert (tmp_path / "manifest.json").exists()
    assert (pages_dir / "page_0001.json").exists()
    assert list(tmp_path.glob("*.tmp")) == []
    assert list(pages_dir.glob("*.tmp")) == []


def test_cleanup_temp_files_returns_zero_when_nothing_to_clean(tmp_path):
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()

    (tmp_path / "manifest.json").write_text("{}")
    (pages_dir / "page_0001.json").write_text("[]")

    assert cleanup_temp_files(tmp_path) == 0


def test_cleanup_temp_files_handles_missing_pages_directory(tmp_path):
    (tmp_path / "tmp_manifest.tmp").write_text("temporary")

    removed = cleanup_temp_files(tmp_path)

    assert removed == 1
    assert list(tmp_path.glob("*.tmp")) == []


def test_verify_pages_accepts_valid_pages(tmp_path):
    for page_number in range(1, 4):
        write_page(tmp_path, page_number, [{"number": page_number}])

    verify_pages(tmp_path, 3)


def test_verify_pages_rejects_missing_page_in_middle(tmp_path):
    write_page(tmp_path, 1, [{"number": 1}])
    write_page(tmp_path, 3, [{"number": 3}])

    with pytest.raises(SnapshotCorruptError, match="Missing snapshot page 2"):
        verify_pages(tmp_path, 3)


def test_verify_pages_rejects_corrupt_page_in_middle(tmp_path):
    write_page(tmp_path, 1, [{"number": 1}])

    corrupt_path = page_path(tmp_path, 2)
    corrupt_path.parent.mkdir(parents=True, exist_ok=True)
    corrupt_path.write_text("{invalid json", encoding="utf-8")

    write_page(tmp_path, 3, [{"number": 3}])

    with pytest.raises(SnapshotCorruptError, match="invalid JSON"):
        verify_pages(tmp_path, 3)


def test_verify_pages_ignores_pages_beyond_pointer(tmp_path):
    write_page(tmp_path, 1, [{"number": 1}])
    write_page(tmp_path, 2, [{"number": 2}])
    write_page(tmp_path, 3, [{"number": 3}])

    verify_pages(tmp_path, 2)


def test_verify_pages_does_not_log_when_no_extra_pages(
    tmp_path, caplog
):
    write_page(tmp_path, 1, [{"number": 1}])
    write_page(tmp_path, 2, [{"number": 2}])

    verify_pages(tmp_path, 2, is_complete=True)

    snapshot_warnings = [
        record
        for record in caplog.records
        if record.name == "patchpilot.storage.snapshots"
        and record.levelno >= logging.WARNING
    ]

    assert snapshot_warnings == []


def test_iter_pages_yields_pages_in_order(tmp_path):
    for page_number in range(1, 4):
        write_page(tmp_path, page_number, [{"number": page_number}])

    result = list(iter_pages(tmp_path, 3))

    assert result == [
        (1, [{"number": 1}]),
        (2, [{"number": 2}]),
        (3, [{"number": 3}])
    ]


def test_iter_pages_ignores_pages_beyond_pointer(tmp_path):
    for page_number in range(1, 4):
        write_page(
            tmp_path,
            page_number,
            [{"number": page_number}]
        )

    result = list(iter_pages(tmp_path, 2))

    assert result == [
        (1, [{"number": 1}]),
        (2, [{"number": 2}])
    ]


def test_iter_pages_reads_lazily(tmp_path):
    write_page(tmp_path, 1, [{"number": 1}])

    corrupt_path = page_path(tmp_path, 2)
    corrupt_path.parent.mkdir(parents=True, exist_ok=True)
    corrupt_path.write_text("{invalid json", encoding="utf-8")

    pages = iter_pages(tmp_path, 2)
    first_page = next(pages)

    assert first_page == (1, [{"number": 1}])

    with pytest.raises(SnapshotCorruptError, match="invalid JSON"):
        next(pages)


def test_iter_pages_returns_nothing_when_pointer_is_zero(tmp_path):
    result = list(iter_pages(tmp_path, 0))

    assert result == []


def test_iter_pages_rejects_missing_page(tmp_path):
    write_page(tmp_path, 1, [{"id": 1}])

    with pytest.raises(
        SnapshotCorruptError,
        match="Missing snapshot page 2",
    ):
        list(iter_pages(tmp_path, 2))


@pytest.mark.parametrize("last_page", [-1, -10])
def test_iter_pages_rejects_negative_pointer(tmp_path, last_page):
    with pytest.raises(ValueError, match="cannot be negative"):
        list(iter_pages(tmp_path, last_page))


@pytest.mark.parametrize("last_page", [True, "3", 3.5])
def test_iter_pages_rejects_non_integer_pointer(tmp_path, last_page):
    with pytest.raises(TypeError, match="last_completed_page must be an integer"):
        list(iter_pages(tmp_path, last_page))


def test_iter_pages_rejects_invalid_pointer_immediately(tmp_path):
    with pytest.raises(ValueError, match="last_completed_page cannot be negative"):
        iter_pages(tmp_path, -1)


def test_verify_pages_warns_about_extra_pages(tmp_path, caplog):
    write_page(tmp_path, 1, [{"id": 1}])
    write_page(tmp_path, 2, [{"id": 2}])

    verify_pages(tmp_path, 1, is_complete=True)

    assert "pages beyond its last completed page" in caplog.text


def test_verify_pages_does_not_warn_about_extra_pages_when_in_progress(
    tmp_path, caplog
):
    write_page(tmp_path, 1, [{"id": 1}])
    write_page(tmp_path, 2, [{"id": 2}])

    verify_pages(tmp_path, 1, is_complete=False)

    assert "pages beyond" not in caplog.text


def test_verify_pages_accepts_fresh_snapshot(tmp_path):
    snapshot_directory = tmp_path / "not_created_yet"

    verify_pages(snapshot_directory, 0)


@pytest.mark.parametrize("last_page", [-1, -10])
def test_verify_pages_rejects_negative_pointer(tmp_path, last_page):
    with pytest.raises(
        ValueError,
        match="last_completed_page cannot be negative",
    ):
        verify_pages(tmp_path, last_page)


@pytest.mark.parametrize("last_page", [True, "3", 3.5])
def test_verify_pages_rejects_non_integer_pointer(tmp_path, last_page):
    with pytest.raises(
        TypeError,
        match="last_completed_page must be an integer",
    ):
        verify_pages(tmp_path, last_page)


def test_delete_snapshot_removes_existing_snapshot(tmp_path):
    snapshot_directory = snapshot_path(
        tmp_path, "pallets", "flask"
    )

    snapshot_directory.mkdir(parents=True)

    (snapshot_directory / "manifest.json").write_text(
        "{}",
        encoding="utf-8",
    )

    write_page(snapshot_directory, 1, [{"id": 1}])

    result = delete_snapshot(tmp_path, "pallets", "flask")

    assert result is True
    assert not snapshot_directory.exists()


def test_delete_snapshot_does_nothing_when_missing(tmp_path):
    result = delete_snapshot(tmp_path, "pallets", "flask")

    assert result is False
    assert not snapshot_path(
        tmp_path, "pallets", "flask"
    ).exists()


def test_delete_snapshot_refuses_unrecognized_directory(tmp_path):
    snapshot_directory = snapshot_path(
        tmp_path, "pallets", "flask"
    )

    snapshot_directory.mkdir(parents=True)
    important_file = snapshot_directory / "important.txt"
    important_file.write_text("Do not delete me")

    with pytest.raises(
        UnsafeSnapshotDeletionError,
        match="Refusing to delete unrecognized directory:",
    ):
        delete_snapshot(tmp_path, "pallets", "flask")

    assert snapshot_directory.exists()
    assert important_file.exists()
    assert important_file.read_text() == "Do not delete me"


def test_delete_snapshot_does_not_delete_sibling(tmp_path):
    target = snapshot_path(tmp_path, "pallets", "flask")
    sibling = snapshot_path(tmp_path, "pallets", "click")

    target.mkdir(parents=True)
    sibling.mkdir(parents=True)

    (target / "manifest.json").write_text("{}")
    (sibling / "manifest.json").write_text("{}")

    delete_snapshot(tmp_path, "pallets", "flask")

    assert not target.exists()
    assert sibling.exists()
    assert (sibling / "manifest.json").exists()


def test_delete_snapshot_rejects_invalid_names(tmp_path):
    unrelated_directory = tmp_path / "important"
    unrelated_directory.mkdir()
    (unrelated_directory / "data.txt").write_text("Keep me")

    with pytest.raises(ValueError, match="owner name"):
        delete_snapshot(tmp_path, "../x", "flask")

    assert unrelated_directory.exists()
    assert (unrelated_directory / "data.txt").exists()


def test_delete_snapshot_removes_empty_directory(tmp_path):
    snapshot_dir = tmp_path / "pallets__flask"
    snapshot_dir.mkdir()

    result = delete_snapshot(tmp_path, "pallets", "flask")

    assert result is True
    assert not snapshot_dir.exists()


def test_delete_snapshot_removes_directory_with_only_temp_files(tmp_path):
    snapshot_dir = tmp_path / "pallets__flask"
    snapshot_dir.mkdir()

    (snapshot_dir / "tmp_manifest.tmp").write_text("incomplete")
    (snapshot_dir / "tmp_page.tmp").write_text("incomplete")

    result = delete_snapshot(tmp_path, "pallets", "flask")

    assert result is True
    assert not snapshot_dir.exists()


def test_delete_snapshot_refuses_directory_with_unrecognized_contents(
    tmp_path
):
    snapshot_dir = tmp_path / "pallets__flask"
    snapshot_dir.mkdir()

    (snapshot_dir / "important.txt").write_text("Do not delete")

    with pytest.raises(UnsafeSnapshotDeletionError):
        delete_snapshot(tmp_path, "pallets", "flask")

    assert snapshot_dir.exists()
    assert (snapshot_dir / "important.txt").exists()