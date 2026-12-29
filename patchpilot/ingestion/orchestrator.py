import logging

from pathlib import Path
from datetime import datetime, timezone

from patchpilot.github.client import GitHubClient
from patchpilot.storage.errors import (
    ManifestCorruptError,
    SnapshotMismatchError,
    RefreshConfirmationRequiredError
)
from patchpilot.storage.manifest import (
    Manifest,
    RequestParams,
    load_manifest,
    save_manifest
)
from patchpilot.storage.snapshots import (
    snapshot_path,
    verify_pages,
    delete_snapshot,
    write_page,
    cleanup_temp_files
)


logger = logging.getLogger(__name__)


# Resumes incomplete ingestion
def _resume_ingestion(
        client: GitHubClient,
        snapshot_dir: Path,
        owner: str,
        repo: str,
        params: RequestParams,
        manifest: Manifest
) -> None:
    
    start_page = manifest.last_completed_page + 1
    expected_page = start_page

    manifest.last_error = None
    save_manifest(snapshot_dir, manifest)

    logger.info(
        "Starting issue ingestion for %s/%s from page %d.",
        owner,
        repo,
        start_page
    )

    for page_number, issues in client.iter_issue_pages(
        owner,
        repo,
        state=params.state,
        sort=params.sort,
        direction=params.direction,
        since=(
            params.since.astimezone(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
        if params.since is not None
        else None
        ),
        per_page=params.per_page,
        start_page=start_page
    ):
        if page_number != expected_page:
            raise RuntimeError(
                f"Expected page {expected_page}, received page {page_number}."
            )
        
        write_page(snapshot_dir, page_number, issues)
        manifest.last_completed_page = page_number
        save_manifest(snapshot_dir, manifest)

        logger.debug(
            "Persisted page %d for %s/%s.",
            page_number,
            owner,
            repo
        )

        expected_page += 1


# Prepares a new snapshot or validates an existing one
def _prepare_manifest(
        root: Path,
        snapshot_dir: Path,
        owner: str,
        repo: str,
        params: RequestParams,
        *,
        refresh: bool,
        refresh_confirmed: bool
) -> tuple[Manifest, bool]:
    
    # Handle refresh separately from normal resume
    if refresh:
        try:
            manifest = load_manifest(snapshot_dir)

        except ManifestCorruptError:
            # A corrupt manifest cannot establish whether the snapshot
            # was complete, so explicit refresh may replace it
            manifest = None

        if (
            manifest is not None
            and manifest.status == "complete"
            and not refresh_confirmed
        ):
            raise RefreshConfirmationRequiredError(
                "Refreshing a completed snapshot requires explicit confirmation."
            )

        logger.info(
            "Refreshing snapshot for %s/%s.",
            owner,
            repo
        )

        delete_snapshot(root, owner, repo)
        manifest = None

    else:
        manifest = load_manifest(snapshot_dir)

    # Create a new manifest if no usable existing one remains
    if manifest is None:
        logger.info(
            "Creating a new snapshot for %s/%s.",
            owner,
            repo
        )

        manifest = Manifest(
            owner = owner,
            repo=repo,
            params=params,
            status="in_progress",
            started_at=datetime.now(timezone.utc)
        )

        save_manifest(snapshot_dir, manifest)

        return manifest, False

    # Validate existing snapshot identity
    if manifest.owner.lower() != owner.lower():
        raise ManifestCorruptError(
            "Manifest owner does not match its snapshot directory."
        )

    if manifest.repo.lower() != repo.lower():
        raise ManifestCorruptError(
            "Manifest repository does not match its snapshot directory."
        )

    # Validate request parameters
    existing_params = manifest.params.model_dump()
    requested_params = params.model_dump()

    different_fields = [
        field
        for field in existing_params
        if existing_params[field] != requested_params[field]
    ]

    if different_fields:
        fields = ", ".join(different_fields)

        raise SnapshotMismatchError(
            f"Snapshot request parameters differ in: {fields}. "
            "Use --refresh to create a new snapshot."
        )

    # Verify existing pages before resuming
    verify_pages(
        snapshot_dir,
        manifest.last_completed_page,
        is_complete=(manifest.status == "complete")
    )

    # Nothing to download if the snapshot is already complete
    if manifest.status == "complete":
        logger.info(
            "Snapshot for %s/%s is already complete. Skipping ingestion.",
            owner,
            repo
        )
        return manifest, True

    return manifest, False


# Defines the workflow under different conditions
def ingest_issues(
        client: GitHubClient,
        root: Path,
        owner: str,
        repo: str,
        params: RequestParams,
        *,
        refresh: bool = False,
        refresh_confirmed: bool = False
) -> Path:

    # Validate arguments before performing any side effects
    if refresh_confirmed and not refresh:
        raise ValueError(
            "refresh_confirmed requires refresh=True. "
            "How did you even manage to get this error?"
        )

    snapshot_dir = snapshot_path(root, owner, repo)

    cleanup_temp_files(snapshot_dir)

    manifest, already_complete = _prepare_manifest(
        root,
        snapshot_dir,
        owner,
        repo,
        params,
        refresh=refresh,
        refresh_confirmed=refresh_confirmed
    )

    if already_complete:
        return snapshot_dir

    # Download and persist remaining pages
    try:
        _resume_ingestion(
            client,
            snapshot_dir,
            owner,
            repo,
            params,
            manifest
        )

    except Exception as exc:
        manifest.last_error = f"{type(exc).__name__}: {exc}"

        try:
            save_manifest(snapshot_dir, manifest)

        except Exception:
            logger.exception(
                "Failed to save manifest after ingestion failure."
            )

        raise

    # Finalize the snapshot
    manifest.status = "complete"
    manifest.completed_at = datetime.now(timezone.utc)
    manifest.last_error = None

    try:
        save_manifest(snapshot_dir, manifest)

    except Exception as exc:
        manifest.status = "in_progress"
        manifest.completed_at = None
        manifest.last_error = f"{type(exc).__name__}: {exc}"

        try:
            save_manifest(snapshot_dir, manifest)

        except Exception:
            logger.exception(
                "Failed to save manifest after finalization failure."
            )

        raise

    logger.info(
        "Successfully completed issue ingestion for %s/%s. "
        "Total pages: %d",
        owner,
        repo,
        manifest.last_completed_page
    )

    return snapshot_dir