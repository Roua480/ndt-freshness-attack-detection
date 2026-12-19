# Exploratory observation-window comparison

All reconstruction, tests and fitting executed inside the research Ubuntu VM. Plots were rendered on Windows using existing Matplotlib 3.11.2, from the unchanged VM result JSON; no VM plotting packages were installed.

## Scope and preservation

- Base: babc373c5e1e28416c250ffb109dc86d47c0d9ef; VM source commit: 74959877f52533b5a11b79bd037ecc5ce878c3de.
- Isolated checkout: /home/roua-hc/EECE499/eece499-window-exploration; branch codex/offline-window-exploration.
- Artifact root: /home/roua-hc/EECE499/window-exploration-v1; datasets/ and models-and-results/ are separate from historical outputs.
- No live pipeline, deployed model, original data, paper or experiment traffic changed.
- Policy SHA-256: 2468a4b1beecb58978178d8fdb26703f68b24f201974ada80ba98bffe9575d87. Anchor, count-based non-overlap, shortened first observation, tail discard, endpoint gauges, summed deltas and closure exclusions were frozen before fitting.
- Fixed RF: 200 trees, depth 4, leaf size 2, balanced weights, seed 499; training rows only. No tuning or threshold changes.
- One-second data reproduce all 1760 original rows semantically. Previous metrics and individual prediction rows match on all three splits.

## Actual commands and test result

Executed from the isolated checkout, with PYTHONDONTWRITEBYTECODE=1 and EECE499_V2_SOURCE=/home/roua-hc/EECE499/eece499-testbed:

```bash
/usr/bin/python3 -B -m unittest discover -s tests -v
/usr/bin/python3 -B reconstruct_windows.py --source-root /home/roua-hc/EECE499/eece499-testbed --output /home/roua-hc/EECE499/window-exploration-v1/datasets
/home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python -B compare_window_forests.py --datasets /home/roua-hc/EECE499/window-exploration-v1/datasets --output /home/roua-hc/EECE499/window-exploration-v1/models-and-results --baseline-root /home/roua-hc/EECE499/eece499-testbed/models/rf_finalv2_5features
```

Actual output: `Ran 38 tests in 0.887s; OK` (28 existing regression + 10 new checks; 0 failed, 0 skipped). Reconstruction and training both exited 0. Expected feasibility counts all matched. See tests.log, reconstruction.log and training.log in vm-artifacts/.

## Split results

Metrics are source-window classification, not current-state or event detection. Percentages below; undefined ratios are N/A. CM order is TN / FP / FN / TP.

| Window (s) | Split | Total | Benign | Malicious | CM | Precision % | Recall % | F1 % | FPR % |
|---:|---|---:|---:|---:|---|---:|---:|---:|---:|
| 1 | train | 1056 | 991 | 65 | 970 / 21 / 0 / 65 | 75.58 | 100.00 | 86.09 | 2.12 |
| 1 | validation | 352 | 332 | 20 | 319 / 13 / 0 / 20 | 60.61 | 100.00 | 75.47 | 3.92 |
| 1 | test | 352 | 333 | 19 | 319 / 14 / 0 / 19 | 57.58 | 100.00 | 73.08 | 4.20 |
| 6 | train | 156 | 146 | 10 | 143 / 3 / 0 / 10 | 76.92 | 100.00 | 86.96 | 2.05 |
| 6 | validation | 52 | 48 | 4 | 45 / 3 / 0 / 4 | 57.14 | 100.00 | 72.73 | 6.25 |
| 6 | test | 52 | 48 | 4 | 46 / 2 / 0 / 4 | 66.67 | 100.00 | 80.00 | 4.17 |
| 8 | train | 120 | 112 | 8 | 109 / 3 / 0 / 8 | 72.73 | 100.00 | 84.21 | 2.68 |
| 8 | validation | 40 | 38 | 2 | 37 / 1 / 0 / 2 | 66.67 | 100.00 | 80.00 | 2.63 |
| 8 | test | 40 | 38 | 2 | 36 / 2 / 0 / 2 | 50.00 | 100.00 | 66.67 | 5.26 |
| 10 | train | 84 | 77 | 7 | 74 / 3 / 0 / 7 | 70.00 | 100.00 | 82.35 | 3.90 |
| 10 | validation | 28 | 26 | 2 | 24 / 2 / 0 / 2 | 50.00 | 100.00 | 66.67 | 7.69 |
| 10 | test | 28 | 26 | 2 | 25 / 1 / 0 / 2 | 66.67 | 100.00 | 80.00 | 3.85 |

Every duration preserves 18 training, 6 validation and 6 test trials; independent attack-trial counts are 6 / 2 / 2. They are the same trials across durations, not new independent repetitions.

## Scenario results

| Window (s) | Split | Scenario | Total (benign / malicious) | CM | Precision % | Recall % | F1 % | FPR % |
|---:|---|---|---|---|---:|---:|---:|---:|
| 1 | train | normal | 354 (354 / 0) | 354 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 1 | train | legitimate-slow | 354 (354 / 0) | 333 / 21 / 0 / 0 | 0.00 | N/A | 0.00 | 5.93 |
| 1 | train | attack | 348 (283 / 65) | 283 / 0 / 0 / 65 | 100.00 | 100.00 | 100.00 | 0.00 |
| 1 | validation | normal | 118 (118 / 0) | 118 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 1 | validation | legitimate-slow | 118 (118 / 0) | 105 / 13 / 0 / 0 | 0.00 | N/A | 0.00 | 11.02 |
| 1 | validation | attack | 116 (96 / 20) | 96 / 0 / 0 / 20 | 100.00 | 100.00 | 100.00 | 0.00 |
| 1 | test | normal | 118 (118 / 0) | 118 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 1 | test | legitimate-slow | 118 (118 / 0) | 104 / 14 / 0 / 0 | 0.00 | N/A | 0.00 | 11.86 |
| 1 | test | attack | 116 (97 / 19) | 97 / 0 / 0 / 19 | 100.00 | 100.00 | 100.00 | 0.00 |
| 6 | train | normal | 54 (54 / 0) | 54 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 6 | train | legitimate-slow | 54 (54 / 0) | 51 / 3 / 0 / 0 | 0.00 | N/A | 0.00 | 5.56 |
| 6 | train | attack | 48 (38 / 10) | 38 / 0 / 0 / 10 | 100.00 | 100.00 | 100.00 | 0.00 |
| 6 | validation | normal | 18 (18 / 0) | 18 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 6 | validation | legitimate-slow | 18 (18 / 0) | 15 / 3 / 0 / 0 | 0.00 | N/A | 0.00 | 16.67 |
| 6 | validation | attack | 16 (12 / 4) | 12 / 0 / 0 / 4 | 100.00 | 100.00 | 100.00 | 0.00 |
| 6 | test | normal | 18 (18 / 0) | 18 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 6 | test | legitimate-slow | 18 (18 / 0) | 16 / 2 / 0 / 0 | 0.00 | N/A | 0.00 | 11.11 |
| 6 | test | attack | 16 (12 / 4) | 12 / 0 / 0 / 4 | 100.00 | 100.00 | 100.00 | 0.00 |
| 8 | train | normal | 42 (42 / 0) | 42 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 8 | train | legitimate-slow | 42 (42 / 0) | 39 / 3 / 0 / 0 | 0.00 | N/A | 0.00 | 7.14 |
| 8 | train | attack | 36 (28 / 8) | 28 / 0 / 0 / 8 | 100.00 | 100.00 | 100.00 | 0.00 |
| 8 | validation | normal | 14 (14 / 0) | 14 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 8 | validation | legitimate-slow | 14 (14 / 0) | 13 / 1 / 0 / 0 | 0.00 | N/A | 0.00 | 7.14 |
| 8 | validation | attack | 12 (10 / 2) | 10 / 0 / 0 / 2 | 100.00 | 100.00 | 100.00 | 0.00 |
| 8 | test | normal | 14 (14 / 0) | 14 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 8 | test | legitimate-slow | 14 (14 / 0) | 12 / 2 / 0 / 0 | 0.00 | N/A | 0.00 | 14.29 |
| 8 | test | attack | 12 (10 / 2) | 10 / 0 / 0 / 2 | 100.00 | 100.00 | 100.00 | 0.00 |
| 10 | train | normal | 30 (30 / 0) | 30 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 10 | train | legitimate-slow | 30 (30 / 0) | 27 / 3 / 0 / 0 | 0.00 | N/A | 0.00 | 10.00 |
| 10 | train | attack | 24 (17 / 7) | 17 / 0 / 0 / 7 | 100.00 | 100.00 | 100.00 | 0.00 |
| 10 | validation | normal | 10 (10 / 0) | 10 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 10 | validation | legitimate-slow | 10 (10 / 0) | 8 / 2 / 0 / 0 | 0.00 | N/A | 0.00 | 20.00 |
| 10 | validation | attack | 8 (6 / 2) | 6 / 0 / 0 / 2 | 100.00 | 100.00 | 100.00 | 0.00 |
| 10 | test | normal | 10 (10 / 0) | 10 / 0 / 0 / 0 | N/A | N/A | N/A | 0.00 |
| 10 | test | legitimate-slow | 10 (10 / 0) | 9 / 1 / 0 / 0 | 0.00 | N/A | 0.00 | 10.00 |
| 10 | test | attack | 8 (6 / 2) | 6 / 0 / 0 / 2 | 100.00 | 100.00 | 100.00 | 0.00 |

All false positives occur in legitimate-slow scenarios; no false negatives occur among retained positive windows. This does not prove all actual attacks would be detected live.

## Limitations and next data

1. At 8/10 s, the held-out positive class consists of two windows from two attack trials. An additional FP changes precision/F1 substantially. No window is selected from these results.
2. Excluding closure-straddling windows can remove short-attack evidence, and endpoint gauges can be zero after an attack. Nominal grouping spans measured, irregular durations and discards incomplete tails.
3. The same known V2 trials are reused; the test set has already been inspected. Curves are paired exploratory descriptions, not independent evidence or a new untouched holdout.
4. The original V2 attack durations/intensities and legitimate-slow generator do not exactly match the planned six-second live workload. Live aggregation equivalence has not been implemented or tested.
5. No live attack-to-decision delay, attack-event recall or synchronization effect is established by offline classification.

Recommended next collection, subject to approval: one common prospectively specified fine-grained block, not separate collection per window. A practical minimum confirmation block is 30 independent 60-second trials (10 normal, 10 legitimate-slow, 10 attack) using the intended live workload and predetermined onset phases. Preserve raw cumulative counters, endpoint gauges, source/read times, all errors and independent actual onset/closure timestamps. Derive all four windows with the frozen policy.

Reserve this new block for confirmation under a predeclared comparison protocol; do not repeatedly use it to tune models or select alignment. Ten attack trials improve over two but remain a small test, not a power-based guarantee. If more training/validation positives are required, collect a separate preassigned development block without consuming the reserved confirmation trials. Increasing benign run length alone does not create more independent attacks. Nominal time for the 30-trial block is 30 minutes plus unmeasured startup/cleanup/retries; a separate 30-trial development block would add 30 nominal minutes. No such collection was executed.

## Artifacts

- comparison.json: complete metrics, per-scenario results, versions, source hashes and baseline checks.
- vm-artifacts/: exact downloaded VM datasets, four new model bundles, prediction CSVs, reconstruction manifest and logs.
- figures/: comparison-curves.png/pdf, confusion-matrices.png/pdf, split-metrics.csv and scenario-metrics.csv.
- Models remain exploratory and were not copied to models/frozen_detector/.
