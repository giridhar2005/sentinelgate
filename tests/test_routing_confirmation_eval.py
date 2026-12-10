import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from research.routing.allocation_power import SLICES
from research.routing.confirmation_eval import (
    Arm,
    align_ids,
    analysis,
    arm_bounds,
    frozen_scorer,
    run,
)
from research.routing.confirmation_power import (
    clustered_discordance,
    design_effect,
    paired_variance,
    planning_point,
    simulate,
)
from research.routing.dataset import TokenPrice
from research.routing.paired_math import grouped_mean_draws


def test_paired_variance_and_unequal_cluster_sizes() -> None:
    assert paired_variance(0.3, 0.1) == pytest.approx(0.29)
    assert design_effect([2, 4], 0.3) == pytest.approx(1.7)
    assert design_effect([2, 4], 0.0) == 1
    assert planning_point(0.01, 0.0, 5000, 0.05, 0.90)["power"] is None
    with pytest.raises(ValueError):
        paired_variance(0.0, 0.1)
    with pytest.raises(ValueError):
        planning_point(0.02, 0.2, 1000, 0.0, 0.90)


def test_power_against_closed_form_and_simulation() -> None:
    # At a gap of 1.64485 standard errors, a one-sided 5% test has 50% power.
    gap = 0.01644853626951472
    point = planning_point(gap, 0.1, 1000, 0.05, 0.90)
    assert point["power"] == pytest.approx(0.5)
    first = simulate(gap, 0.1, 1000, 0.05, 39, 20_000)
    assert first == simulate(gap, 0.1, 1000, 0.05, 39, 20_000)
    assert first["mc_95_low"] < 0.5 < first["mc_95_high"]


def test_discrete_simulation_has_expected_cluster_variance_effect() -> None:
    independent = clustered_discordance([2] * 1500, 0, 0.04, 0.2, 0.01, 0.05, seed=49, draws=20_000)
    shared = clustered_discordance([2] * 1500, 1, 0.04, 0.2, 0.01, 0.05, seed=49, draws=20_000)
    assert independent["simulated_power"] > shared["simulated_power"]
    assert abs(shared["simulated_power"] - shared["normal_power"]) < 0.025


def test_missing_and_operational_failure_have_different_bounds() -> None:
    price = TokenPrice(input=1, output=2)
    missing = Arm(
        status="missing", correct=None, input_tokens=None, output_tokens=None, retries=None
    )
    failure = Arm(
        status="operational_failure", correct=False, input_tokens=4, output_tokens=2, retries=1
    )
    assert arm_bounds(missing, price, 10) == (0, 1, 0, 10)
    assert arm_bounds(failure, price, 10) == (0, 0, 8, 8)
    with pytest.raises(ValueError):
        arm_bounds(failure, price, 7)
    with pytest.raises(ValueError):
        align_ids(["a", "b"], ["a", "a"])


def test_identical_paired_rows_have_hand_computable_gates() -> None:
    groups = [f"g{i}" for i in range(12)]
    subjects = np.asarray(SLICES * 2)
    routes = np.zeros((12, 2))
    # For each request cheap wins at cost 1 and strong fails at cost 4.
    bounds = np.broadcast_to([[1, 1, 1, 1], [0, 0, 4, 4]], (12, 2, 4)).copy()
    found = analysis(groups, subjects, routes, bounds, seed=50, draws=200)
    assert found["passed"]
    assert found["checks"]["strong_absolute"]["tested_lower_bounds"] == [1, 1]
    assert found["checks"]["strong_spend"]["ratio_point_bounds"] == [0.25, 0.25]
    assert found["checks"]["mixture_spend"]["ratio_point_bounds"] == [1 / 3.25, 1 / 3.25]
    assert found == analysis(groups, subjects, routes, bounds, seed=50, draws=200)
    bounds[:, 0] = [0, 1, 0, 8]
    uncertain = analysis(groups, subjects, routes, bounds, seed=50, draws=200)
    assert not uncertain["passed"]
    assert uncertain["matched_mixture"]["status"] == "unavailable_with_missing_arms"


def test_trusted_release_required_before_outcome_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    receipt = tmp_path / "release.json"
    receipt.write_text(json.dumps({"authorized_to_score": False}))
    opened = []
    original = Path.open

    def tracked(path: Path, *args, **kwargs):
        opened.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", tracked)
    restricted = tmp_path / "restricted.jsonl"
    digest = hashlib.sha256(receipt.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        run(receipt, digest, restricted, restricted, restricted, restricted, restricted)
    assert restricted not in opened
    assert frozen_scorer().parameter_count == 13


def test_sealed_runner_replays_synthetic_pairs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_routing_independent_intake import manifest

    from research.routing import confirmation_eval as executor

    def save(name: str, content: bytes) -> tuple[Path, str]:
        path = tmp_path / name
        path.write_bytes(content)
        return path, hashlib.sha256(content).hexdigest()

    def encoded(value) -> bytes:
        return json.dumps(value).encode()

    def lines(records) -> bytes:
        return b"\n".join(map(encoded, records)) + b"\n"

    sample = manifest()
    markers = np.repeat([*SLICES, "other"], [200, 400, 400, 200, 200, 2400, 1200])
    sample["requests"] = [
        dict(
            request_id=f"r{i}", duplicate_group=f"g{i}", subject=str(subject), source_id="source-a"
        )
        for i, subject in enumerate(markers)
    ]
    prompt, prompt_sha = save(
        "prompts",
        lines(
            dict(request_id=r["request_id"], question="Example?", options=["A", "B"])
            for r in sample["requests"]
        ),
    )
    result = dict(status="scored", correct=True, input_tokens=1, output_tokens=0, retries=0)
    outcomes, outcomes_sha = save(
        "outcomes",
        lines(
            dict(request_id=r["request_id"], cheap=result, strong=result)
            for r in reversed(sample["requests"])
        ),
    )
    contract, contract_sha = save(
        "contract",
        encoded(
            dict(
                cheap=dict(input=1, output=1),
                strong=dict(input=4, output=4),
                cheap_cap_ns=10,
                strong_cap_ns=10,
                scorer_sha256="d" * 64,
            )
        ),
    )
    sample["scoring_and_price_contract_sha256"] = contract_sha
    overlap, overlap_sha = save(
        "overlap",
        encoded(
            {
                "status": "label_blind_screen_only",
                "assignments": {
                    r["request_id"]: {
                        "group_id": hashlib.sha256(r["duplicate_group"].encode()).hexdigest(),
                        "exclusions": [],
                    }
                    for r in sample["requests"]
                },
            }
        ),
    )
    sample["overlap_review_sha256"] = overlap_sha
    manifest_file, manifest_sha = save("manifest", encoded(sample))
    fields = executor.Release.model_fields.keys()
    release = {key: value for key, value in sample.items() if key in fields}
    source = Path(executor.__file__)
    release.update(
        authorized_to_score=True,
        cohort_manifest_sha256=manifest_sha,
        prompts_sha256=prompt_sha,
        outcomes_sha256=outcomes_sha,
        evaluator_sha256=executor.file_sha256(source),
        inference_scorer_sha256=executor.file_sha256(source.with_name("nonlinear_model.py")),
    )
    receipt, sha = save("release", encoded(release))

    def small_bootstrap(groups, values, *, seed, draws):
        return grouped_mean_draws(groups, values, seed=seed, draws=32)

    monkeypatch.setattr(executor, "grouped_mean_draws", small_bootstrap)
    report = run(receipt, sha, manifest_file, overlap, prompt, contract, outcomes)
    assert report["requests"] == 5000
    assert not report["statistical_pass_both_seeds"]
    assert report["secondary"]["complete_pairs"] == 5000
    assert report["operational_counts"]["strong"]["scored"] == 5000
    with pytest.raises(ValueError, match="approved SHA-256"):
        run(receipt, "0" * 64, manifest_file, overlap, prompt, contract, outcomes)


def test_overlap_components_cannot_be_split_or_partly_quarantined() -> None:
    from test_routing_independent_intake import manifest

    from research.routing.confirmation_eval import verify_overlap
    from research.routing.independent_intake import Intake

    data = manifest()
    data["requests"].append({**data["requests"][0], "request_id": "row-b", "duplicate_group": "g2"})
    intake = Intake.model_validate(data)
    assignments = {key: {"group_id": "a" * 64, "exclusions": []} for key in ("row-a", "row-b")}
    report = {"status": "label_blind_screen_only", "assignments": assignments}
    with pytest.raises(ValueError, match="split across"):
        verify_overlap(intake, json.dumps(report).encode())
    assignments["row-b"]["exclusions"] = ["historical_lineage"]
    with pytest.raises(ValueError, match="retains a quarantined component"):
        verify_overlap(intake, json.dumps(report).encode())
