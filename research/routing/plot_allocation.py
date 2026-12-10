"""Render deterministic cost, feasibility, pacing and local-resource figures."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.plot_nonlinear import layout, plt, read

LABELS = {
    "ridge": "Frozen ridge",
    "mixture": "Analytic mixture",
    "exact_boosting": "Archived exact boosting",
    "constant": "Fixed dual, mean cost",
    "request_cost": "Dual, request cost",
    "pessimistic": "Pessimistic stress",
    "pacing": "Pacing kernel",
}
COLORS = {
    "ridge": "#26384c",
    "mixture": "#7a8794",
    "exact_boosting": "#0f7371",
    "constant": "#af5e29",
    "request_cost": "#376ba6",
    "pessimistic": "#7760a8",
    "pacing": "#b64e66",
}


def figure(results: dict[str, Any], resources: dict[str, Any], output: Path) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(12.4, 8.1), layout="constrained")
    curve, feasibility, sequential, time = axes.ravel()
    base = results["scenarios"]["(1, 1)"]
    for name, row in base["policies"].items():
        grid = row["grid"]
        curve.plot(
            [g["estimated_usd_per_1000"] for g in grid],
            [100 * g["quality"] for g in grid],
            ".-",
            color=COLORS[name],
            label=LABELS[name],
            linewidth=1.3,
        )
    curve.set(
        title="Fixed operating points",
        xlabel="Estimated USD per 1,000 requests",
        ylabel="Correct answers (%)",
    )
    curve.legend(frameon=False, ncols=2, fontsize=8)

    floors = ("strong_minus_2pp", "always_strong", "ridge", "ridge_plus_1pp", "absolute_0.75")
    labels = ("Strong −2 pp", "Strong", "Ridge", "Ridge +1 pp", "75%")
    keep = ("ridge", "request_cost", "pessimistic", "mixture")
    for i, name in enumerate(keep):
        vals = [
            100 * base["policies"][name]["at_quality_floor_usd_per_1000"][floor]["feasible_rate"]
            for floor in floors
        ]
        feasibility.bar(
            np.arange(len(floors)) + (i - 1.5) * 0.18,
            vals,
            width=0.18,
            label=LABELS[name],
            color=COLORS[name],
        )
    feasibility.set_xticks(range(len(floors)), labels, fontsize=8)
    feasibility.set(
        title="Quality targets reached across group draws",
        ylabel="Feasible bootstrap draws (%)",
        ylim=(0, 114),
    )
    feasibility.legend(frameon=False, fontsize=8, ncols=2)

    keys = (
        ("static", 0),
        ("fixed", 0),
        ("adaptive", 0.25),
        ("adaptive", 1),
        ("adaptive", 4),
        ("pacing", 1),
        ("hard", 0),
    )
    names = ("Ridge", "Fixed dual", "Dual 0.25", "Dual 1", "Dual 4", "Pacing", "Hard cap")
    for i, (name, rate) in enumerate(keys):
        for shift, symbol in ((False, "o"), (True, "^")):
            rows = [
                r
                for r in results["streams"]
                if (r["policy"], r["eta"], r["short_first"]) == (name, rate, shift)
            ]
            denominator = sum(r["requests"] for r in rows)
            excess = sum(r["terminal_excess_ns"] for r in rows) / (denominator * 1e6)
            sequential.scatter(
                excess,
                100 * sum(r["accepted"] for r in rows) / denominator,
                marker=symbol,
                color=plt.get_cmap("tab10")(i),
                label=names[i] if not shift else None,
                s=36,
            )
    sequential.axvline(0, color="#26384c", linewidth=1, linestyle="--")
    sequential.set(
        title="Sequential quality and terminal spend",
        xlabel="Spend excess (USD per 1,000 requests)",
        ylabel="Correct answers (%)",
    )
    sequential.legend(frameon=False, fontsize=8, ncols=2, loc="lower left")
    sequential.text(
        0.02,
        0.96,
        "Circles random order · triangles short-first",
        transform=sequential.transAxes,
        va="top",
        fontsize=8,
    )

    for name, data in resources["summary"].items():
        ys = [data["concurrent_worst_fold_p95_ms"][str(count)] for count in (1, 4, 16)]
        time.plot([1, 4, 16], ys, ".-", label=LABELS[name], color=COLORS[name])
    time.axhline(2, color="#b2552e", linewidth=1, linestyle="--", label="2 ms budget")
    time.set(
        xlabel="Local worker concurrency",
        ylabel="Worst-fold p95 (ms)",
        title="Submission to decision",
    )
    time.set_xscale("log", base=2)
    time.set_yscale("log", base=2)
    ticks = [0.25, 0.5, 1, 2, 4, 8, 16]
    maximum = max(
        point["concurrent_worst_fold_p95_ms"]["16"] for point in resources["summary"].values()
    )
    visible = [tick for tick in ticks if tick <= max(4, 1.25 * maximum)]
    time.set_yticks(visible, [str(tick) for tick in visible])
    time.set_xticks([1, 4, 16], ["1", "4", "16"])
    time.legend(frameon=False, fontsize=8, loc="upper left")
    for panel in axes.ravel():
        layout(panel)
    fig.suptitle(
        "Constrained routing on quarantined development pairs", fontsize=15, fontweight="bold"
    )
    fig.savefig(output, metadata={"Date": None})
    plt.close(fig)
    if output.suffix == ".svg":
        output.write_bytes(
            b"\n".join(line.rstrip() for line in output.read_bytes().splitlines()) + b"\n"
        )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    results, resources = (read(args.evidence / name) for name in ("results.json", "resources.json"))
    if results["run_id"] != resources["run_id"]:
        cli.error("Results and resource profiles must share a registration.")
    plt.rcParams.update({"svg.hashsalt": "sentinelgate-phase4br4", "font.family": "DejaVu Sans"})
    figure(results, resources, args.output)


if __name__ == "__main__":
    main()
