"""Plot cost and quality on the full and dense-matched cohorts."""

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
    "engineered": ("Engineered E0", "#181c24", "o"),
    "word": ("Word TF-IDF", "#52779a", "s"),
    "char": ("Character TF-IDF", "#9b5528", "v"),
    "structural": ("Extended structure", "#6f5187", "D"),
    "lex_struct": ("Lexical + structure", "#1a7867", "^"),
    "dense": ("Frozen BGE", "#ba4860", "o"),
    "dense_neighborhood": ("BGE + neighbors", "#967115", "X"),
    "hybrid": ("BGE + lexical + structure", "#365f41", "P"),
    "dense_pca": ("BGE PCA-32", "#886395", "d"),
}


def draw(full: dict[str, Any], dense: dict[str, Any] | None, output: Path) -> None:
    views = [("Full development cohort", full)]
    if dense is not None:
        views.append(("Dense-matched development subset", dense))
    figure, axes = plt.subplots(
        1, len(views), squeeze=False, figsize=(6.1 * len(views), 4.9), layout="constrained"
    )
    for ax, (title, result) in zip(axes[0], views, strict=True):
        for name, (label, color, marker) in LABELS.items():
            if name not in result["comparison"]:
                continue
            curve = result["comparison"][name]["grid"]
            ax.plot(
                [p["estimated_usd_per_1000"] for p in curve],
                [p["quality"] for p in curve],
                color=color,
                marker=marker,
                label=label,
                linewidth=1.15,
                markersize=3,
            )
        ax.set_title(f"{title}\n{result['eligible_requests']:,} paired requests")
        ax.set_xlabel("Estimated USD per 1,000 requests")
        ax.set_ylabel("Exact-match quality")
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        ax.grid(alpha=0.22)
    handles, labels = axes[0][-1].get_legend_handles_labels()
    figure.legend(handles, labels, loc="outside lower center", ncols=3, fontsize=8)
    save(figure, output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", type=Path, required=True)
    parser.add_argument("--dense", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    matplotlib.rcParams["svg.hashsalt"] = "signed-benefit-representations-v1"
    full = json.loads(args.full.read_bytes())
    dense = json.loads(args.dense.read_bytes()) if args.dense is not None else None
    draw(full, dense, args.output)


if __name__ == "__main__":
    main()
