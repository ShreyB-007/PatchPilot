# Defining the errors
class StorageError(Exception):
    pass

class ManifestCorruptError(StorageError):
    pass

class SnapshotCorruptError(StorageError):
    pass

class SnapshotMismatchError(StorageError):
    pass

class RefreshConfirmationRequiredError(StorageError):
    pass

class UnsafeSnapshotDeletionError(StorageError):
    pass