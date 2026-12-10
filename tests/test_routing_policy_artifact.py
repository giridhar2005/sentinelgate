from __future__ import annotations

import hashlib
import json
from pathlib import Path
from time import monotonic

import numpy as np
import pytest

from research.routing.calibration import calibrated
from research.routing.evaluate import predictors
from research.routing.features import RoutingPrompt, engineered
from research.routing.policy_artifact import MAX_ARTIFACT_BYTES, Decision, load_policy
from research.routing.verify_policy import export

STUDY = Path(__file__).parents[1] / "research/routing/artifacts/mmlu-prox-en-v1"
EVALUATION = STUDY / "evaluation"
POLICY = STUDY / "policy/policy.json"
PROMPT = RoutingPrompt("Which number is prime?", ("4", "7", "9", "12"))


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_committed_policy_roundtrips_and_matches_reference() -> None:
    raw = POLICY.read_bytes()
    expected_sha, name = (POLICY.parent / "SHA256SUMS").read_text().splitlines()[0].split()
    assert name == POLICY.name
    policy = load_policy(POLICY, expected_sha)
    plan = EVALUATION / "frozen-plan.json"
    assert policy == export(plan, EVALUATION / "heldout.json.gz")
    assert raw == (policy.model_dump_json(indent=2) + "\n").encode()
    values = engineered(PROMPT)[None, :]
    maps = json.loads(plan.read_bytes())["calibrators"]
    expected = {
        model: float(calibrated(candidate.logits(values), **maps[model])[0])
        for model, candidate in predictors().items()
    }
    assert policy.probabilities(PROMPT) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ('{"schema_version":1,"schema_version":1}', "Duplicate"),
        ('{"schema_version":true}', "integer"),
        (" " * (MAX_ARTIFACT_BYTES + 1), "size limit"),
    ],
)
def test_policy_rejects_malformed_input(tmp_path: Path, change: str, expected: str) -> None:
    file = tmp_path / "policy.json"
    file.write_text(change)
    with pytest.raises(ValueError, match=expected):
        load_policy(file, digest(file.read_bytes()))


@pytest.mark.parametrize("field", ("feature_fields", "scale", "weights", "threshold"))
def test_policy_rejects_invalid_numeric_and_feature_shapes(tmp_path: Path, field: str) -> None:
    sample = json.loads(POLICY.read_bytes())
    if field == "feature_fields":
        sample[field].reverse()
    elif field == "scale":
        sample["predictors"][0][field][0] = 0
    elif field == "weights":
        sample["predictors"][0][field][0] = float("inf")
    else:
        sample[field] = 1.1
    file = tmp_path / "policy.json"
    file.write_text(json.dumps(sample))
    with pytest.raises(ValueError):
        load_policy(file, digest(file.read_bytes()))


def test_recommendation_preserves_eligibility_deadline_and_fallback(tmp_path: Path) -> None:
    data = POLICY.read_bytes()
    policy = load_policy(POLICY, digest(data))
    cheap, strong = (predictor.model_id for predictor in policy.predictors)
    assert strong == policy.strong_model
    deadline = monotonic() + 10
    assert policy.propose(None, frozenset({strong}), deadline=deadline) == Decision("fallback")
    assert policy.propose(PROMPT, frozenset({"other"}), deadline=deadline) == Decision("fallback")
    assert policy.propose(PROMPT, frozenset({strong}), deadline=monotonic()) == Decision("fallback")
    too_long = RoutingPrompt("a" * 16_385, PROMPT.options)
    assert policy.propose(too_long, frozenset({strong}), deadline=deadline) == Decision("fallback")
    denied = frozenset({cheap})
    strict = policy.model_copy(update={"threshold": 1.0})
    assert strict.propose(PROMPT, denied, deadline=deadline) == Decision("abstain")
    assert strict.propose(PROMPT, frozenset({strong}), deadline=deadline) == Decision(
        "escalate", strong
    )
    permissive = policy.model_copy(update={"threshold": 0.0})
    assert permissive.propose(PROMPT, frozenset({strong}), deadline=deadline) == Decision(
        "recommend", strong
    )
    tampered = tmp_path / "tampered.json"
    tampered.write_bytes(data + b"\n")
    with pytest.raises(ValueError, match="checksum mismatch"):
        load_policy(tampered, digest(data))


def test_probability_at_extreme_logits_is_finite() -> None:
    policy = load_policy(POLICY, digest(POLICY.read_bytes()))
    predictor = policy.predictors[0]
    values = (0.0,) * len(predictor.mean)
    for sign in (1.0, -1.0):
        extreme = predictor.model_copy(
            update={"calibration_slope": 0.0, "calibration_intercept": sign * 1e12}
        )
        probability = extreme.probability(values)
        assert np.isfinite(probability)
        assert probability == (1 if sign > 0 else 0)
