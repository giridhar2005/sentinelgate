from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from research.routing import phase4ar
from research.routing.consolidation import (
    CohortIdentity,
    align,
    analytic_mixture_deltas,
    archived_grid,
    effective_size,
    envelope_summary,
    plan,
    protect_frozen,
    read_json,
    verify_manifest,
)
from research.routing.dataset import file_sha256
from research.routing.evidence_ledger import (
    Claim,
    Ledger,
    comparable_pareto,
    source,
    verify_ledger,
)
from research.routing.features import ENGINEERED_FIELDS, RoutingPrompt
from research.routing.generalization import (
    failure_groups,
    feature_blocks,
    format_probe,
    interaction,
)


def test_cohort_requires_order_price_and_group_integrity() -> None:
    ids, groups = ["x", "y", "z"], ["b", "b", "c"]
    base = CohortIdentity.verified(ids, groups, np.array([0, 0, 1]), "p")
    assert base.groups == 2
    assert base != CohortIdentity.verified(ids, groups, np.array([0, 0, 1]), "future-prices")
    assert base != CohortIdentity.verified(ids[::-1], groups, np.array([0, 0, 1]), "p")
    with pytest.raises(ValueError, match="crossed"):
        CohortIdentity.verified(ids, groups, np.array([0, 1, 1]), "p")
    with pytest.raises(ValueError, match="Incomplete"):
        CohortIdentity.verified(ids, groups, np.array([0.0, 0.0, np.nan]), "p")
    with pytest.raises(ValueError, match="align"):
        align({"requests": ids, "groups": groups[::-1]}, ids, groups)


def test_archived_strong_share_is_reversed_before_comparison() -> None:
    shares = (0.0, 0.25, 0.75, 1.0)
    strong = [[0.0, 0.2, 0.7, 1.0]]
    got = archived_grid({"actions": strong}, 1, shares, shares, source_is_strong=True)
    np.testing.assert_array_equal(got, [[1.0, 0.7, 0.2, 0.0]])
    with pytest.raises(ValueError, match="disagree"):
        archived_grid({"actions": strong}, 1, (0.0, 0.2, 0.8, 1.0), shares, source_is_strong=True)
    with pytest.raises(ValueError, match="probabilities"):
        archived_grid(
            {"actions": [[0.0, np.nan, 0.7, 1.0]]}, 1, shares, shares, source_is_strong=True
        )


def test_envelope_keeps_unreachable_cost_draws_in_denominator() -> None:
    q = np.array([np.nan, 0.01, 0.03, 0.02])
    c = np.array([0.1, np.nan, -0.2, 0.0])
    outcome = envelope_summary(q, c)
    assert outcome["quality_infeasible"] == outcome["cost_infeasible"] == 1
    assert outcome["fraction_all_draws_reaches_quality"] == 0.75
    assert outcome["fraction_all_draws_reaches_quality_and_cost_at_most_e0"] == 0.5
    assert outcome["cost_delta_paired_95_if_feasible"] == pytest.approx([-0.19, 0.095])
    assert envelope_summary(q, np.full(4, np.nan))["cost_delta_paired_95_if_feasible"] is None
    with pytest.raises(ValueError, match="aligned"):
        envelope_summary(q, np.full(4, np.inf))


def test_group_size_and_cluster_variance_match_hand_calculation() -> None:
    rows = np.array([1, 1, -2, 0])
    evidence = effective_size(("a", "a", "b", "c"), rows)
    assert evidence["perfect_within_group_correlation_effective_size"] == pytest.approx(16 / 6)
    # Cluster sums are 2, -2, 0. Row-level variance of the mean is 6 / (3 * 4).
    assert evidence["group_variance_of_mean"] == pytest.approx(0.75)
    assert evidence["iid_variance_of_mean"] == pytest.approx(0.5)
    assert evidence["variance_equivalent_rows"] == pytest.approx(8 / 3)
    with pytest.raises(ValueError, match="finite"):
        effective_size(("a", "b"), np.array([0, np.nan]))


def test_analytic_mixture_handles_reversed_endpoints_and_unreachable_targets() -> None:
    quality, cost = analytic_mixture_deltas(
        np.array(
            [
                [0.75, 0.50, 3, 1, 0.70, 2],
                [0.75, 0.75, 1, 3, 0.75, 2],
                [0.25, 0.50, 1, 3, 0.75, 2],
            ]
        )
    )
    np.testing.assert_allclose(quality, [0.075, 0.0, 0.375])
    np.testing.assert_allclose(cost, [-0.6, -1.0, np.nan], equal_nan=True)


@given(st.lists(st.floats(-100, 100, allow_nan=False), min_size=2, max_size=40))
def test_singletons_reduce_to_iid_variance(rows: list[float]) -> None:
    marked = effective_size(tuple(map(str, range(len(rows)))), np.asarray(rows))
    assert marked["perfect_within_group_correlation_effective_size"] == len(rows)
    assert marked["iid_variance_of_mean"] == pytest.approx(marked["group_variance_of_mean"])


def test_factorial_contrast_and_feasibility_are_cell_specific() -> None:
    out = interaction(np.array([[10, 13, 17, 25], [10, 12, np.nan, 31], [30, 31, 40, 48]]), 5)
    assert out["scale_without_form"]["point"] == 3
    assert out["interaction"]["point"] == 5
    assert out["interaction"]["infeasible_draws"] == 1
    assert out["scale_without_form"]["infeasible_draws"] == 0
    assert out["interaction"]["paired_familywise_percentile_interval"] == [7.0, 7.0]
    assert out["scale_without_form"]["paired_familywise_percentile_interval"] == [1.005, 1.995]
    with pytest.raises(ValueError, match="four factorial"):
        interaction(np.zeros((3, 3)), 5)


def test_engineered_blocks_partition_the_reference_coordinates() -> None:
    blocks = feature_blocks(plan().scale_feature_fields)
    assert not len(blocks["intercept"])
    assert not np.intersect1d(blocks["scale"], blocks["form"]).size
    np.testing.assert_array_equal(np.union1d(blocks["scale"], blocks["form"]), blocks["full"])
    assert "choices" in {ENGINEERED_FIELDS[i] for i in blocks["scale"]}
    with pytest.raises(ValueError, match="distinct"):
        feature_blocks(("choices", "choices"))


def test_format_probes_preserve_content_and_skip_noncanonical_cases() -> None:
    p = RoutingPrompt("First line\nSecond line", ("One", "Two"))
    crlf = format_probe(p, "lf_to_crlf")
    spaced = format_probe(p, "option_suffix_space")
    assert crlf is not None and crlf.question.splitlines() == p.question.splitlines()
    assert spaced is not None and tuple(s.strip() for s in spaced.options) == p.options
    assert format_probe(crlf, "lf_to_crlf") is None
    assert format_probe(spaced, "option_suffix_space") is None
    assert format_probe(RoutingPrompt("Q?", ("`x`", "text")), "option_suffix_space") is None


def test_repeated_harm_does_not_merge_downgrade_and_escalation() -> None:
    assert failure_groups(
        ("x", "x", "y", "y", "z", "z"),
        np.array([1, 1, -1, 1, 1, 1]),
        np.array([0, 0, 1, 0, 0, 0.5]),
        2,
    ) == {
        "repeat_groups": 3,
        "at_least_two_disagreements": 3,
        "same_harmful_action_at_least_twice": 1,
        "same_harmful_action_on_all_disagreements": 1,
    }


def test_development_loader_never_queries_quarantined_outcomes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    accessed = []

    def read_partition(dataset: Path, manifest: dict[str, str], label: str) -> list[object]:
        accessed.append(label)
        return [SimpleNamespace(group_id=label)]

    monkeypatch.setattr(phase4ar, "validate_prepared", lambda dataset: {})
    monkeypatch.setattr(phase4ar, "load_split", read_partition)
    phase4ar.cohort(tmp_path)
    assert accessed == ["train", "validation"]
    monkeypatch.setattr(
        phase4ar, "load_split", lambda *args: [SimpleNamespace(group_id="same-duplicate")]
    )
    with pytest.raises(ValueError, match="shared group"):
        phase4ar.cohort(tmp_path)


def test_frozen_files_and_archive_metadata_detect_tampering(tmp_path: Path) -> None:
    config = plan()
    original = protect_frozen(config)
    names = tuple(original)
    changed = {}
    for name, attr in zip(
        names,
        ("fresh_protocol_sha256", "fresh_candidate_sha256", "dataset_manifest_sha256"),
        strict=True,
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True)
        path.write_text(name)
        changed[attr] = file_sha256(path)
    local = config.model_copy(update=changed)
    assert protect_frozen(local, tmp_path) != original
    (tmp_path / names[0]).write_text("modified")
    with pytest.raises(ValueError, match="Frozen"):
        protect_frozen(local, tmp_path)
    payload = tmp_path / "small.json"
    payload.write_text('{"result": 1}')
    manifest = tmp_path / "SHA256SUMS"
    manifest.write_text(f"{file_sha256(payload)}  small.json\n")
    verify_manifest(tmp_path)
    assert read_json(payload) == {"result": 1}
    payload.write_text('{"result": 2}')
    with pytest.raises(ValueError, match="Invalid archived evidence"):
        verify_manifest(tmp_path)


def test_ledger_checks_hashes_and_forbids_duplicate_or_promoted_claims(tmp_path: Path) -> None:
    payload = tmp_path / "a.json"
    payload.write_text("{}")
    claim = Claim(
        experiment_id="test",
        dataset_revision="pinned",
        cohort="full",
        requests=2,
        groups=2,
        representation="engineered",
        model_configuration={},
        objective="risk",
        quality=0.5,
        estimated_usd_per_1000=0.3,
        effect={},
        computation={},
        reproducibility="test",
        limitations=("small example",),
        status="inconclusive",
        evidence=(source(payload, tmp_path),),
    )
    ledger = Ledger(
        schema_version=1,
        prices="a",
        historical_frozen_sha256={},
        cohort_contracts={},
        claims=(claim,),
        descriptive_matched_benchmark_pareto={},
    )
    assert Ledger.model_validate_json(ledger.model_dump_json()) == ledger
    verify_ledger(ledger, tmp_path)
    with pytest.raises(ValueError, match="Duplicate experiment"):
        verify_ledger(ledger.model_copy(update={"claims": (claim, claim)}), tmp_path)
    with pytest.raises(ValidationError):
        Claim.model_validate({**claim.model_dump(), "promotion_eligible": True})
    payload.write_text('{"transplanted": true}')
    with pytest.raises(ValueError, match="checksum"):
        verify_ledger(ledger, tmp_path)

    measurement = {
        "concurrent_max_fold_p95_ms": {"16": 1.0},
        "peak_rss_bytes": 400,
        "artifact_bytes_shared": 10,
    }
    timed = claim.model_copy(
        update={
            "computation": {
                "measurement_id": "r5-stage-and-worker-waves",
                "initial": measurement,
                "repeat": measurement,
            }
        }
    )
    worse = timed.model_copy(update={"experiment_id": "worse", "quality": 0.4})
    alien = claim.model_copy(update={"experiment_id": "new", "quality": 0.8})
    small = timed.model_copy(update={"experiment_id": "small", "cohort": "dense_matched"})
    scope = comparable_pareto((timed, worse, alien, small))["r5-stage-and-worker-waves"]["rows"]
    assert scope["test"]["nondominated"]
    assert scope["test"]["nondominated_quality_cost_latency"]
    assert not scope["worse"]["nondominated"]
    assert "new" not in scope
    assert "small" not in scope
