"""Normalize a setuptools source archive using SOURCE_DATE_EPOCH."""

from __future__ import annotations

import argparse
import gzip
import os
import tarfile
import tempfile
from pathlib import Path


def normalize_sdist(path: Path, epoch: int) -> None:
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        normalized = Path(work) / path.name
        with (
            tarfile.open(path, "r:gz") as source,
            normalized.open("wb") as output,
            gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=epoch) as compressed,
            tarfile.open(fileobj=compressed, mode="w") as archive,
        ):
            for member in sorted(source, key=lambda entry: entry.name):
                member.mtime = epoch
                member.uid = member.gid = 0
                member.uname = member.gname = ""
                member.mode = 0o755 if member.isdir() or member.mode & 0o111 else 0o644
                member.pax_headers = {}
                if member.isfile():
                    content = source.extractfile(member)
                    assert content is not None
                    with content:
                        archive.addfile(member, content)
                else:
                    archive.addfile(member)
        normalized.replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    normalize_sdist(args.archive, int(os.environ["SOURCE_DATE_EPOCH"]))
