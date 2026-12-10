"""Plot Phase 4A-R development frontiers and paired disagreement by subject."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

from research.routing.plot_evaluation import save


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--development", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    data = json.loads(args.development.read_bytes())
    if data["scope"] != "historical_development_descriptive_no_new_fit":
        cli.error("Expected the Phase 4A-R development-only report.")
    matplotlib.rcParams["svg.hashsalt"] = "sentinelgate-phase4ar"
    figure, (frontier_axis, subject_axis) = plt.subplots(
        1, 2, figsize=(12, 5.6), layout="constrained"
    )
    rows = data["counts"]["validation"]
    oracle = data["oracle_frontier"]
    costs = oracle["cost_ns_total_by_successive_accepted"]
    frontier_axis.plot(
        [cost / rows / 1e6 for cost in costs],
        [(oracle["first_accepted"] + i) / rows for i in range(len(costs))],
        color="#7d5298",
        label="Exact oracle (outcome access)",
    )
    policies = data["policy"]
    mixture = [policy for name, policy in policies.items() if name.startswith("fixed_cheap_")]
    mixture.sort(key=lambda policy: policy["cost_usd_per_1000"])
    frontier_axis.plot(
        [policy["cost_usd_per_1000"] for policy in mixture],
        [policy["quality"] for policy in mixture],
        color="#555f6a",
        marker=".",
        label="Fixed mixtures (seed expectation)",
    )
    for name, label, color, marker in (
        ("original_calibrated_operating_point", "Original frozen policy", "#a84c28", "X"),
        ("seeded_fixed_25", "Original mixture seed", "#555f6a", "D"),
        (
            "frozen_cheap_probability_at_25pct_quota",
            "Cheap confidence at 25% quota",
            "#a84c28",
            "o",
        ),
        (
            "frozen_incremental_score_at_25pct_quota",
            "Predicted benefit at 25% quota",
            "#08758a",
            "s",
        ),
        ("subject_prior_at_25pct_quota", "Subject prior at 25% quota", "#295a28", "^"),
    ):
        point = policies[name]
        frontier_axis.scatter(
            point["cost_usd_per_1000"], point["quality"], color=color, marker=marker, label=label
        )
    frontier_axis.set(xlabel="Estimated USD per 1,000 requests", ylabel="Exact-match accuracy")
    frontier_axis.yaxis.set_major_formatter(PercentFormatter(1))
    frontier_axis.grid(alpha=0.22)
    frontier_axis.legend(loc="best", fontsize=8)

    slices = data["by_subject"]
    subjects = sorted(
        slices,
        key=lambda s: (
            (slices[s]["C_strong_only"] - slices[s]["B_cheap_only"]) / sum(slices[s].values())
        ),
    )
    indices = list(range(len(subjects)))
    for metric, shift, label, color in (
        ("B_cheap_only", -0.18, "9B only correct", "#08758a"),
        ("C_strong_only", 0.18, "27B only correct", "#a84c28"),
    ):
        subject_axis.barh(
            [i + shift for i in indices],
            [slices[subject][metric] / sum(slices[subject].values()) for subject in subjects],
            height=0.35,
            color=color,
            label=label,
        )
    subject_axis.set_yticks(
        indices, labels=[f"{subject} ({sum(slices[subject].values())})" for subject in subjects]
    )
    subject_axis.set(xlabel="Share of subject requests")
    subject_axis.xaxis.set_major_formatter(PercentFormatter(1))
    subject_axis.legend(loc="lower right", fontsize=8)
    subject_axis.grid(axis="x", alpha=0.22)
    figure.suptitle(f"Development replay · {rows:,} paired validation requests")
    save(figure, args.output)


if __name__ == "__main__":
    main()
