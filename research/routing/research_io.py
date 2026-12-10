"""Write verified research outputs without replacing existing evidence."""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def publish_bytes(output: Path, data: bytes) -> None:
    with NamedTemporaryFile(dir=output.parent, prefix=".research-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            os.link(temporary, output)
        finally:
            temporary.unlink(missing_ok=True)


def publish_json(output: Path, report: object) -> None:
    data = json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    publish_bytes(output, data.encode())
