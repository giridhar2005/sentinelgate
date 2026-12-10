"""Render descriptive Phase 4B-R.6 findings from the recorded development diagnostics."""

from __future__ import annotations

import argparse
from io import BytesIO
from pathlib import Path
from typing import Any

from research.routing.plot_nonlinear import layout, plt, read
from research.routing.research_io import publish_bytes

LABELS = {
    "lex_struct": "Lexical + structural",
    "exact": "Exact boosting",
    "request_cost": "Request-cost dual",
    "conformal": "Conformal guard",
}


def render(results: dict[str, Any], output: Path) -> None:
    plt.rcParams.update({"svg.hashsalt": "sentinelgate-phase4br6", "font.family": "DejaVu Sans"})
    figure, ((forest, feasible), (factorial, exclusion)) = plt.subplots(
        2, 2, figsize=(12, 7.4), layout="constrained"
    )
    audit = results["archive_statistical_audit"]
    for i, name in enumerate(LABELS):
        point = 100 * audit[name]["quality_delta_at_e0_cost"]
        row = audit[name]["grouping_sensitivity"]["quarantine_groups"][0]
        lo, hi = (100 * bound for bound in row["quality_delta_paired_95_if_feasible"])
        forest.errorbar(
            point, i, xerr=[[point - lo], [hi - point]], color="#176871", fmt="o", capsize=4
        )
        reached = 100 * row["fraction_all_draws_reaches_quality"]
        reached_affordable = 100 * row["fraction_all_draws_reaches_quality_and_cost_at_most_e0"]
        feasible.barh(
            i - 0.17,
            reached,
            height=0.29,
            color="#4486a9",
            label="Reached E0 quality" if not i else None,
        )
        feasible.barh(
            i + 0.17,
            reached_affordable,
            height=0.29,
            color="#9170a4",
            label="Also at no higher cost" if not i else None,
        )
    for axis in (forest, feasible):
        axis.set_yticks(list(range(len(LABELS))), labels=list(LABELS.values()))
        axis.invert_yaxis()
    forest.axvline(0, color="#26384c", linewidth=0.9)
    forest.axvline(0.50, color="#a6532b", linewidth=1.1, linestyle="--", label="+0.50 pp screen")
    forest.legend(loc="lower right", frameon=False, fontsize=9)
    forest.set(
        title="Matched spending · paired 95% intervals",
        xlabel="Quality difference vs E0 (percentage points)",
    )
    feasible.set(
        title="Quality target reachability",
        xlabel="Share of 2,000 group-bootstrap draws (%)",
        xlim=(0, 103),
    )
    feasible.legend(loc="lower right", frameon=False, fontsize=9)

    effects = results["ablation"]["factorial_quality_at_e0_budget"]
    plotted = {
        "form_without_scale": "Form added to intercept",
        "form_with_scale": "Form added to explicit scale",
        "scale_without_form": "Scale added to intercept",
        "scale_with_form": "Scale added to form",
        "interaction": "Interaction",
    }
    for i, name in enumerate(plotted):
        row = effects[name]
        point = 100 * row["point"]
        lo, hi = (100 * bound for bound in row["paired_familywise_percentile_interval"])
        factorial.errorbar(
            point, i, xerr=[[point - lo], [hi - point]], color="#176871", fmt="o", capsize=4
        )
    factorial.axvline(0, color="#26384c", linewidth=0.9)
    factorial.set_yticks(list(range(len(plotted))), labels=list(plotted.values()))
    factorial.invert_yaxis()
    factorial.set(
        title="Feature factorial · five-contrast intervals",
        xlabel="Quality change at E0 budget (percentage points)",
    )

    domains = results["shift_and_slices"]["archived_exclusion"]
    for i, subject in enumerate(("law", "physics")):
        row = domains[subject]
        point = row["paired_mse_difference"]
        lo, hi = row["group_95"]
        exclusion.errorbar(
            point, i, xerr=[[point - lo], [hi - point]], color="#be5927", fmt="o", capsize=4
        )
    exclusion.axvline(0, color="#26384c", linewidth=0.9)
    exclusion.set_yticks(
        [0, 1],
        labels=[
            f"Law · {domains['law']['rows']} rows",
            f"Physics · {domains['physics']['rows']} rows",
        ],
    )
    exclusion.set_ylim(1.55, -0.55)
    exclusion.set(
        title="Domain exclusion · paired 95% intervals",
        xlabel="Change in signed-benefit MSE (higher is worse)",
    )
    for axis in (forest, feasible, factorial, exclusion):
        layout(axis)

    figure.suptitle("What held up across the routing studies", fontsize=15, fontweight="bold")
    buffer = BytesIO()
    figure.savefig(buffer, format="svg", metadata={"Date": None})
    plt.close(figure)
    data = b"\n".join(line.rstrip() for line in buffer.getvalue().splitlines()) + b"\n"
    if output.exists():
        if output.read_bytes() != data:
            raise ValueError("Refusing to replace a different archived figure.")
    else:
        publish_bytes(output, data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    render(read(args.evidence), args.output)


if __name__ == "__main__":
    main()
