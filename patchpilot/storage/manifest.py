import json
from pathlib import Path
from typing import Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
    ValidationError
)

from patchpilot.storage.atomic import write_json_atomic

MANIFEST_FILENAME = "manifest.json"
SCHEMA_VERSION = 1

# Customizability options on how you want to print the data on disk
# Though it is recommended to keep the default settings
class RequestParams(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True
    )

    state: Literal["open", "closed", "all"] = "all"
    sort: Literal["created", "updated", "comments"] = "created"
    direction: Literal["asc", "desc"] = "asc"
    per_page: int = Field(default=100, ge=1, le=100)

    since: AwareDatetime | None = None


# Specifications on what data will be pulled from the API to the disk
class Manifest(BaseModel):

    model_config = ConfigDict(extra="forbid")
    schema_version: int = SCHEMA_VERSION

    owner: str = Field(min_length=1)
    repo: str = Field(min_length=1)

    params: RequestParams

    status: Literal["in_progress", "complete"] = "in_progress"

    started_at: AwareDatetime
    completed_at: AwareDatetime | None = None

    last_completed_page: int = Field(default=0, ge=0)
    last_error: str | None = None

    @model_validator(mode="after")
    def validate_completion_state(self):

        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported schema version: {self.schema_version}. "
                f"Expected {SCHEMA_VERSION}."
            )

        if self.status == "complete" and self.completed_at is None:
            raise ValueError("A completed manifest must have completed_at set.")
        
        if self.status == "in_progress" and self.completed_at is not None:
            raise ValueError("An in-progress manifest cannot have completed_at set.")

        if (
            self.completed_at is not None
            and self.completed_at < self.started_at
        ):
            raise ValueError("completed_at cannot be earlier than started_at.")
        
        return self


# Defining the error
class ManifestCorruptError(Exception):
    """Raised when an existing manifest cannot be read or validated."""


# Loading of the manifest and error handling
def load_manifest(snapshot_dir: Path) -> Manifest | None:

    manifest_path = Path(snapshot_dir) / MANIFEST_FILENAME

    try:
        raw_content = manifest_path.read_text(encoding="utf-8")

    except FileNotFoundError:
        return None
    
    except UnicodeDecodeError as e:
        raise ManifestCorruptError(
            f"Manifest contains invalid UTF-8: {manifest_path}. "
            "Use --refresh to create a new snapshot."
        ) from e


    try:
        data = json.loads(raw_content)

    except json.JSONDecodeError as e:
        raise ManifestCorruptError(
            f"Manifest contains invalid JSON: {manifest_path}. "
            "Use --refresh to create a new snapshot."
        ) from e

    try:
        return Manifest.model_validate(data)

    except ValidationError as e:
        raise ManifestCorruptError(
            f"Manifest is invalid or incompatible: {manifest_path}. "
            f"Validation details: {e}. "
            "Use --refresh to create a new snapshot."
        ) from e


# Writing the validated manifest to the disk atomically
def save_manifest(snapshot_dir: Path, manifest: Manifest) -> None:

    manifest_path = Path(snapshot_dir) / MANIFEST_FILENAME

    validated_manifest = Manifest.model_validate(manifest.model_dump())

    data = validated_manifest.model_dump(mode="json")

    write_json_atomic(manifest_path, data)