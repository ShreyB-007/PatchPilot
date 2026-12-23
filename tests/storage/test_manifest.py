import json
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from patchpilot.storage.manifest import (
    MANIFEST_FILENAME,
    Manifest,
    ManifestCorruptError,
    RequestParams,
    load_manifest,
    save_manifest
)


def make_manifest(**overrides):

    # A valid manifest that tests can customize
    data = {
        "owner": "pallets",
        "repo": "flask",
        "params": RequestParams(),
        "started_at": datetime.now(timezone.utc) - timedelta(seconds=1)
    }

    data.update(overrides)

    return Manifest(**data)


def test_manifest_has_correct_defaults():
    manifest = make_manifest()

    assert manifest.status == "in_progress"
    assert manifest.last_completed_page == 0
    assert manifest.completed_at is None
    assert manifest.schema_version == 1
    assert manifest.last_error is None


def test_manifest_rejects_invalid_status():
    with pytest.raises(ValidationError, match="status"):
        make_manifest(status="banana")


@pytest.mark.parametrize("page", [0, 1])
def test_manifest_accepts_valid_page_numbers(page):
    manifest = make_manifest(last_completed_page = page)
    assert manifest.last_completed_page == page


def test_manifest_rejects_negative_page_number():
    with pytest.raises(ValidationError, match="last_completed_page"):
        make_manifest(last_completed_page = -1)


@pytest.mark.parametrize("per_page", [1, 100])
def test_request_params_accept_valid_per_page(per_page):
    params = RequestParams(per_page=per_page)
    assert params.per_page == per_page


@pytest.mark.parametrize("per_page", [0, 101])
def test_request_params_rejects_invalid_per_page(per_page):
    with pytest.raises(ValidationError, match="per_page"):
        RequestParams(per_page=per_page)


@pytest.mark.parametrize("field", ["owner", "repo"])
def test_manifest_rejects_empty_owner_or_repo(field):
    with pytest.raises(ValidationError, match=field):
        make_manifest(**{field: ""})


def test_manifest_rejects_naive_datetime():
    naive_datetime = datetime(2026, 12, 18, 12, 0)
    with pytest.raises(ValidationError, match="started_at"):
        make_manifest(started_at = naive_datetime)


def test_complete_manifest_requires_completed_at():
    with pytest.raises(ValidationError, match="completed_at"):
        make_manifest(status="complete", completed_at=None)


def test_in_progress_manifest_rejects_completed_at():
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError, match="completed_at"):
        make_manifest(status="in_progress", completed_at=now)


def test_manifest_round_trip(tmp_path):
    manifest = make_manifest(
        status = "complete",
        completed_at = datetime.now(timezone.utc),
        last_completed_page = 5
    )

    save_manifest(tmp_path, manifest)

    loaded = load_manifest(tmp_path)

    assert loaded is not None
    assert loaded == manifest
    assert loaded.started_at.tzinfo is not None
    assert loaded.completed_at is not None
    assert loaded.completed_at.tzinfo is not None


def test_save_manifest_creates_missing_directory(tmp_path):
    snapshot_dir = tmp_path / "data" / "raw" / "pallets__flask"
    manifest = make_manifest()

    save_manifest(snapshot_dir, manifest)

    assert snapshot_dir.exists()
    assert (snapshot_dir / MANIFEST_FILENAME).exists()


def test_load_manifest_does_not_create_missing_directory(tmp_path):
    snapshot_dir = tmp_path / "does_not_exist"

    result = load_manifest(snapshot_dir)

    assert result is None
    assert not snapshot_dir.exists()


def test_manifest_is_saved_as_valid_json_with_iso_datetimes(tmp_path):
    manifest = make_manifest()

    save_manifest(tmp_path, manifest)

    manifest_path = tmp_path / MANIFEST_FILENAME

    with manifest_path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    assert isinstance(data["started_at"], str)
    assert "T" in data["started_at"]

    parsed_datetime = datetime.fromisoformat(data["started_at"].replace("Z", "+00:00"))

    assert parsed_datetime.tzinfo is not None


def test_saving_manifest_twice_overwrites_previous_value(tmp_path):
    first_manifest = make_manifest(last_completed_page = 1)
    second_manifest = make_manifest(last_completed_page = 3)

    save_manifest(tmp_path, first_manifest)
    save_manifest(tmp_path, second_manifest)

    loaded = load_manifest(tmp_path)

    assert loaded is not None
    assert loaded.last_completed_page == 3
    assert list(tmp_path.iterdir()) == [tmp_path / MANIFEST_FILENAME]


def test_save_manifest_uses_atomic_writer(tmp_path, monkeypatch):
    manifest = make_manifest()

    calls = []

    def fake_atomic_writer(path, data):
        calls.append((path, data))

    monkeypatch.setattr(
        "patchpilot.storage.manifest.write_json_atomic",
        fake_atomic_writer
    )

    save_manifest(tmp_path, manifest)

    assert len(calls) == 1

    saved_path, saved_data = calls[0]

    assert saved_path == tmp_path / MANIFEST_FILENAME
    assert saved_data["owner"] == manifest.owner
    assert saved_data["repo"] == manifest.repo
    assert isinstance(saved_data["started_at"], str)


def test_load_manifest_returns_none_when_file_is_missing(tmp_path):
    result = load_manifest(tmp_path)
    assert result is None


def test_load_manifest_rejects_invalid_json(tmp_path):
    manifest_path = tmp_path / MANIFEST_FILENAME

    manifest_path.write_text(
        '{"owner": "pallets", invalid json',
        encoding="utf-8"
    )

    with pytest.raises(ManifestCorruptError):
        load_manifest(tmp_path)


def test_load_manifest_rejects_wrong_manifest_shape(tmp_path):
    manifest_path = tmp_path / MANIFEST_FILENAME

    invalid_data = {
        "schema_version": 1,
        "owner": "pallets",
        "repo": "flask",
        "params": {},
        "status": "banana",
        "started_at": datetime.now(timezone.utc).isoformat()
    }

    manifest_path.write_text(
        json.dumps(invalid_data),
        encoding="utf-8"
    )

    with pytest.raises(ManifestCorruptError, match="status"):
        load_manifest(tmp_path)


def test_load_manifest_rejects_completed_manifest_without_timestamp(tmp_path):
    manifest_path = tmp_path / MANIFEST_FILENAME

    invalid_data = {
        "schema_version": 1,
        "owner": "pallets",
        "repo": "flask",
        "params": {},
        "status": "complete",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": None
    }

    manifest_path.write_text(
        json.dumps(invalid_data),
        encoding="utf-8"
    )

    with pytest.raises(ManifestCorruptError, match="completed_at"):
        load_manifest(tmp_path)


def test_completed_manifest_rejects_timestamp_before_start():
    started_at = datetime(2026, 12, 18, 15, 0, tzinfo=timezone.utc)
    completed_at = datetime(2026, 12, 18, 14, 0, tzinfo=timezone.utc)

    with pytest.raises(ValidationError, match="earlier than started_at"):
        make_manifest(
            status = "complete",
            started_at = started_at,
            completed_at = completed_at
        )


def test_load_manifest_rejects_unsupported_schema_version(tmp_path):
    manifest_path = tmp_path / MANIFEST_FILENAME

    invalid_data = {
        "schema_version": 999,
        "owner": "pallets",
        "repo": "flask",
        "params": {},
        "status": "in_progress",
        "started_at": datetime.now(timezone.utc).isoformat()
    }

    manifest_path.write_text(
        json.dumps(invalid_data),
        encoding="utf-8"
    )

    with pytest.raises(ManifestCorruptError, match="Unsupported schema version"):
        load_manifest(tmp_path)


def test_load_manifest_rejects_unknown_extra_fields(tmp_path):
    manifest_path = tmp_path / MANIFEST_FILENAME

    invalid_data = {
        "schema_version": 1,
        "owner": "pallets",
        "repo": "flask",
        "params": {},
        "status": "in_progress",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "unexpected_field": "surprise",
    }

    manifest_path.write_text(
        json.dumps(invalid_data),
        encoding="utf-8",
    )

    with pytest.raises(ManifestCorruptError, match="unexpected_field"):
        load_manifest(tmp_path)


def test_load_manifest_rejects_invalid_utf8(tmp_path):
    manifest_path = tmp_path / MANIFEST_FILENAME

    manifest_path.write_bytes(b"\xff\xfe")

    with pytest.raises(ManifestCorruptError):
        load_manifest(tmp_path)


def test_save_manifest_rejects_invalid_mutated_manifest(tmp_path):
    manifest = make_manifest()

    manifest.status = "complete"

    with pytest.raises(ValidationError, match="completed_at"):
        save_manifest(tmp_path, manifest)

    assert list(tmp_path.iterdir()) == []


def test_request_params_defaults():
    params = RequestParams()

    assert params.state == "all"
    assert params.sort == "created"
    assert params.direction == "asc"
    assert params.per_page == 100
    assert params.since is None


def test_request_params_rejects_invalid_state():
    with pytest.raises(ValidationError, match="state"):
        RequestParams(state="banana") # type: ignore[arg-type]