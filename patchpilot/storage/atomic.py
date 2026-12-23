import json
import os
import tempfile
from pathlib import Path


# Function to write the JSON output to the disk
def write_json_atomic(path: Path, data: object) -> None:

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    temp_path = None

    try: 
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix="tmp_",
            suffix=".tmp",
            delete=False
            ) as temp_file:

            temp_path = Path(temp_file.name)
            
            json.dump(data, temp_file, indent=2, ensure_ascii=False)
            temp_file.flush()

            # durable against process kill and most power loss
            # directory fsync intentionally skipped
            os.fsync(temp_file.fileno())

        os.replace(temp_path, path)

    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()