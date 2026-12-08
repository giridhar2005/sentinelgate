"""Package version shared by the CLI and serving surfaces."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tomllib import loads

try:
    __version__ = version("sentinelgate")
except PackageNotFoundError:
    # Support importing directly from an unpackaged source checkout.
    project_file = Path(__file__).resolve().parents[1] / "pyproject.toml"
    __version__ = loads(project_file.read_text(encoding="utf-8"))["project"]["version"]
