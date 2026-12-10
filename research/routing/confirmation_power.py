"""Label-blind planning approximations for paired, clustered contrasts."""

from __future__ import annotations

import argparse
import hashlib
import math
from collections import Counter
from pathlib import Path
from statistics import NormalDist

import numpy as np

from research.routing.allocation_power import SLICES
from research.routing.benefit_experiment import canonical, publish_same
from research.routing.independent_intake import MAX_BYTES, Intake, evaluate

NORMAL = NormalDist()


def design_effect(sizes: list[int], rho: float) -> float:
    if not sizes or min(sizes) < 1 or not 0 <= rho <= 1:
        raise ValueError("Positive group sizes and correlation in [0, 1] are required.")
    return 1 + rho * (sum(size**2 for size in sizes) / sum(sizes) - 1)


def paired_variance(disagreement: float, difference: float) -> float:
    if not math.isfinite(difference) or not 0 <= abs(difference) <= disagreement <= 1:
        raise ValueError("The absolute paired difference cannot exceed discordance.")
    return disagreement - difference**2


def planning_point(
    gap: float, variance: float, effective_n: float, alpha: float, target: float
) -> dict[str, float | int | None]:
    if (
        not all(map(math.isfinite, (gap, variance, effective_n, alpha, target)))
        or variance < 0
        or effective_n <= 0
        or not (0 < alpha <= 0.5 and 0.5 < target < 1)
    ):
        raise ValueError("Invalid planning parameters.")
    if variance == 0:
        # Avoid treating a degenerate empirical variance as evidence of power.
        return dict(power=None, effective_rows_required=None, detectable_gap=None)
    z = NORMAL.inv_cdf(1 - alpha)
    k = z + NORMAL.inv_cdf(target)
    se = math.sqrt(variance / effective_n)
    return {
        "power": NORMAL.cdf(gap / se - z),
        "effective_rows_required": math.ceil(variance * (k / gap) ** 2) if gap > 0 else None,
        "detectable_gap": k * se,
    }


def simulate(
    gap: float, variance: float, effective_n: float, alpha: float, seed: int, draws: int
) -> dict[str, float]:
    """Parametric normal planning simulation, independent of evaluation outcomes."""
    point = planning_point(gap, variance, effective_n, alpha, 0.90)
    if point["power"] is None or not 100 <= draws <= 100_000:
        raise ValueError("Simulation requires positive variance and bounded draws.")
    se = math.sqrt(variance / effective_n)
    simulated = np.random.default_rng(seed).normal(gap, se, draws)
    successes = int(np.count_nonzero(simulated > NORMAL.inv_cdf(1 - alpha) * se))
    p = successes / draws
    z = NORMAL.inv_cdf(0.975)
    # Wilson bounds remain informative when all simulations agree.
    den = 1 + z**2 / draws
    middle = (p + z**2 / (2 * draws)) / den
    half = z * math.sqrt(p * (1 - p) / draws + z**2 / (4 * draws**2)) / den
    return {"power": p, "mc_95_low": max(0.0, middle - half), "mc_95_high": min(1.0, middle + half)}


def clustered_discordance(
    sizes: list[int],
    rho: float,
    difference: float,
    disagreement: float,
    boundary: float,
    alpha: float,
    *,
    seed: int,
    draws: int,
) -> dict[str, float]:
    """Simulate ternary paired differences with an exact shared-group mixture law."""
    if (
        not sizes
        or len(sizes) > 100_000
        or min(sizes) < 1
        or max(sizes) > 32
        or not 100 <= draws <= 20_000
        or not -1 <= boundary <= 1
    ):
        raise ValueError("Cluster simulation exceeds the supported design bounds.")
    variance = paired_variance(disagreement, difference)
    n = sum(sizes)
    effective = n / design_effect(sizes, rho)
    approx = planning_point(difference - boundary, variance, effective, alpha, 0.90)["power"]
    if approx is None:
        raise ValueError("Cluster simulation requires positive contrast variance.")
    law = np.array(
        [(disagreement - difference) / 2, 1 - disagreement, (disagreement + difference) / 2]
    )
    rng = np.random.default_rng(seed)
    totals = np.zeros(draws)
    for size, number in sorted(Counter(sizes).items()):
        probabilities = np.array([1.0])
        for _ in range(size):
            probabilities = np.convolve(probabilities, law)
        probabilities *= 1 - rho
        probabilities[[0, size, 2 * size]] += rho * law
        probabilities /= probabilities.sum()
        totals += rng.multinomial(number, probabilities, size=draws) @ np.arange(-size, size + 1)
    limit = boundary + NORMAL.inv_cdf(1 - alpha) * math.sqrt(variance / effective)
    p = float(np.mean(totals / n > limit))
    return {
        "simulated_power": p,
        "normal_power": float(approx),
        "mc_standard_error": math.sqrt(p * (1 - p) / draws),
    }


def design(intake: Intake | None) -> dict[str, object]:
    if intake is None:
        counts = {
            "all": [1] * 5000,
            **{
                subject: [1] * size
                for subject, size in zip(SLICES, (200, 400, 400, 200, 200, 2400), strict=True)
            },
        }
    else:
        cells: dict[str, dict[str, int]] = {"all": {}, **{subject: {} for subject in SLICES}}
        for row in intake.requests:
            for cell in (cells["all"], cells.get(row.subject, {})):
                cell[row.duplicate_group] = cell.get(row.duplicate_group, 0) + 1
        counts = {label: list(group.values()) for label, group in cells.items()}
    # Gap is measured from the frozen boundary. Cost SDs are units of the
    # reference mean spending; they are scenarios, not fitted archive values.
    rows = []
    marginal: dict[tuple[float, str, str, str], list[float]] = {}
    for label, sizes in counts.items():
        if not sizes:
            continue
        alpha = 0.05 if label == "all" else 0.05 / len(SLICES)
        contrasts = (
            (
                ("strong_absolute", 0.015, -0.005),
                ("mixture_superiority", 0.015, 0.015),
                ("mixture_point_floor", 0.005, 0.015),
            )
            if label == "all"
            else (("strong_slice", 0.04, -0.01),)
        )
        for rho in (0.0, 0.1, 0.3):
            n = sum(sizes) / design_effect(sizes, rho)
            assumptions: list[tuple[str, float, float, float | None]] = [
                (name, gap, paired_variance(discordance, delta), discordance)
                for name, gap, delta in contrasts
                for discordance in (0.08, 0.20, 0.32)
            ]
            if label == "all":
                assumptions.extend(
                    (name, gap, sd**2, None)
                    for name, gap in (
                        ("strong_relative_at_70pct_baseline", 0.016),
                        ("strong_spend_ratio", 0.18),
                        ("strong_point_saving", 0.08),
                        ("mixture_spend_ratio", 0.03),
                    )
                    for sd in ((0.28, 0.57) if name.startswith("strong_relative") else (0.20, 0.40))
                )
            for name, gap, variance, disagreement in assumptions:
                level = 0.5 if "point" in name else alpha
                curve = {
                    str(scale): planning_point(gap, variance, n * scale, level, 0.90)
                    for scale in (0.5, 1, 2, 4, 6, 8, 10)
                }
                for scale, estimate in curve.items():
                    power = estimate["power"]
                    assert power is not None
                    marginal.setdefault((rho, label, name, scale), []).append(float(power))
                rows.append(
                    {
                        "slice": label,
                        "contrast": name,
                        "rho": rho,
                        "discordance": disagreement,
                        "contrast_variance": variance,
                        "groups": len(sizes),
                        "effective_requests": n,
                        "curve": curve,
                        "sufficient_effective_rows_for_union_design": planning_point(
                            gap, variance, n, level, 1 - 0.10 / 13
                        )["effective_rows_required"],
                        "simulation": simulate(gap, variance, n, level, 20261230, 20_000),
                    }
                )
    # Bonferroni's union bound holds for any dependence between the
    # thirteen gate statistics if the modeled marginal powers hold.
    joint: dict[str, dict[str, float | None]] = {}
    for rho in (0.0, 0.1, 0.3):
        joint[str(rho)] = {}
        for scale in ("0.5", "1", "2", "4", "6", "8", "10"):
            worst_powers = [
                min(values)
                for (correlation, _, _, factor), values in marginal.items()
                if rho == correlation and scale == factor
            ]
            joint[str(rho)][scale] = (
                max(0.0, 1 - sum(1 - power for power in worst_powers))
                if len(worst_powers) == 13
                else None
            )
    return {
        "schema_version": 1,
        "scope": "sensitivity_only_not_power_certification",
        "worst_scenario_joint_power_lower_bound": joint,
        "paired_discrete_reference": {
            str(rho): clustered_discordance(
                [1] * 4000 + [3] * 1000,
                rho,
                0.015,
                0.20,
                0.01,
                0.5,
                seed=20261230,
                draws=20_000,
            )
            for rho in (0.0, 0.1, 0.3)
        },
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    intake = None
    if args.manifest is not None:
        result = evaluate(args.manifest)
        with args.manifest.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if hashlib.sha256(raw).hexdigest() != result["manifest_sha256"]:
            parser.error("Intake manifest changed during planning.")
        intake = Intake.model_validate_json(raw)
    publish_same(args.output, canonical(design(intake)))


if __name__ == "__main__":
    main()
