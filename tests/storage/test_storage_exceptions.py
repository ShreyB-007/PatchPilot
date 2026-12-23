from patchpilot.storage.errors import (
    StorageError,
    ManifestCorruptError,
    SnapshotCorruptError
)


def test_all_storage_errors_inherit_from_storage_error():
    assert issubclass(ManifestCorruptError, StorageError)
    assert issubclass(SnapshotCorruptError, StorageError)