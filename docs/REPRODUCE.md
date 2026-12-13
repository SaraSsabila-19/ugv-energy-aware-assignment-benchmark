# Reproducing the UGV Benchmark Evidence

## Study

A Reproducible Energy-Aware Benchmarking Framework for
Real-Time Assignment in Autonomous UGV Fleets.

This is a simulation-based comparison of eight existing
assignment algorithms, not a new algorithm proposal.

## Experimental scope

| Campaign | Runs |
|---|---:|
| Primary S1-S4 | 640 |
| Battery-stress S5 | 160 |
| Energy-weighting ablation | 144 |
| Exploratory physics sensitivity | 56 |
| Total | 1,000 |

## 1. Verify the published datasets

From the repository root, run:

    python3 scripts/verify_public_results.py

This requires only Python's standard library.

The checker verifies the accepted simulator SHA-256,
the SHA-256 of all 55 files listed in
`verification/public_file_derivations.csv` (including the
ablation, sensitivity, timing and input files), primary
and S5 manifest identities, archive indexes, run counts,
that every scenario-algorithm cell holds trials 0-19 with
seed 1001 + 1000 x trial, workload matching, and selected
published completion and dispatch statistics.

It does not rerun the original simulations or validate
every raw event.

## 1a. Recompute the published statistics

From the repository root, run:

    python3 analysis/recheck_from_release.py

This also requires only Python's standard library. It
recomputes, from the released CSV files only, the primary
summaries and paired bootstrap intervals, the ablation
t intervals, exact sign-flip p values and Holm adjustment,
and the S5 t intervals, exact sign-flip p values, Holm
adjustment, summaries and S4 context.

It also lists the primary paired rows whose win/loss
counts include floating-point noise (see section 9).
`--output DIR` writes tolerance-based counts to a new
folder outside the repository.

## 1b. Rerun individual simulations

The frozen simulator reads `utp_graph.graphml` and
`hotspot_locations.csv` from its own folder. Its
command-line defaults are not the benchmark settings; for
example, the default depot layout is `single`. Running
`src/frozen/app.py` directly therefore fails, or gives
numbers that differ from the released data.

Use the wrapper instead. It checks the three SHA-256
values, stages the files in a new folder outside the
repository, and applies the exact options and environment
variables of the original campaign controllers:

    python3 scripts/run_frozen_case.py --campaign primary \
        --scenario S4 --algorithm hungarian --trial-index 0 \
        --workdir ~/ugv-case --compare

    python3 scripts/run_frozen_case.py --campaign s5 \
        --algorithm roundrobin --trial-index 9 \
        --workdir ~/ugv-s5-case --compare

`--alpha-energy 0` runs the alpha=0 arm of the
energy-weighting ablation (primary campaign only; no
`--compare`).

The Python environment must contain the packages in
`requirements.txt`; OSMnx also needs `scikit-learn`.

Outcome values do not depend on wall-clock time, so they
can be compared across machines; dispatch timings cannot.

## 2. Accepted implementation

Frozen simulator:

    src/frozen/app.py

Expected SHA-256:

    7b52bb550414469937da3098f91313b366137d43bd48b8465b840a97bffeb0a0

The original road graph and demand hotspots are in inputs/.

Primary controller:

    scripts/campaigns/step108_full640_controller.py

Its source is identified from the research workflow, but
the original checkpoint does not record its controller
SHA-256.

Authenticated S5 controller:

    scripts/campaigns/step117c_s5_full160_campaign_kernelguard_v2.py

Its SHA-256 matches the accepted S5 checkpoint.

## 3. Recorded environment

The primary environment records CPython 3.14.4,
Linux x86-64, and kernel 7.0.0-38-generic.

The S5 execution used kernel 7.0.0-42-generic.
Therefore, timing results across environments should
not be treated as hardware-independent measurements.

The 64 recorded package versions are in requirements.txt.
This is an environment snapshot, not a tested portable
dependency lockfile.

Clean-environment installation and execution remain to
be independently validated.

## 4. Experimental evidence

Primary results:

    data/primary/
    config/primary/
    verification/primary/

S5 results:

    data/s5/
    config/s5/
    verification/s5/

Energy-weighting ablation:

    data/ablation/

Exploratory physics sensitivity:

    data/sensitivity/

Computational timing:

    data/timing/
    verification/timing/

Original analysis programs:

    analysis/

Original campaign and experiment scripts:

    scripts/

The recorded analysis scripts are archived unchanged.
Some retain assumptions about original directory layouts.
A portable, end-to-end analysis workflow has not yet
been independently demonstrated.

## 5. Statistical evaluation

The primary benchmark uses 20 paired seeds per
scenario and algorithm. Its paired comparisons with
Hungarian (`data/primary/paired_vs_hungarian.csv`)
use unadjusted 95% paired percentile-bootstrap
intervals (5,000 resamples), not t intervals, and no
hypothesis tests.

Energy-weighting ablation inference uses 18 non-pilot
paired seeds, with four Holm-adjusted comparisons.

S5 inference uses 20 paired seeds, with seven
Holm-adjusted comparisons against Hungarian. The two
pilot seeds (1001 and 2001) are included; for Greedy
and Hungarian those S5 runs are identical to the pilot
runs at 25% SOC.

The ablation and S5 confidence intervals are unadjusted
paired Student-t intervals. Exact sign-flip testing
is used for the specified paired hypothesis tests.

## 6. Archive integrity and availability

The public run-level CSV archive fields have been
converted to verified paths relative to the original
research_revision_v2 directory.

Original and transformed file checksums are recorded in:

    verification/public_file_derivations.csv

Original archive checksum inventories are retained.
They do not mean that the complete raw archives are
present in this GitHub collection.

The complete raw-run directories and original compact
evidence packages are preserved separately.

A permanent public raw-data location and DOI have not
yet been finalized.

## 7. Scientific limitations

This study is simulation-only.

The vehicle battery-energy model has not been physically
validated against operating UGV measurements.

The 300 ms computational budget is an empirical timing
target, not a hard real-time guarantee.

The modeled battery reserve should not be interpreted
as a universally enforced physical BMS cutoff.

Successful data verification does not establish
independent external replication.

## 8. Additional requirements for full reproduction

Full execution requires the original configuration,
supported runtime dependencies, route-network and
hotspot files, controller procedures, and access to
the relevant raw-run archives.

Review the controller code and its output-directory
assumptions before launching any experimental campaign.
Do not overwrite the accepted historical archives.

## 9. Model and metric properties to report

These properties follow from the frozen source code.
They are not errors in the released data, but they
limit how the results can be interpreted.

- The battery energy that is executed is the same
  prediction that the dispatcher ranks with: a leg
  that differs from its prediction by more than
  1e-6 Wh stops the run. Energy-aware dispatch
  therefore has exact energy information. Traction
  energy is `max(0, force)`; there is no
  regenerative braking. Roads are flat: the force
  model has no elevation or grade term.
- Every vehicle that is idle at its home depot is
  plugged in. The model has no charger count and no
  charging queue.
- A run stops when the last vehicle is back at its
  depot. Charging after that time is not modelled,
  so `grid_Wh` depends on each run's length and on
  the final battery state. It is not a like-for-like
  energy cost between algorithms. Use the gross
  battery withdrawal (`battery_Wh`), or add the
  energy needed to restore a common final state.
- A vehicle that is driving back to its depot cannot
  receive a new request until it arrives
  (`SharedRideEngine.eligible`).
- Hungarian, MCMF and Auction all maximise the number
  of assignments and then minimise the total cost, so
  they differ mainly in tie-breaking. Vehicles that
  start at the same depot with the same charge are
  interchangeable, so equal-cost ties are common.
  "Greedy Min-Max" (`assign_greedy_minmax`) is an
  exact bottleneck assignment, not a greedy method.
- In `data/primary/paired_vs_hungarian.csv`, a seed
  counts as a tie only if the difference is exactly
  0.0. Battery differences of about 1e-11 Wh come
  from summation order when two algorithms make the
  same decisions with interchangeable vehicles, and
  were counted as wins or losses. In 15 of the 84
  rows the counts change with a 1e-6 tolerance; for
  example, S2 MCMF battery changes from 7/6/7 to
  0/0/20 wins/losses/ties. The column
  `same_assignment_trace_as_hungarian_seeds` in the
  scenario summary is 0 for every algorithm for the
  same reason: it compares vehicle IDs exactly.
- About 96% of the summed dispatch time is cost-matrix
  construction, which is the same code for every
  algorithm. Differences in dispatch time between
  algorithms therefore mostly reflect the route plans
  that each algorithm produces, not solver speed.


## Timing-evidence interpretation

See [Computational Timing Evidence and Interpretation](TIMING_EVIDENCE_INTERPRETATION.md) for the independently recalculated phase attribution, repeatability limitations, and qualified manuscript wording.
