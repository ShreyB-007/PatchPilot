from datetime import datetime, timezone

import pytest
import logging

from patchpilot.ingestion import orchestrator
from patchpilot.ingestion.orchestrator import ingest_issues
from patchpilot.storage.snapshots import read_page
from patchpilot.storage.errors import (
    SnapshotCorruptError,
    ManifestCorruptError,
    SnapshotMismatchError,
    RefreshConfirmationRequiredError
)
from patchpilot.storage.manifest import (
    RequestParams,
    load_manifest,
    save_manifest
)


def make_failing_save_manifest(
        original_save_manifest,
        *,
        fail_on_call: int,
        error: BaseException
):
    calls = {"count": 0}

    def failing_save_manifest(snapshot_dir, manifest):
        calls["count"] += 1

        if calls["count"] == fail_on_call:
            raise error

        return original_save_manifest(snapshot_dir, manifest)

    return failing_save_manifest, calls


def test_ingest_issues_creates_manifest(tmp_path, client):
    params=RequestParams()

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="Pallets",
        repo="Flask",
        params=params
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.owner == "Pallets"
    assert manifest.repo == "Flask"
    assert manifest.status == "complete"
    assert manifest.last_completed_page == 0
    assert manifest.completed_at is not None


def test_ingest_issues_does_not_overwrite_existing_manifest(tmp_path, client):
    params = RequestParams()

    snapshot_dir = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params
    )

    original_manifest = load_manifest(snapshot_dir)

    ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params
    )

    updated_manifest = load_manifest(snapshot_dir)

    assert updated_manifest == original_manifest


@pytest.mark.parametrize(
    "owner, repo",
    [
        ("", "flask"),
        ("pallets", ""),
        ("invalid/repo", "flask"),
        ("pallets", "invalid/repo")
    ]
)
def test_ingest_issues_rejects_invalid_repository_names(tmp_path, owner, repo, client):
    params = RequestParams()

    with pytest.raises(ValueError):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner=owner,
            repo=repo,
            params=params
        )


def test_ingest_issues_rejects_different_request_params(tmp_path, client):
    first_params = RequestParams(state="open")
    different_params = RequestParams(state="closed")

    ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=first_params
    )

    with pytest.raises(SnapshotMismatchError, match="state"):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=different_params
        )


def test_ingest_issues_accepts_case_insensitive_repository_names(tmp_path, client):
    params = RequestParams()

    first_path = ingest_issues(
        client=client,
        root=tmp_path,
        owner="Pallets",
        repo="Flask",
        params=params
    )

    second_path = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params
    )

    assert first_path == second_path


def test_ingest_issues_rejects_missing_completed_page(tmp_path, client):
    params = RequestParams()

    snapshot_dir = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
    )

    manifest = load_manifest(snapshot_dir)

    assert manifest is not None

    manifest.last_completed_page = 1
    save_manifest(snapshot_dir, manifest)

    with pytest.raises(SnapshotCorruptError):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params,
        )


def test_ingest_issues_returns_complete_snapshot(tmp_path, client):
    params = RequestParams()

    snapshot_dir = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
    )

    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "complete"

    client.iter_issue_pages.reset_mock()

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
    )

    assert result == snapshot_dir

    updated_manifest = load_manifest(snapshot_dir)
    assert updated_manifest is not None
    assert updated_manifest.status == "complete"

    client.iter_issue_pages.assert_not_called()


def test_ingest_issues_marks_manifest_complete(tmp_path, client):
    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 1}, {"number": 2}]),
        (2, [{"number": 3}]),
    ])
    params = RequestParams()

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.completed_at is not None
    assert manifest.last_completed_page == 2
    assert manifest.last_error is None

    assert read_page(result, 1) == [{"number": 1}, {"number": 2}]
    assert read_page(result, 2) == [{"number": 3}]


def test_ingest_issues_completes_when_repository_has_no_issues(tmp_path, client):
    params = RequestParams()

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.completed_at is not None
    assert manifest.last_completed_page == 0


def test_ingest_issues_records_error_on_failure(tmp_path, client):
    client.iter_issue_pages.side_effect = RuntimeError("GitHub unavailable")
    params = RequestParams()

    with pytest.raises(RuntimeError, match="GitHub unavailable"):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params,
        )

    snapshot_dir = tmp_path / "pallets__flask"
    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "in_progress"
    assert manifest.completed_at is None
    assert manifest.last_error == "RuntimeError: GitHub unavailable"
    assert manifest.last_completed_page == 0


def test_ingest_issues_restores_in_progress_after_finalization_failure(
    tmp_path, client, monkeypatch
):
    failing_save, _ = make_failing_save_manifest(
        orchestrator.save_manifest,
        fail_on_call=3,
        error=OSError("Disk unavailable")
    )

    monkeypatch.setattr(
        orchestrator,
        "save_manifest",
        failing_save
    )

    with pytest.raises(OSError, match="Disk unavailable"):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=RequestParams(),
        )

    snapshot_dir = tmp_path / "pallets__flask"
    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "in_progress"
    assert manifest.completed_at is None
    assert manifest.last_error == "OSError: Disk unavailable"


def test_ingest_issues_resumes_from_last_completed_page(tmp_path, client):
    params = RequestParams()

    def interrupted_download():
        yield (1, [{"number": 1}, {"number": 2}])
        raise RuntimeError("Connection interrupted")

    client.iter_issue_pages.return_value = interrupted_download()

    # First attempt: page 1 succeeds, page 2 fails.
    with pytest.raises(RuntimeError, match="Connection interrupted"):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params,
        )

    snapshot_dir = tmp_path / "pallets__flask"
    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "in_progress"
    assert manifest.last_completed_page == 1
    assert manifest.last_error == "RuntimeError: Connection interrupted"
    assert read_page(snapshot_dir, 1) == [
        {"number": 1},
        {"number": 2},
    ]

    # Second attempt: page 2 succeeds.
    client.iter_issue_pages.side_effect = None
    client.iter_issue_pages.return_value = iter([
        (2, [{"number": 3}]),
    ])

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.last_completed_page == 2
    assert manifest.last_error is None

    # Verify that the second attempt started from page 2.
    assert client.iter_issue_pages.call_args.kwargs["start_page"] == 2

    assert read_page(result, 1) == [
        {"number": 1},
        {"number": 2},
    ]
    assert read_page(result, 2) == [{"number": 3}]


def test_ingest_issues_error_handler_persists_pointer_after_checkpoint_save_failure(
    tmp_path, client, monkeypatch
):
    params = RequestParams()

    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 1}, {"number": 2}]),
    ])

    failing_save, _ = make_failing_save_manifest(
        orchestrator.save_manifest,
        fail_on_call=3,
        error=OSError("Checkpoint write failed")
    )

    original_save_manifest = orchestrator.save_manifest

    monkeypatch.setattr(
        orchestrator,
        "save_manifest",
        failing_save
    )

    with pytest.raises(OSError, match="Checkpoint write failed"):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params,
        )

    snapshot_dir = tmp_path / "pallets__flask"

    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "in_progress"
    assert manifest.last_completed_page == 1
    assert manifest.last_error == "OSError: Checkpoint write failed"

    # The page was written before the manifest checkpoint failed.
    assert read_page(snapshot_dir, 1) == [
        {"number": 1},
        {"number": 2},
    ]

    # Restore normal manifest saving.
    monkeypatch.setattr(
        orchestrator,
        "save_manifest",
        original_save_manifest
    )

    # Resume with the next page.
    client.iter_issue_pages.return_value = iter([
        (2, [{"number": 3}]),
    ])

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.last_completed_page == 2
    assert manifest.last_error is None

    assert client.iter_issue_pages.call_args.kwargs["start_page"] == 2


def test_ingest_issues_recovers_after_simulated_process_kill(
    tmp_path, client, monkeypatch
):
    class SimulatedKill(BaseException):
        pass

    params = RequestParams()

    simulated_kill = SimulatedKill("Process terminated")

    failing_save, _ = make_failing_save_manifest(
        orchestrator.save_manifest,
        fail_on_call=3,
        error=simulated_kill,
    )

    original_save_manifest = orchestrator.save_manifest

    monkeypatch.setattr(orchestrator, "save_manifest", failing_save)

    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 1}])
    ])

    with pytest.raises(SimulatedKill):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params
        )

    snapshot_dir = tmp_path / "pallets__flask"

    # The page was written, but the manifest pointer wasn't advanced.
    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "in_progress"
    assert manifest.last_completed_page == 0
    assert read_page(snapshot_dir, 1) == [{"number": 1}]

    # Restore normal saving.
    monkeypatch.setattr(
        orchestrator,
        "save_manifest",
        original_save_manifest
    )

    # The next attempt must request page 1 again.
    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 1}]),
        (2, [{"number": 2}])
    ])

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.last_completed_page == 2

    assert client.iter_issue_pages.call_args.kwargs["start_page"] == 1

    assert read_page(result, 1) == [{"number": 1}]
    assert read_page(result, 2) == [{"number": 2}]


def test_ingest_issues_refreshes_incomplete_snapshot_with_different_params(
    tmp_path, client
):
    original_params = RequestParams(state="open")

    def interrupted_download():
        yield (1, [{"number": 1}])
        raise RuntimeError("Connection interrupted")

    client.iter_issue_pages.return_value = interrupted_download()

    # Create an incomplete snapshot.
    with pytest.raises(RuntimeError):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=original_params,
        )

    snapshot_dir = tmp_path / "pallets__flask"

    assert read_page(snapshot_dir, 1) == [{"number": 1}]

    # Refresh using different request parameters.
    new_params = RequestParams(state="closed")

    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 10}]),
    ])

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=new_params,
        refresh=True,
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.params == new_params
    assert manifest.last_completed_page == 1

    # Old page contents must have been replaced.
    assert read_page(result, 1) == [{"number": 10}]

    # Refresh must restart pagination from page 1.
    assert client.iter_issue_pages.call_args.kwargs["start_page"] == 1


def test_ingest_issues_clears_last_error_when_resuming_after_failure(
    tmp_path, client
):
    params = RequestParams()

    # First attempt fails before receiving any pages.
    client.iter_issue_pages.side_effect = [
        RuntimeError("Temporary GitHub failure"),
    ]

    with pytest.raises(RuntimeError, match="Temporary GitHub failure"):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params
        )

    snapshot_dir = tmp_path / "pallets__flask"

    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "in_progress"
    assert manifest.last_error == (
        "RuntimeError: Temporary GitHub failure"
    )

    # Second attempt persists page 1, then gets interrupted.
    def interrupted_pages():
        yield 1, [{"number": 1}]
        raise KeyboardInterrupt("Simulated interruption")

    client.iter_issue_pages.side_effect = None
    client.iter_issue_pages.return_value = interrupted_pages()

    with pytest.raises(KeyboardInterrupt):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params
        )

    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "in_progress"
    assert manifest.last_completed_page == 1
    assert manifest.last_error is None
    assert read_page(snapshot_dir, 1) == [{"number": 1}]


def test_ingest_issues_cleans_up_stale_temp_files(tmp_path, client):
    snapshot_dir = tmp_path / "pallets__flask"
    pages_dir = snapshot_dir / "pages"

    pages_dir.mkdir(parents=True)

    root_temp = snapshot_dir / "tmp_manifest.tmp"
    page_temp = pages_dir / "tmp_page.tmp"

    root_temp.write_text("incomplete data")
    page_temp.write_text("incomplete data")

    # An unrelated file should remain untouched.
    unrelated_file = snapshot_dir / "notes.txt"
    unrelated_file.write_text("keep this")

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=RequestParams(),
    )

    assert result == snapshot_dir

    assert not root_temp.exists()
    assert not page_temp.exists()
    assert unrelated_file.exists()
    assert unrelated_file.read_text() == "keep this"


def test_ingest_issues_rejects_corrupt_manifest(tmp_path, client):
    snapshot_dir = tmp_path / "pallets__flask"
    snapshot_dir.mkdir(parents=True)

    manifest_path = snapshot_dir / "manifest.json"
    manifest_path.write_text("{ invalid json")

    with pytest.raises(ManifestCorruptError):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=RequestParams(),
        )

    # The corrupt manifest must remain untouched.
    assert manifest_path.read_text() == "{ invalid json"

    # GitHub should never be contacted.
    client.iter_issue_pages.assert_not_called()


def test_ingest_issues_does_not_mask_original_error_when_error_save_fails(
    tmp_path, client, monkeypatch
):
    client.iter_issue_pages.side_effect = RuntimeError("GitHub unavailable")

    failing_save, calls = make_failing_save_manifest(
        orchestrator.save_manifest,
        fail_on_call=3,
        error=OSError("Disk unavailable")
    )

    monkeypatch.setattr(
        orchestrator,
        "save_manifest",
        failing_save,
    )

    with pytest.raises(RuntimeError, match="GitHub unavailable"):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=RequestParams(),
        )

    assert calls["count"] == 3


def test_ingest_issues_rejects_confirmation_without_refresh(
    tmp_path, client
):
    with pytest.raises(
        ValueError,
        match="refresh_confirmed requires refresh=True.",
    ):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=RequestParams(),
            refresh_confirmed=True,
        )

    snapshot_dir = tmp_path / "pallets__flask"

    assert not snapshot_dir.exists()
    client.iter_issue_pages.assert_not_called()


def test_ingest_issues_requires_confirmation_to_refresh_complete_snapshot(
    tmp_path, client
):
    params = RequestParams()
    original_issues = [{"number": 101, "title": "Original issue"}]

    client.iter_issue_pages.return_value = iter([
        (1, original_issues)
    ])

    snapshot_dir = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params
    )

    client.iter_issue_pages.reset_mock()

    with pytest.raises(RefreshConfirmationRequiredError):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params,
            refresh=True
        )

    client.iter_issue_pages.assert_not_called()

    assert read_page(snapshot_dir, 1) == original_issues

    manifest = load_manifest(snapshot_dir)
    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.last_completed_page == 1



def test_ingest_issues_refreshes_corrupt_manifest(tmp_path, client):
    snapshot_dir = tmp_path / "pallets__flask"
    snapshot_dir.mkdir(parents=True)

    manifest_path = snapshot_dir / "manifest.json"
    manifest_path.write_text("{ invalid json")

    pages_dir = snapshot_dir / "pages"
    pages_dir.mkdir()

    old_page = pages_dir / "page_0001.json"
    old_page.write_text('[{"number": 1}]')

    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 10}])
    ])

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=RequestParams(),
        refresh=True
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert read_page(result, 1) == [{"number": 10}]


def test_ingest_issues_refreshes_snapshot_without_manifest(tmp_path, client):
    snapshot_dir = tmp_path / "pallets__flask"
    pages_dir = snapshot_dir / "pages"
    pages_dir.mkdir(parents=True)

    old_page = pages_dir / "page_0001.json"
    old_page.write_text('[{"number": 1}]')

    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 10}])
    ])

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=RequestParams(),
        refresh=True
    )

    assert read_page(result, 1) == [{"number": 10}]


def test_ingest_issues_preserves_checkpoint_after_keyboard_interrupt(
    tmp_path, client
):
    params = RequestParams()

    def interrupted_download():
        yield (1, [{"number": 1}])
        raise KeyboardInterrupt

    client.iter_issue_pages.return_value = interrupted_download()

    with pytest.raises(KeyboardInterrupt):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params
        )

    snapshot_dir = tmp_path / "pallets__flask"

    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "in_progress"
    assert manifest.last_completed_page == 1
    assert manifest.last_error is None

    assert read_page(snapshot_dir, 1) == [{"number": 1}]

    # Resume from page 2.
    client.iter_issue_pages.return_value = iter([
        (2, [{"number": 2}])
    ])

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.last_completed_page == 2

    assert client.iter_issue_pages.call_args.kwargs["start_page"] == 2

    assert read_page(result, 1) == [{"number": 1}]
    assert read_page(result, 2) == [{"number": 2}]


def test_ingest_issues_refreshes_complete_snapshot_with_confirmation(
    tmp_path, client
):
    params = RequestParams()

    # Create an existing completed snapshot.
    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 1}])
    ])

    snapshot_dir = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params
    )

    assert read_page(snapshot_dir, 1) == [{"number": 1}]

    # Refresh with explicit confirmation.
    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 10}])
    ])

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
        refresh=True,
        refresh_confirmed=True
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.last_completed_page == 1

    assert read_page(result, 1) == [{"number": 10}]
    assert client.iter_issue_pages.call_args.kwargs["start_page"] == 1


def test_ingest_issues_writes_each_page_before_saving_checkpoint(
    tmp_path, client, monkeypatch
):
    events = []
    last_saved_page = 0

    original_write_page = orchestrator.write_page
    original_save_manifest = orchestrator.save_manifest

    def tracked_write_page(snapshot_dir, page_number, issues):
        original_write_page(snapshot_dir, page_number, issues)
        events.append(("write", page_number))

    def tracked_save_manifest(snapshot_dir, manifest):
        nonlocal last_saved_page

        original_save_manifest(snapshot_dir, manifest)

        # Ignore initial manifest creation and finalization.
        # Record only saves that advance the page checkpoint.
        if manifest.last_completed_page > last_saved_page:
            events.append(("save", manifest.last_completed_page))
            last_saved_page = manifest.last_completed_page

    monkeypatch.setattr(
        orchestrator,
        "write_page",
        tracked_write_page
    )

    monkeypatch.setattr(
        orchestrator,
        "save_manifest",
        tracked_save_manifest
    )

    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 1}]),
        (2, [{"number": 2}])
    ])

    ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=RequestParams()
    )

    assert events == [
        ("write", 1),
        ("save", 1),
        ("write", 2),
        ("save", 2)
    ]


def test_ingest_issues_passes_correct_arguments_to_github_client(
    tmp_path, client
):
    params = RequestParams(
        state="closed",
        sort="updated",
        direction="desc",
        per_page=50,
        since=datetime(2026, 12, 1, 12, 30, tzinfo=timezone.utc)
    )

    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 1}])
    ])

    ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params
    )

    client.iter_issue_pages.assert_called_once_with(
        "pallets",
        "flask",
        state="closed",
        sort="updated",
        direction="desc",
        since="2026-12-01T12:30:00Z",
        per_page=50,
        start_page=1
    )


def test_ingest_issues_rejects_non_sequential_pages(tmp_path, client):
    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 1}]),
        (3, [{"number": 3}]),
    ])

    with pytest.raises(RuntimeError, match="Expected page 2, received page 3"):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=RequestParams(),
        )

    snapshot_dir = tmp_path / "pallets__flask"
    manifest = load_manifest(snapshot_dir)

    assert manifest is not None
    assert manifest.status == "in_progress"
    assert manifest.last_completed_page == 1
    assert manifest.last_error == (
        "RuntimeError: Expected page 2, received page 3."
    )

    assert read_page(snapshot_dir, 1) == [{"number": 1}]
    assert not (snapshot_dir / "pages" / "page_0003.json").exists()


def test_ingest_issues_refresh_removes_stale_pages(tmp_path, client):
    def interrupted_download():
        yield (1, [{"number": 1}])
        yield (2, [{"number": 2}])
        raise RuntimeError("Connection interrupted")

    client.iter_issue_pages.return_value = interrupted_download()

    with pytest.raises(RuntimeError, match="Connection interrupted"):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=RequestParams(),
        )

    snapshot_dir = tmp_path / "pallets__flask"

    assert read_page(snapshot_dir, 1) == [{"number": 1}]
    assert read_page(snapshot_dir, 2) == [{"number": 2}]

    # The refreshed dataset contains only one page.
    client.iter_issue_pages.return_value = iter([
        (1, [{"number": 10}]),
    ])

    result = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=RequestParams(state="closed"),
        refresh=True,
    )

    manifest = load_manifest(result)

    assert manifest is not None
    assert manifest.status == "complete"
    assert manifest.last_completed_page == 1

    assert read_page(result, 1) == [{"number": 10}]
    assert not (result / "pages" / "page_0002.json").exists()


@pytest.mark.parametrize(
    "field, incorrect_value",
    [
        ("owner", "different-owner"),
        ("repo", "different-repo"),
    ],
)
def test_ingest_issues_rejects_manifest_identity_mismatch(
    tmp_path, client, field, incorrect_value
):
    params = RequestParams()

    snapshot_dir = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
    )

    manifest = load_manifest(snapshot_dir)
    assert manifest is not None

    setattr(manifest, field, incorrect_value)
    save_manifest(snapshot_dir, manifest)

    client.iter_issue_pages.reset_mock()


    with pytest.raises(ManifestCorruptError):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params,
        )

    client.iter_issue_pages.assert_not_called()


def test_ingest_issues_logs_new_snapshot_and_completion(
    tmp_path, client, caplog
):
    with caplog.at_level(logging.INFO):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=RequestParams(),
        )

    assert "Creating a new snapshot for pallets/flask." in caplog.text
    assert "Starting issue ingestion for pallets/flask from page 1." in caplog.text
    assert "Successfully completed issue ingestion for pallets/flask." in caplog.text


def test_ingest_issues_logs_completed_snapshot_skip(
    tmp_path, client, caplog
):
    params = RequestParams()

    snapshot_dir = ingest_issues(
        client=client,
        root=tmp_path,
        owner="pallets",
        repo="flask",
        params=params,
    )

    client.iter_issue_pages.reset_mock()

    with caplog.at_level(logging.INFO):
        ingest_issues(
            client=client,
            root=tmp_path,
            owner="pallets",
            repo="flask",
            params=params,
        )

    assert "already complete. Skipping ingestion." in caplog.text
    client.iter_issue_pages.assert_not_called()