# Defining the errors
class StorageError(Exception):
    pass

class ManifestCorruptError(StorageError):
    pass

class SnapshotCorruptError(StorageError):
    pass