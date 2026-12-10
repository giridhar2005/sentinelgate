from __future__ import annotations

import hashlib

import pytest

from scripts import prepare_embedding_model as provisioning
from sentinelgate.services import embedding_contract


def test_provisioning_validates_files_before_updating_the_cache_ref(tmp_path, monkeypatch):
    snapshot = tmp_path / "repository" / "snapshots" / provisioning.MODEL_REVISION
    snapshot.mkdir(parents=True)
    model_file = snapshot / "model.onnx"
    model_file.write_bytes(b"incorrect artifact")
    refs_dir = snapshot.parent.parent / "refs"
    refs_dir.mkdir()
    main_ref = refs_dir / "main"
    main_ref.write_text("old-revision")

    def fake_snapshot(repository, *, revision, cache_dir, allow_patterns, local_files_only, token):
        assert repository == provisioning.MODEL_REPOSITORY
        assert revision == provisioning.MODEL_REVISION
        assert cache_dir == tmp_path
        assert allow_patterns == [model_file.name]
        assert local_files_only and token is False
        return str(snapshot)

    expected = b"verified artifact"
    files = {model_file.name: hashlib.sha256(expected).hexdigest()}
    monkeypatch.setattr(provisioning, "MODEL_FILES", files)
    monkeypatch.setattr(embedding_contract, "MODEL_FILES", files)
    monkeypatch.setattr(provisioning, "snapshot_download", fake_snapshot)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        provisioning.prepare_model(tmp_path, offline=True)
    assert main_ref.read_text() == "old-revision"

    model_file.write_bytes(expected)
    assert provisioning.prepare_model(tmp_path, offline=True) == snapshot
    assert main_ref.read_text() == provisioning.MODEL_REVISION
