import json
import pytest

from patchpilot.storage.atomic import write_json_atomic


def test_write_json_atomic_round_trip(tmp_path):
    file_path = tmp_path / "data.json"

    data = {
        "owner": "pallets",
        "repo": "flask",
        "issues": [1, 2, 3]
    }

    write_json_atomic(file_path, data)

    with file_path.open("r", encoding="utf-8") as file:
        result = json.load(file)

    assert result == data
    assert list(tmp_path.iterdir()) == [file_path]


def test_write_json_atomic_creates_parent_directories(tmp_path):
    file_path = tmp_path / "data" / "raw" / "flask" / "manifest.json"

    data = {"status": "completed"}

    write_json_atomic(file_path, data)

    assert file_path.exists()
    assert file_path.parent.exists()


def test_write_json_atomic_removes_temp_file_after_success(tmp_path):
    file_path = tmp_path / "data.json"

    data = {"message": "hello"}

    write_json_atomic(file_path, data)

    assert list(tmp_path.iterdir()) == [file_path]


def test_write_json_atomic_overwrites_existing_file(tmp_path):
    file_path = tmp_path / "data.json"

    original_data = {"version": 1}
    updated_data = {"version": 2}

    write_json_atomic(file_path, original_data)
    write_json_atomic(file_path, updated_data)

    with file_path.open("r", encoding="utf-8") as file:
        result = json.load(file)

    assert result == updated_data
    assert list(tmp_path.iterdir()) == [file_path]


def test_write_json_atomic_preserves_original_on_failure(tmp_path):
    file_path = tmp_path / "data.json"

    original_data = {"version": 1}
    invalid_data = {"x": object()}

    write_json_atomic(file_path, original_data)

    with pytest.raises(TypeError):
        write_json_atomic(file_path, invalid_data)

    with file_path.open("r", encoding="utf-8") as file:
        result = json.load(file)

    assert result == original_data
    assert list(tmp_path.iterdir()) == [file_path]


def test_write_json_atomic_cleans_temp_file_when_replace_fails(tmp_path, monkeypatch):
    file_path = tmp_path / "data.json"

    original_data = {"version": 1}
    updated_data = {"version": 2}

    write_json_atomic(file_path, original_data)

    def failing_replace(source, destination):
        raise OSError("Simulated replacement failure")

    monkeypatch.setattr("patchpilot.storage.atomic.os.replace", failing_replace)

    with pytest.raises(OSError, match="Simulated replacement failure"):
        write_json_atomic(file_path, updated_data)

    with file_path.open("r", encoding="utf-8") as file:
        result = json.load(file)

    assert result == original_data
    assert list(tmp_path.iterdir()) == [file_path]


def test_write_json_atomic_handles_unicode(tmp_path):
    file_path = tmp_path / "data.json"

    data = {"title": "naïve 🐛"}

    write_json_atomic(file_path, data)

    raw_content = file_path.read_text(encoding="utf-8")

    assert "naïve 🐛" in raw_content

    with file_path.open("r", encoding="utf-8") as file:
        result = json.load(file)

    assert result == data