"""Render preregistered signed-benefit replay diagnostics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

from research.routing.plot_evaluation import save

LABELS = {
    "expected_mixture": ("Expected fixed mixture", "#585a62", "o"),
    "ridge": ("Signed ridge", "#1d657d", "o"),
    "multinomial": ("Multinomial", "#a85b1c", "s"),
    "marginals": ("Binary marginals", "#81508d", "^"),
    "subject": ("Subject prior (privileged)", "#375831", "D"),
    "ridge_subject": ("Ridge + subject (privileged)", "#ad4160", "P"),
}


def frontier(report: dict[str, Any], output: Path) -> None:
    figure, (ax, detail) = plt.subplots(1, 2, figsize=(11.5, 4.6), layout="constrained")
    rows = report["eligible_requests"]
    oracle = report["oracle"]
    cost = oracle["cost_ns_total_by_successive_accepted"]
    ax.plot(
        [v / rows / 1e6 for v in cost],
        [(oracle["first_accepted"] + i) / rows for i in range(len(cost))],
        color="#72757d",
        linestyle=":",
        label="Hindsight oracle",
    )
    for key, (label, color, marker) in LABELS.items():
        points = report["cost_quality_frontiers"][key]
        for axis in (ax, detail):
            axis.plot(
                [p["estimated_usd_per_1000"] for p in points],
                [p["quality"] for p in points],
                marker=marker,
                color=color,
                markersize=3,
                linewidth=1.05,
                alpha=0.9,
                label=label,
            )
        main = report["primary_policies"][key]
        detail.scatter(
            main["estimated_usd_per_1000"],
            main["quality"],
            marker=marker,
            color=color,
            s=34,
            zorder=5,
        )
    heuristic = report["primary_policies"]["heuristic"]
    ax.scatter(
        heuristic["estimated_usd_per_1000"],
        heuristic["quality"],
        marker="X",
        color="#101217",
        label="Gateway heuristic",
    )
    for axis in (ax, detail):
        axis.set(xlabel="Estimated USD per 1,000 requests", ylabel="Exact-match quality")
        axis.yaxis.set_major_formatter(PercentFormatter(1))
        axis.grid(alpha=0.2)
    ax.set_title("Registered operating points")
    detail.set_title("Detail near the 25% cheap reference")
    detail.set(xlim=(0.59, 0.76), ylim=(0.679, 0.72))
    handles, labels = ax.get_legend_handles_labels()
    figure.legend(handles, labels, loc="outside lower center", ncol=4, fontsize=8)
    figure.suptitle(f"Grouped development replay · {rows:,} paired requests")
    save(figure, output)


def diagnostics(report: dict[str, Any], output: Path) -> None:
    effects = report["feature_effects"]["ridge_signed"]
    fields = sorted(effects, key=lambda name: effects[name]["median"])
    figure, (effect_ax, cal_ax) = plt.subplots(1, 2, figsize=(11.5, 5), layout="constrained")
    median = [effects[name]["median"] for name in fields]
    effect_ax.errorbar(
        median,
        range(len(fields)),
        xerr=[
            [effects[name]["median"] - effects[name]["min"] for name in fields],
            [effects[name]["max"] - effects[name]["median"] for name in fields],
        ],
        fmt="o",
        markersize=4,
        color="#1d657d",
        capsize=3,
    )
    effect_ax.set_yticks(range(len(fields)), labels=[name.replace("_", " ") for name in fields])
    effect_ax.axvline(0, linestyle=":", color="#828691")
    effect_ax.set(
        xlabel="Signed benefit per training feature standard deviation",
        title="Ridge coefficients · median and fold range",
    )
    displayed: list[float] = []
    for key, (label, color, marker) in LABELS.items():
        if key == "expected_mixture":
            continue
        bins = [
            cell for cell in report["predictive"][key]["calibrated_bins"] if cell["count"] >= 40
        ]
        displayed.extend(
            value for cell in bins for value in (cell["mean_forecast"], cell["mean_observed"])
        )
        cal_ax.plot(
            [p["mean_forecast"] for p in bins],
            [p["mean_observed"] for p in bins],
            marker=marker,
            color=color,
            label=label,
            linewidth=1,
            markersize=4,
        )
    minimum, maximum = min(displayed, default=-1) - 0.015, max(displayed, default=1) + 0.015
    cal_ax.plot([minimum, maximum], [minimum, maximum], linestyle=":", color="#828691")
    cal_ax.set(
        xlabel="Calibrated mean signed benefit",
        ylabel="Observed mean signed benefit",
        title="Calibration · bins with ≥40 requests",
        xlim=(minimum, maximum),
        ylim=(minimum, maximum),
    )
    for axis in (effect_ax, cal_ax):
        axis.grid(alpha=0.2)
    cal_ax.legend(fontsize=8, loc="upper left")
    save(figure, output)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--results", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    report = json.loads(args.results.read_bytes())
    if report["source_scope"] != "quarantined_historical_development":
        cli.error("Expected the registered signed-benefit report.")
    args.output.mkdir(parents=True, exist_ok=True)
    matplotlib.rcParams["svg.hashsalt"] = "sentinelgate-signed-benefit-v1"
    frontier(report, args.output / "frontier.svg")
    diagnostics(report, args.output / "diagnostics.svg")


if __name__ == "__main__":
    main()
