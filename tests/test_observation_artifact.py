from pathlib import Path

import pytest

from sentinelgate.services.observation_artifact import (
    CANDIDATE_SHA256,
    MAX_ARTIFACT_BYTES,
    load_artifact,
)

CANDIDATE = Path("research/routing/artifacts/phase4br4/candidate.json")


def test_frozen_candidate_is_the_only_authorized_artifact(tmp_path: Path) -> None:
    candidate = load_artifact(CANDIDATE, CANDIDATE_SHA256)
    assert len(candidate.model.coefficients) == 13
    with pytest.raises(ValueError, match="allowlist"):
        load_artifact(CANDIDATE, "0" * 64)
    replaced = tmp_path / "replaced.json"
    replaced.write_bytes(
        CANDIDATE.read_bytes().replace(b'"schema_version":1', b'"schema_version":2')
    )
    with pytest.raises(ValueError, match="checksum"):
        load_artifact(replaced, CANDIDATE_SHA256)
    replaced.write_bytes(b"x" * (MAX_ARTIFACT_BYTES + 1))
    with pytest.raises(ValueError, match="size limit"):
        load_artifact(replaced, CANDIDATE_SHA256)


def test_cutoff_preserves_frozen_tie_probability() -> None:
    cutoff = load_artifact(CANDIDATE, CANDIDATE_SHA256).cutoffs[0]
    assert cutoff.decide(cutoff.score) == pytest.approx(0.7473432755849259)
    assert cutoff.decide(cutoff.score + 1e-12) == 1
    assert cutoff.decide(cutoff.score - 1e-12) == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("feature_schema", "other"),
        ("schema_version", 2),
        ("scale", [0] * 12),
        ("mean", [float("nan")] * 12),
        ("coefficients", [0] * 12),
    ],
)
def test_artifact_schema_rejects_invalid_parameters(field, value) -> None:
    import json

    from sentinelgate.services.observation_artifact import Artifact

    body = json.loads(CANDIDATE.read_bytes())["artifact"]
    target = body if field in body else body["model"]
    target[field] = value
    with pytest.raises(ValueError):
        Artifact.model_validate_json(json.dumps(body))
