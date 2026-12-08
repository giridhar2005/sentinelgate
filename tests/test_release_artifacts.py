from __future__ import annotations

import io
import tarfile

from scripts.normalize_sdist import normalize_sdist


def test_normalize_sdist_removes_host_metadata_and_preserves_contents(tmp_path):
    source_files = {
        "package/pyproject.toml": b"[build-system]\n",
        "package/README.md": b"# Package",
    }
    first = tmp_path / "first.tar.gz"
    second = tmp_path / "second.tar.gz"

    for source, timestamp, owner, filenames in (
        (first, 100, 10, source_files),
        (second, 200, 20, reversed(source_files)),
    ):
        with tarfile.open(source, "w:gz") as archive:
            for filename in filenames:
                content = source_files[filename]
                member = tarfile.TarInfo(filename)
                member.size = len(content)
                member.mtime = timestamp
                member.uid = owner
                member.pax_headers = {"mtime": str(timestamp)}
                archive.addfile(member, io.BytesIO(content))
        normalize_sdist(source, epoch=42)

    assert first.read_bytes() == second.read_bytes()
    with tarfile.open(first) as result:
        for member in result.getmembers():
            assert member.mtime == 42
            assert member.uid == member.gid == 0
            extracted = result.extractfile(member)
            assert extracted is not None
            with extracted:
                assert extracted.read() == source_files[member.name]
