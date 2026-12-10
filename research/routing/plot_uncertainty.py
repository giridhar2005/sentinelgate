"""Render repeatable reliability, uncertainty and decision figures."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.plot_nonlinear import layout, plt, read

LABELS = {
    "ridge": "Signed ridge",
    "request_cost": "R.4 request cost",
    "mixture": "Analytic mixture",
    "uncalibrated_joint": "Uncalibrated joint",
    "probability": "Probability",
    "conformal": "Conformal",
    "parameter": "Parameter",
    "ood": "Mahalanobis",
    "cost_stress": "Cost stress",
}
TINTS = {
    "ridge": "#26384c",
    "request_cost": "#287a70",
    "mixture": "#7a8794",
    "uncalibrated_joint": "#758929",
    "probability": "#376ba6",
    "conformal": "#a84e65",
    "parameter": "#a76132",
    "ood": "#7760a8",
    "cost_stress": "#896e40",
}


def render(result: dict[str, Any], resources: dict[str, Any], path: Path) -> None:
    fig, axes = plt.subplots(2, 3, figsize=(14.8, 8.2), layout="constrained")
    reliability, risk, cost, coverage, uncertainty, latency = axes.ravel()
    for name, label, color in (
        ("joint_raw", "Uncalibrated", "#758929"),
        ("joint_temperature", "Temperature", "#376ba6"),
    ):
        rows = [
            p
            for p in result["joint_calibration"][name]["classes"]["1"]["reliability"]["10"]["bins"]
            if p["rows"]
        ]
        x, y = np.array([p["predicted"] for p in rows]), np.array([p["observed"] for p in rows])
        reliability.plot(x, y, ".-", color=color, label=label, linewidth=1.4)
        if name == "joint_temperature":
            for i, (px, py, row) in enumerate(zip(x, y, rows, strict=True)):
                if row["group_bootstrap_95"] is not None:
                    low, high = row["group_bootstrap_95"]
                    reliability.errorbar(
                        px,
                        py,
                        yerr=[[max(0.0, py - low)], [max(0.0, high - py)]],
                        color=color,
                        capsize=2,
                        alpha=0.6,
                    )
                reliability.annotate(
                    f"{row['rows']:,}",
                    (px, py),
                    xytext=(2, 6 if i % 2 == 0 else -11),
                    textcoords="offset points",
                    fontsize=7,
                )
    top = reliability.get_xlim()[1]
    reliability.plot([0, top], [0, top], "--", color="#a2a9b0", linewidth=1)
    reliability.set(
        title="Strong-only reliability", xlabel="Predicted probability", ylabel="Observed frequency"
    )
    reliability.legend(frameon=False, fontsize=8)

    for name, d in result["risk_coverage"].items():
        rows = [r for r in d["fixed_penalty_grid"] if r["selective_risk"] is not None]
        risk.plot(
            [100 * r["selection_coverage"] for r in rows],
            [100 * r["selective_risk"] for r in rows],
            ".-",
            label=LABELS[name],
            color=TINTS[name],
            linewidth=1.4,
        )
    risk.axhline(12, color="#965434", linestyle="--", linewidth=1, label="12% cap")
    risk.set(
        title="Risk at varying selection coverage",
        xlabel="Requests selected (%)",
        ylabel="Selected harmful actions (%)",
    )
    risk.legend(frameon=False, fontsize=8, ncols=2)

    for name in ("ridge", "request_cost", "probability", "conformal", "cost_stress", "mixture"):
        points = result["policies"][name]["grid"]
        cost.plot(
            [r["estimated_usd_per_1000"] for r in points],
            [r["quality"] * 100 for r in points],
            ".-",
            color=TINTS[name],
            linewidth=1.4,
            label=LABELS[name],
        )
    cost.set(
        title="Complete fallback-inclusive quality",
        xlabel="Estimated USD per 1,000",
        ylabel="Correct answers (%)",
    )
    cost.legend(frameon=False, fontsize=8, ncols=2)

    byclass = result["conformal"]["group_10"]["class_coverage"]
    category = ["Whole groups", "Requests", "Cheap only", "Agreement", "Strong only"]
    coverage_values = [
        result["conformal"]["group_10"]["simultaneous_group_coverage"],
        result["conformal"]["group_10"]["request_coverage"],
        byclass["-1"],
        byclass["0"],
        byclass["1"],
    ]
    yy = np.arange(len(category))
    coverage.barh(
        yy,
        100 * np.asarray(coverage_values),
        color=["#376ba6", "#376ba6", "#a84e65", "#758929", "#a84e65"],
    )
    coverage.set_yticks(yy, category, fontsize=8)
    coverage.set_xlim(0, 108)
    coverage.invert_yaxis()
    coverage.axvline(90, color="#26384c", linewidth=1, linestyle="--")
    coverage.set(title="Empirical inclusion, nominal 90% group sets", xlabel="Coverage (%)")
    for i, v in enumerate(coverage_values):
        coverage.text(100 * v + 1, i, f"{100 * v:.1f}%", va="center", fontsize=8)

    quantiles = result["uncertainty_quantiles_05_50_95"]
    names = ("posterior_sd", "bootstrap_sd", "aleatoric_sd")
    labels = ("Gaussian parameter", "Group-bootstrap parameter", "Discrete outcome")
    for i, name in enumerate(names):
        lo, m, hi = quantiles[name]
        uncertainty.errorbar(
            m,
            i,
            xerr=[[m - lo], [hi - m]],
            fmt="o",
            capsize=3,
            color=("#287a70", "#a76132", "#376ba6")[i],
        )
    uncertainty.set_yticks(range(3), labels, fontsize=8)
    uncertainty.invert_yaxis()
    uncertainty.set_xscale("log")
    uncertainty.set(
        title="Per-request standard deviation", xlabel="Median and 5th–95th percentiles"
    )

    for name in ("ridge", "request_cost", "probability", "conformal", "parameter", "ood"):
        d = resources["summary"][name]["concurrent_max_fold_p95_ms"]
        latency.plot(
            [1, 4, 16],
            [d[str(w)] for w in (1, 4, 16)],
            ".-",
            label=LABELS[name],
            color=TINTS[name],
            linewidth=1.4,
        )
    latency.axhline(2, color="#965434", linestyle="--", linewidth=1, label="2 ms budget")
    latency.set_xscale("log", base=2)
    latency.set_xticks([1, 4, 16], ["1", "4", "16"])
    latency.set(
        title="Submission to complete decision",
        xlabel="Local worker concurrency",
        ylabel="Worst-fold p95 (ms)",
    )
    latency.legend(frameon=False, fontsize=8, ncols=2)
    for panel in axes.ravel():
        layout(panel)
    fig.suptitle(
        "Probability, coverage and routing on historical development groups",
        fontsize=15,
        fontweight="bold",
    )
    fig.savefig(path, metadata={"Date": None})
    plt.close(fig)
    if path.suffix == ".svg":
        path.write_bytes(
            b"\n".join(line.rstrip() for line in path.read_bytes().splitlines()) + b"\n"
        )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    results, resources = (read(args.evidence / name) for name in ("results.json", "resources.json"))
    if results["run_id"] != resources["run_id"]:
        cli.error("Results and profiles must share a registration.")
    plt.rcParams.update({"svg.hashsalt": "sentinelgate-phase4br5", "font.family": "DejaVu Sans"})
    render(results, resources, args.output)


if __name__ == "__main__":
    main()
