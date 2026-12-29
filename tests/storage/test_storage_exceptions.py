from patchpilot.storage.errors import (
    StorageError,
    ManifestCorruptError,
    SnapshotCorruptError,
    SnapshotMismatchError,
    RefreshConfirmationRequiredError,
    UnsafeSnapshotDeletionError
)


def test_all_storage_errors_inherit_from_storage_error():
    assert issubclass(ManifestCorruptError, StorageError)
    assert issubclass(SnapshotCorruptError, StorageError)
    assert issubclass(SnapshotMismatchError, StorageError)
    assert issubclass(RefreshConfirmationRequiredError, StorageError)
    assert issubclass(UnsafeSnapshotDeletionError, StorageError)