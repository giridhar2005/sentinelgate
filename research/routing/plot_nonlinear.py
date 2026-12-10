"""Render reproducible static figures for the nonlinear signed-benefit study."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np

matplotlib.use("Agg")
from matplotlib import pyplot as plt

LABELS = {
    "ridge": "Signed ridge",
    "polynomial": "Quadratic ridge",
    "exact": "Exact boosting",
    "histogram": "Histogram boosting",
    "regression": "MLP regression",
    "signed": "MLP signed",
    "joint": "MLP joint",
    "auxiliary": "MLP joint + auxiliary",
    "expected_mixture": "Analytic mixture",
    "subject": "Subject prior (privileged)",
}
COLORS = {
    "ridge": "#26384c",
    "polynomial": "#af5e29",
    "exact": "#0f7371",
    "histogram": "#637e24",
    "regression": "#b64e66",
    "signed": "#376ba6",
    "joint": "#7760a8",
    "auxiliary": "#936d3f",
    "expected_mixture": "#7a8794",
    "subject": "#854c75",
}


def read(path: Path) -> Any:
    return json.loads(path.read_bytes())


def layout(ax: Any) -> None:
    ax.grid(axis="both", alpha=0.3)
    ax.spines[["right", "top"]].set_visible(False)
    ax.set_axisbelow(True)


def results_figure(results: dict[str, Any], resources: dict[str, Any], output: Path) -> None:
    figure, (curve, forest, latency) = plt.subplots(1, 3, figsize=(15.4, 4.9), layout="constrained")
    policies = results["policies"]
    main = ("ridge", "exact", "histogram", "signed", "subject", "expected_mixture")
    for name in main:
        points = policies[name]["grid"]
        curve.plot(
            [p["estimated_usd_per_1000"] for p in points],
            [100 * p["quality"] for p in points],
            ".-",
            color=COLORS[name],
            label=LABELS[name],
            alpha=0.9 if name != "subject" else 0.7,
            linewidth=1.6,
            markersize=6,
        )
    heuristic = policies["heuristic"]["grid"][2]
    curve.scatter(
        heuristic["estimated_usd_per_1000"], 100 * heuristic["quality"], color="#202124", marker="x"
    )
    curve.annotate(
        "Heuristic",
        (heuristic["estimated_usd_per_1000"], 100 * heuristic["quality"]),
        xytext=(4, 8),
        textcoords="offset points",
        fontsize=8,
    )
    curve.set(
        xlabel="Estimated USD per 1,000 requests",
        ylabel="Correct answers (%)",
        title="Frozen cost–quality grids",
    )
    curve.legend(loc="lower right", fontsize=8, frameon=False)
    layout(curve)

    families = tuple(
        name for name in LABELS if name not in ("ridge", "subject", "expected_mixture")
    )
    y_axis = np.arange(len(families))
    for y, name in zip(y_axis, families, strict=True):
        row = policies[name]["matched_to_ridge"]
        delta = 100 * row["quality_delta_at_common_cost"]
        low, high = (100 * value for value in row["quality_delta_paired_95"])
        forest.errorbar(
            delta, y, xerr=[[delta - low], [high - delta]], fmt="o", color=COLORS[name], capsize=3
        )
    forest.axvline(0, linewidth=1, color="#26384c")
    forest.axvline(0.5, linewidth=1, color="#b2552e", linestyle="--", label="+0.50 pp gate")
    forest.set_yticks(y_axis, [LABELS[name] for name in families], fontsize=8)
    forest.invert_yaxis()
    forest.set(
        xlabel="Quality Δ vs ridge at equal cost (pp)", title="Paired group bootstrap, 95% CI"
    )
    forest.legend(loc="lower right", fontsize=8, frameon=False)
    layout(forest)

    ordered = ("ridge", *families)
    for i, name in enumerate(ordered):
        lats = resources["summary"][name]["warm_max_fold_submission_to_decision_p95_ms"]
        latency.plot(
            [1, 4, 16],
            [lats[str(w)] for w in (1, 4, 16)],
            ".-",
            color=COLORS[name],
            label=LABELS[name],
            linewidth=1.2,
        )
    latency.axhline(2, linewidth=1, color="#b2552e", linestyle="--", label="2 ms budget")
    latency.set_xscale("log", base=2)
    latency.set_xticks([1, 4, 16], ["1", "4", "16"])
    latency.set(
        xlabel="Local worker concurrency",
        ylabel="Worst-fold p95 (ms)",
        title="Submission to decision",
    )
    latency.legend(loc="upper left", fontsize=7, ncols=2, frameon=False)
    layout(latency)
    figure.suptitle(
        "Nonlinear routing on historical development pairs", fontsize=15, fontweight="bold"
    )
    figure.savefig(output, metadata={"Date": None})
    plt.close(figure)


def training_figure(review: dict[str, Any], output: Path) -> None:
    figure, axes = plt.subplots(1, 2, figsize=(11.6, 4.45), layout="constrained")
    learning, convergence = axes
    for name, folds in review["diagnostics"].items():
        n = [np.mean([f["learning_curve"][i]["fit_groups"] for f in folds]) for i in range(3)]
        mse = [np.mean([f["learning_curve"][i]["outer_mse"] for f in folds]) for i in range(3)]
        learning.plot(n, mse, ".-", label=LABELS[name], color=COLORS[name], linewidth=1.5)
    learning.set(
        xlabel="Mean training groups per fold",
        ylabel="Outer signed-benefit MSE",
        title="Group-prefix learning curves",
    )
    learning.legend(fontsize=8, frameon=False, ncols=2)
    layout(learning)

    for name in ("regression", "signed", "joint", "auxiliary"):
        rows = sorted(review["diagnostics"][name], key=lambda row: (row["epochs"], row["fold"]))
        middle = rows[len(rows) // 2]
        losses = [point["stop_data_loss"] for point in middle["selection_curve"]]
        relative = 100 * (np.asarray(losses) / losses[0] - 1)
        convergence.plot(
            np.arange(1, len(losses) + 1), relative, color=COLORS[name], label=LABELS[name]
        )
        epoch = middle["epochs"]
        convergence.scatter(epoch, relative[epoch - 1], s=20, color=COLORS[name])
    convergence.set(
        xlabel="Epoch",
        ylabel="Change from first monitor loss (%)",
        title="Median-epoch fold and selected stop",
    )
    convergence.legend(fontsize=8, frameon=False)
    layout(convergence)
    figure.suptitle(
        "Sample size and neural convergence diagnostics", fontsize=15, fontweight="bold"
    )
    figure.savefig(output, metadata={"Date": None})
    plt.close(figure)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    results, review, resources = (
        read(args.evidence / name) for name in ("results.json", "review.json", "resources.json")
    )
    if len({results["run_id"], review["run_id"], resources["run_id"]}) != 1:
        cli.error("Use figures from one experiment run.")
    args.output.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"svg.hashsalt": "sentinelgate-phase4br3", "font.family": "DejaVu Sans"})
    frontiers, learning = args.output / "frontiers.svg", args.output / "learning.svg"
    results_figure(results, resources, frontiers)
    training_figure(review, learning)
    for path in (frontiers, learning):
        # Matplotlib inserts trailing spaces into path coordinates.
        lines = path.read_bytes().splitlines()
        path.write_bytes(b"\n".join(line.rstrip() for line in lines) + b"\n")


if __name__ == "__main__":
    main()
