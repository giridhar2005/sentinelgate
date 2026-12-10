"""Render reproducible SVG figures from the frozen aggregate evaluation."""

from __future__ import annotations

import argparse
import gzip
import io
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

BASELINES = {
    "always_cheap": ("Always cheap", "v"),
    "always_strong": ("Always strong", "^"),
    "fixed_25": ("Fixed 25% cheap", "P"),
    "mixture": ("Matched-cost mixture", "X"),
    "heuristic": ("Gateway heuristic", "s"),
    "oracle": ("Oracle (outcome access)", "D"),
}
VARIANTS = {"raw": ("Raw", "#805319"), "calibrated": ("Calibrated", "#126a88")}


def save(figure: Any, output: Path) -> None:
    svg = io.StringIO()
    figure.savefig(svg, format="svg", metadata={"Date": None})
    output.write_text(
        "\n".join(line.rstrip() for line in svg.getvalue().splitlines()) + "\n", encoding="utf-8"
    )
    plt.close(figure)


def frontier(results: dict[str, Any], output: Path) -> None:
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.9), layout="constrained", sharey=True)
    for ax, split, title in zip(
        axes, ("test", "shift"), ("Held-out test", "History shift"), strict=True
    ):
        result = results[split]
        for variant, (label, color) in VARIANTS.items():
            points = result["frontiers"][variant]
            ax.plot(
                [p["estimated_cost_usd_per_request"] * 1000 for p in points],
                [p["quality"] * 100 for p in points],
                ".-",
                color=color,
                alpha=0.7,
                label=f"{label} threshold sweep",
            )
        for policy, (label, marker) in BASELINES.items():
            point = result["observed"][policy]
            ax.scatter(
                point["estimated_cost_usd_per_request"] * 1000,
                point["quality"] * 100,
                marker=marker,
                s=38,
                color="#414450",
                label=label,
            )
        point = result["observed"]["calibrated"]
        ax.scatter(
            point["estimated_cost_usd_per_request"] * 1000,
            point["quality"] * 100,
            marker="*",
            s=130,
            color="#b62c4e",
            zorder=5,
            label="Frozen learned policy",
        )
        ax.set(
            title=f"{title} · {result['paired_rows']:,} requests",
            xlabel="Estimated USD per 1,000 requests",
        )
        ax.grid(alpha=0.2)
    axes[0].set_ylabel("Exact-match quality (%)")
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="outside lower center", ncol=3, fontsize=8)
    save(figure, output)


def calibration(results: dict[str, Any], output: Path) -> None:
    figure, axes = plt.subplots(2, 4, figsize=(14, 6.9), layout="constrained")
    for index, (split, title) in enumerate((("test", "Held-out"), ("shift", "History"))):
        diagnostics = results[split]["diagnostics"]
        for offset, model in enumerate(sorted(diagnostics["raw"])):
            col = 2 * index + offset
            rel, risk = axes[:, col]
            rel.plot([0, 1], [0, 1], "--", color="#bcbfc5")
            for variant, (label, color) in VARIANTS.items():
                metrics = diagnostics[variant][model]
                bins = [point for point in metrics["reliability"] if point["count"]]
                rel.plot(
                    [p["predicted"] for p in bins],
                    [p["observed"] for p in bins],
                    "o-",
                    color=color,
                    label=label,
                )
                points = metrics["risk_coverage"]
                risk.plot(
                    [p["coverage"] for p in points],
                    [p["risk"] for p in points],
                    color=color,
                    label=label,
                )
            rel.set(
                title=f"{title} · {model.split('/')[-1]}",
                xlabel="Mean probability",
                xlim=(0, 1),
                ylim=(0, 1),
            )
            risk.set(xlabel="Coverage", xlim=(0, 1), ylim=(0, 1))
            for ax in (rel, risk):
                ax.grid(alpha=0.2)
    axes[0, 0].set_ylabel("Observed correctness")
    axes[1, 0].set_ylabel("Error among covered requests")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="outside lower center", ncol=2)
    save(figure, output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = args.results.read_bytes()
    if args.results.suffix == ".gz":
        data = gzip.decompress(data)
    results = json.loads(data)["results"]
    args.output.mkdir(parents=True, exist_ok=True)
    matplotlib.rcParams["svg.hashsalt"] = "sentinelgate-router-evaluation-v1"
    frontier(results, args.output / "cost-quality.svg")
    calibration(results, args.output / "calibration.svg")


if __name__ == "__main__":
    main()
