#!/usr/bin/env python3
"""Recompute the released statistics from the released CSV files only.

The archived analysis scripts in this folder need the original
research_revision_v2 layout and the raw run archives. This script needs
neither, and uses only the Python standard library. It recomputes:

- primary scenario summaries and paired percentile-bootstrap intervals
  (data/primary), with the same random seeds as step109a;
- ablation paired t intervals, exact sign-flip p values and Holm
  adjustment (data/ablation), as in step110d;
- S5 paired t intervals, exact sign-flip p values, Holm adjustment,
  algorithm summary and S4 context (data/s5), as in step117d.

It also reports a known defect in data/primary/paired_vs_hungarian.csv.
step109a counts a seed as a tie only when the paired difference is exactly
0.0. Algorithms that reach the same decisions as Hungarian, up to swapping
interchangeable vehicles, give battery differences of about 1e-11 Wh from
floating-point summation order. Those seeds were counted as wins or losses.
With --output, tolerance-based counts are written to a new CSV.

Usage:
    python3 analysis/recheck_from_release.py
    python3 analysis/recheck_from_release.py --output ~/ugv-recheck
"""

from collections import Counter
from decimal import Decimal
from pathlib import Path
import argparse
import csv
import math
import random
import statistics

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ("S1", "S2", "S3", "S4")
ALGORITHMS = ("greedy", "hungarian", "mcmf", "auction", "random",
              "roundrobin", "greedy_minmax", "annealing")
METRICS = ("battery_Wh", "completed", "mean_deadline_limited_pickup_wait_s")
# Two-sided 95% Student-t critical values (scipy.stats.t.ppf(0.975, df)).
T_CRITICAL = {17: 2.1098155778333156, 19: 2.0930240544083087}
TIE_TOLERANCE = 1e-6

failures = []


def rows(relative):
    with (ROOT / relative).open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def expect(label, got, expected, tolerance):
    if isinstance(expected, str):
        expected = float(expected)
    if abs(float(got) - float(expected)) > tolerance:
        failures.append(f"{label}: recomputed {got}, released {expected}")


def t_interval(values):
    mean = statistics.fmean(values)
    half = (T_CRITICAL[len(values) - 1] * statistics.stdev(values)
            / math.sqrt(len(values)))
    return mean - half, mean + half


def exact_signflip(texts):
    """Exact two-sided sign-flip p value for the mean of decimal strings.

    Values are scaled to integers so every signed sum is exact.
    """
    values = [Decimal(t) for t in texts]
    places = max(-v.as_tuple().exponent for v in values)
    integers = [int(v.scaleb(places)) for v in values]
    counts = {0: 1}
    for value in integers:
        updated = Counter()
        for total, count in counts.items():
            updated[total + value] += count
            updated[total - value] += count
        counts = updated
    cutoff = abs(sum(integers))
    extreme = sum(c for total, c in counts.items() if abs(total) >= cutoff)
    return extreme / (1 << len(integers))


def holm(pvalues):
    order = sorted(range(len(pvalues)), key=lambda i: (pvalues[i], i))
    adjusted = [0.0] * len(pvalues)
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running,
                      min(1.0, (len(pvalues) - rank) * pvalues[index]))
        adjusted[index] = running
    return adjusted


def percentile(sorted_values, p):
    x = (len(sorted_values) - 1) * p
    i = int(x)
    if i == len(sorted_values) - 1:
        return sorted_values[-1]
    f = x - i
    return sorted_values[i] * (1 - f) + sorted_values[i + 1] * f


def bootstrap(diffs, seed, resamples=5000):
    rng = random.Random(seed)
    n = len(diffs)
    estimates = sorted(
        math.fsum(diffs[rng.randrange(n)] for _ in range(n)) / n
        for _ in range(resamples))
    return percentile(estimates, 0.025), percentile(estimates, 0.975)


def check_primary(output):
    run = rows("data/primary/run_level_640.csv")
    cell = {(r["scenario"], r["algorithm"], int(r["trial_index"])): r
            for r in run}
    for r in rows("data/primary/scenario_algorithm_summary.csv"):
        block = [cell[(r["scenario"], r["algorithm"], t)] for t in range(20)]
        label = f"primary summary {r['scenario']}/{r['algorithm']}"
        expect(label + " battery",
               statistics.fmean(float(b["battery_Wh"]) for b in block),
               r["mean_battery_Wh"], 1e-6)
        expect(label + " completed",
               statistics.fmean(int(b["completed"]) for b in block),
               r["mean_completed"], 1e-9)
        expect(label + " over 300 ms",
               sum(int(b["dispatch_over_300ms"]) for b in block),
               r["dispatch_over_300ms"], 0)

    corrected = []
    for r in rows("data/primary/paired_vs_hungarian.csv"):
        s, a, metric = r["scenario"], r["algorithm"], r["metric"]
        diffs = [float(cell[(s, a, t)][metric])
                 - float(cell[(s, "hungarian", t)][metric])
                 for t in range(20)]
        seed = (109000 + SCENARIOS.index(s) * 1000
                + ALGORITHMS.index(a) * 10 + METRICS.index(metric))
        low, high = bootstrap(diffs, seed)
        label = f"primary paired {s}/{a}/{metric}"
        expect(label + " mean", statistics.fmean(diffs),
               r["mean_paired_difference"], 1e-6)
        expect(label + " bootstrap low", low, r["bootstrap_95pct_lo"], 1e-6)
        expect(label + " bootstrap high", high,
               r["bootstrap_95pct_hi"], 1e-6)
        lower_is_better = "lower is better" in r["direction"]
        better = sum((d < -TIE_TOLERANCE) if lower_is_better
                     else (d > TIE_TOLERANCE) for d in diffs)
        worse = sum((d > TIE_TOLERANCE) if lower_is_better
                    else (d < -TIE_TOLERANCE) for d in diffs)
        corrected.append({
            "scenario": s, "algorithm": a, "metric": metric,
            "released_wins": r["wins"], "released_losses": r["losses"],
            "released_ties": r["ties"],
            "wins_tol_1e-6": better, "losses_tol_1e-6": worse,
            "ties_tol_1e-6": 20 - better - worse,
        })
    changed = [c for c in corrected
               if int(c["released_ties"]) != c["ties_tol_1e-6"]]
    print(f"PASS-CHECKED | primary: 32 summaries, {len(corrected)} paired "
          "bootstrap rows")
    print(f"NOTE | {len(changed)} of {len(corrected)} primary paired rows "
          "count floating-point noise (|difference| < 1e-6) as wins/losses:")
    for c in changed:
        print(f"       {c['scenario']} {c['algorithm']:13s} {c['metric']}: "
              f"released W/L/T {c['released_wins']}/{c['released_losses']}/"
              f"{c['released_ties']} -> {c['wins_tol_1e-6']}/"
              f"{c['losses_tol_1e-6']}/{c['ties_tol_1e-6']}")
    if output:
        with (output / "primary_paired_counts_tolerant.csv").open(
                "x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(corrected[0]))
            writer.writeheader()
            writer.writerows(corrected)


def check_ablation():
    paired = rows("data/ablation/holdout_paired.csv")
    inference = rows("data/ablation/step110d_paired_inference.csv")
    pvalues = []
    for r in inference:
        group = sorted((p for p in paired
                        if (p["scenario"], p["algorithm"])
                        == (r["scenario"], r["algorithm"])),
                       key=lambda p: int(p["trial_seed"]))
        energy = [p["alpha1_minus_alpha0_battery_Wh"] for p in group]
        wait = [p["alpha1_minus_alpha0_capped_wait_s"] for p in group]
        values = [float(x) for x in energy]
        low, high = t_interval(values)
        p = exact_signflip(energy)
        pvalues.append(p)
        label = f"ablation {r['scenario']}/{r['algorithm']}"
        expect(label + " mean", statistics.fmean(values),
               r["alpha1_minus_alpha0_battery_Wh"], 1e-4)
        expect(label + " CI low", low, r["mean_energy_delta_ci95_low_Wh"], 1e-4)
        expect(label + " CI high", high,
               r["mean_energy_delta_ci95_high_Wh"], 1e-4)
        expect(label + " p", p, r["energy_signflip_two_sided_p"], 1e-9)
        expect(label + " wait p", exact_signflip(wait),
               r["wait_signflip_two_sided_p"], 1e-9)
    for r, adjusted in zip(inference, holm(pvalues)):
        expect(f"ablation {r['scenario']}/{r['algorithm']} Holm", adjusted,
               r["energy_holm_adjusted_p"], 1e-6)
    print("PASS-CHECKED | ablation: 4 paired comparisons with Holm")


def check_s5():
    s5 = {(r["algorithm"], int(r["trial_index"])): r
          for r in rows("data/s5/run_level_160.csv")}
    control = [int(s5[("hungarian", t)]["completed"]) for t in range(20)]
    released = rows("data/s5/step117d_s5_paired_vs_hungarian.csv")
    pvalues = []
    for r in released:
        diffs = [int(s5[(r["algorithm"], t)]["completed"]) - control[t]
                 for t in range(20)]
        low, high = t_interval(diffs)
        p = exact_signflip([str(d) for d in diffs])
        pvalues.append(p)
        label = f"S5 {r['algorithm']}"
        expect(label + " mean", statistics.fmean(diffs),
               r["mean_diff_completed_per_100_requests"], 1e-9)
        expect(label + " CI low", low, r["paired_t_95ci_low_unadjusted"], 1e-6)
        expect(label + " CI high", high,
               r["paired_t_95ci_high_unadjusted"], 1e-6)
        expect(label + " p", p, r["two_sided_exact_signflip_p"], 1e-6)
    for r, adjusted in zip(released, holm(pvalues)):
        expect(f"S5 {r['algorithm']} Holm", adjusted,
               r["holm_p_7_fulfillment_tests"], 1e-5)

    for r in rows("data/s5/step117d_s5_algorithm_summary.csv"):
        group = [s5[(r["algorithm"], t)] for t in range(20)]
        label = f"S5 summary {r['algorithm']}"
        expect(label + " completed",
               sum(int(g["completed"]) for g in group), r["completed"], 0)
        expect(label + " battery",
               statistics.fmean(float(g["battery_Wh"]) for g in group),
               r["gross_battery_Wh_per_run_mean"], 1e-6)
        expect(label + " over 300 ms",
               sum(int(g["over_300ms"]) for g in group), r["over_300ms"], 0)

    primary = {(r["algorithm"], int(r["trial_index"])): r
               for r in rows("data/primary/run_level_640.csv")
               if r["scenario"] == "S4"}
    for r in rows("data/s5/step117d_s5_full_soc_s4_context.csv"):
        label = f"S5 context {r['algorithm']}"
        expect(label + " S4 completed",
               sum(int(primary[(r["algorithm"], t)]["completed"])
                   for t in range(20)), r["s4_full_soc_completed"], 0)
        expect(label + " S4 battery",
               statistics.fmean(float(primary[(r["algorithm"], t)]
                                      ["battery_Wh"]) for t in range(20)),
               r["s4_full_soc_mean_battery_Wh_per_run"], 1e-6)
    print("PASS-CHECKED | S5: 7 paired tests with Holm, 8 summaries, "
          "8 S4 context rows")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output",
                        help="New folder for the tolerance-based counts CSV.")
    args = parser.parse_args()
    output = None
    if args.output:
        output = Path(args.output).expanduser().resolve()
        if output == ROOT or ROOT in output.parents:
            parser.error("--output must be outside the repository.")
        output.mkdir(parents=True, exist_ok=False)

    print("===== RECHECK RELEASED STATISTICS FROM RELEASED CSV FILES =====")
    check_primary(output)
    check_ablation()
    check_s5()
    if failures:
        for failure in failures:
            print("FAIL |", failure)
        raise SystemExit(f"FAIL: {len(failures)} recomputed value(s) differ")
    print("===== ALL RECOMPUTED STATISTICS MATCH THE RELEASED FILES =====")
    if output:
        print("Tolerance-based counts:",
              output / "primary_paired_counts_tolerant.csv")


if __name__ == "__main__":
    main()
