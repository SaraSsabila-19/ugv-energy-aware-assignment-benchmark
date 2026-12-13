#!/usr/bin/env python3
"""Rerun one benchmark case with the frozen simulator and compare it.

The frozen src/frozen/app.py loads utp_graph.graphml and
hotspot_locations.csv from its own folder and writes results/ into
the working directory. Its command-line defaults also differ from the
benchmark settings: for example, the default depot layout is "single".
Running it directly from this repository therefore fails, or gives
results that differ from the released data.

This script:

1. checks the SHA-256 of the frozen simulator and both input files;
2. copies them into a new folder outside the repository;
3. runs one case with the exact options and environment variables used by
   scripts/campaigns/step108_full640_controller.py (primary S1-S4) or
   scripts/campaigns/step117c_s5_full160_campaign_kernelguard_v2.py (S5);
4. with --compare, compares the outcome with the released run-level row.

Only the Python standard library is used here. The simulator itself needs
the packages in requirements.txt (osmnx also needs scikit-learn).

Examples:

    python3 scripts/run_frozen_case.py --campaign primary --scenario S4 \
        --algorithm hungarian --trial-index 0 --workdir ~/ugv-case --compare

    python3 scripts/run_frozen_case.py --campaign s5 \
        --algorithm roundrobin --trial-index 9 --workdir ~/ugv-s5 --compare
"""

from pathlib import Path
from hashlib import sha256
import argparse
import csv
import json
import math
import os
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

FILES = {
    "src/frozen/app.py":
        "7b52bb550414469937da3098f91313b366137d43bd48b8465b840a97bffeb0a0",
    "inputs/utp_graph.graphml":
        "ebd138a83763f11172e079f40457b371be7eebcd2e3aa018aeda13d9d70114f4",
    "inputs/hotspot_locations.csv":
        "6a55a275f2ac18ab383d2efcd67a31250602503a62fa3c5bf2f3f504ae0b979d",
}

SCENARIOS = ("S1", "S2", "S3", "S4")
ALGORITHMS = ("greedy", "hungarian", "mcmf", "auction", "random",
              "roundrobin", "greedy_minmax", "annealing")

# Settings fixed by both campaign controllers.
ENVIRONMENT = {
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONHASHSEED": "0",
    "V2_DEPOT_LAYOUT": "three",
    "V2_THREE_DEPOT_IDS": "P02,P08,P16",
}


def file_sha256(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def read_rows(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def command(scenario, algorithm, trial, soc, alpha):
    return [
        sys.executable, "app.py", "--headless",
        "--scenario", scenario, "--algorithm", algorithm,
        "--trial-index", str(trial),
        "--max-sim-s", "14400", "--flush-every", "200",
        "--depot-layout", "three",
        "--dispatch-window-s", "30", "--dispatch-urgent-slack-s", "60",
        "--initial-soc-range", soc, soc,
        "--alpha-energy", alpha, "--beta-time", "1",
        "--soc-cost-weight", "0", "--cost-mode", "normalized",
        "--energy-reference-wh", "100", "--time-reference-s", "600",
    ]


def outcome(folder):
    summary = read_rows(folder / "run_summary.csv")[0]
    vehicles = read_rows(folder / "vehicle_results.csv")
    status = json.loads((folder / "headless_status.json").read_text())
    return {
        "completed": int(summary["completed_requests"]),
        "battery_Wh": math.fsum(
            float(v["energy_consumed_Wh"]) for v in vehicles),
        "grid_Wh": float(summary["total_grid_import_Wh"]),
        "total_distance_km": float(summary["total_distance_km"]),
        "mean_deadline_limited_pickup_wait_s":
            float(summary["mean_deadline_limited_pickup_wait_s"]),
        "dispatch_count": len(
            read_rows(folder / "dispatch_invocation_events.csv")),
        "energy_blocked_pair_evaluations":
            status["energy_blocked_pair_evaluations"],
        "canonical_workload_sha256":
            file_sha256(folder / "canonical_requests.csv"),
    }


def released(campaign, scenario, algorithm, trial):
    """Released values for this case, keyed like outcome()."""
    if campaign == "primary":
        row = next(
            r for r in read_rows(ROOT / "data/primary/run_level_640.csv")
            if (r["scenario"], r["algorithm"], r["trial_index"])
            == (scenario, algorithm, str(trial)))
        workloads = {
            (r["scenario"], r["trial_index"]): r["canonical_workload_sha256"]
            for r in read_rows(
                ROOT / "data/primary/paired_workload_hashes_80.csv")}
        return {
            "completed": int(row["completed"]),
            "battery_Wh": float(row["battery_Wh"]),
            "grid_Wh": float(row["grid_Wh"]),
            "total_distance_km": float(row["total_distance_km"]),
            "mean_deadline_limited_pickup_wait_s":
                float(row["mean_deadline_limited_pickup_wait_s"]),
            "dispatch_count": int(row["dispatch_count"]),
            "canonical_workload_sha256":
                workloads[(scenario, str(trial))],
        }
    row = next(
        r for r in read_rows(ROOT / "data/s5/run_level_160.csv")
        if (r["algorithm"], r["trial_index"]) == (algorithm, str(trial)))
    return {
        "completed": int(row["completed"]),
        "battery_Wh": float(row["battery_Wh"]),
        "grid_Wh": float(row["grid_Wh"]),
        "dispatch_count": int(row["dispatches"]),
        "energy_blocked_pair_evaluations":
            int(row["energy_blocked_pair_evaluations"]),
        "canonical_workload_sha256": row["canonical_workload_sha256"],
    }


def main():
    parser = argparse.ArgumentParser(
        description="Rerun one frozen benchmark case in an isolated folder.")
    parser.add_argument("--campaign", choices=("primary", "s5"),
                        required=True)
    parser.add_argument("--scenario", choices=SCENARIOS,
                        help="Required for primary; S5 always runs S4.")
    parser.add_argument("--algorithm", choices=ALGORITHMS, required=True)
    parser.add_argument("--trial-index", type=int, required=True,
                        choices=range(20), metavar="0-19")
    parser.add_argument("--alpha-energy", choices=("0", "1"), default="1",
                        help="Primary only; 0 reproduces the ablation arm.")
    parser.add_argument("--workdir", required=True,
                        help="New folder outside the repository.")
    parser.add_argument("--compare", action="store_true",
                        help="Compare with the released run-level row.")
    args = parser.parse_args()

    if args.campaign == "primary":
        if args.scenario is None:
            parser.error("--scenario is required for the primary campaign.")
        scenario, soc = args.scenario, "1.0"
    else:
        if args.scenario not in (None, "S4"):
            parser.error("S5 is scenario S4 with 25% initial SOC.")
        if args.alpha_energy != "1":
            parser.error("S5 used --alpha-energy 1 only.")
        scenario, soc = "S4", "0.25"

    if args.compare and args.alpha_energy != "1":
        parser.error("Only alpha=1 runs have released run-level rows.")

    workdir = Path(args.workdir).expanduser().resolve()
    if workdir == ROOT or ROOT in workdir.parents:
        parser.error("--workdir must be outside the repository.")
    if workdir.exists():
        parser.error("--workdir already exists; refusing to overwrite.")

    for relative, expected in FILES.items():
        if file_sha256(ROOT / relative) != expected:
            raise SystemExit("FAIL: checksum differs: " + relative)

    workdir.mkdir(parents=True)
    for relative in FILES:
        shutil.copyfile(ROOT / relative, workdir / Path(relative).name)

    cmd = command(scenario, args.algorithm, args.trial_index,
                  soc, args.alpha_energy)
    print("Working folder:", workdir)
    print("Command:", " ".join(cmd[1:]))
    with (workdir / "stdout.log").open("w") as out, \
            (workdir / "stderr.log").open("w") as err:
        process = subprocess.run(
            cmd, cwd=workdir, env={**os.environ, **ENVIRONMENT},
            stdout=out, stderr=err, timeout=1800, check=False)
    if process.returncode != 0:
        raise SystemExit(
            f"FAIL: simulator exit code {process.returncode}; "
            f"see {workdir / 'stderr.log'}")

    folders = [p for p in (workdir / "results").iterdir() if p.is_dir()]
    if len(folders) != 1:
        raise SystemExit("FAIL: expected one results folder")
    result = outcome(folders[0])
    print("Results folder:", folders[0])

    if not args.compare:
        for name, value in result.items():
            print(f"{name:40s} {value}")
        return

    reference = released(args.campaign, scenario, args.algorithm,
                         args.trial_index)
    differences = 0
    for name, expected in reference.items():
        got = result[name]
        if isinstance(expected, float):
            same = abs(got - expected) <= 1e-6
        else:
            same = got == expected
        differences += not same
        print(f"{'MATCH' if same else 'DIFF ':5s} {name:40s} "
              f"rerun={got} released={expected}")
    if differences:
        raise SystemExit(f"FAIL: {differences} value(s) differ")
    print("PASS: rerun matches the released row (tolerance 1e-6)")


if __name__ == "__main__":
    main()
