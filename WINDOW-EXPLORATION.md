# Offline observation-window exploration

Exploratory source-window classification only. This is not final detector validation,
live inference timing, or a change to the deployed detector. No hyperparameter selection,
resampling, threshold changes or feature expansion is performed.

## Frozen policy (version 1)

Start from each trial's first original service observation, retaining the shortened
initial window. Group 1/6/8/10 consecutive observations in recorded order without overlap.
Discard incomplete tails; never combine runs. Keep the final observation's three gauges;
sum the two counter deltas. Preserve actual boundaries/durations. Recalculate overlap
labels from independent ground truth and exclude windows strictly straddling attack closure.
Keep the manifest's original whole-trial splits. Do not alter alignment after seeing metrics.
The policy and its SHA-256 are embedded in the reconstruction manifest and checked by training.

The inputs are nominal one-second records, not exact one-second samples. Actual durations
are retained rather than rounded or normalized. Missing/reset/invalid records cause rejection,
not silent bridging. Negative/fractional counter deltas are invalid. An unreported reset that
does not produce a negative delta cannot be independently ruled out from these logs alone.

## Commands (inside Ubuntu)

Use a separate checkout and new output paths. Do not run against the deployed model outputs.

```bash
export PYTHONDONTWRITEBYTECODE=1
export EECE499_V2_SOURCE=/home/roua-hc/EECE499/eece499-testbed
python3 -B -m unittest discover -s tests -p test_window_reconstruction.py -v
python3 -B reconstruct_windows.py --source-root "$EECE499_V2_SOURCE" --output /path/to/new/datasets
/home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python -B compare_window_forests.py \
  --datasets /path/to/new/datasets --output /path/to/new/models-and-results \
  --baseline-root "$EECE499_V2_SOURCE/models/rf_finalv2_5features"
```

Both output roots must not already exist. Training uses exactly 200 trees, max depth 4,
minimum leaf size 2, balanced class weights and random seed 499; only training rows are fitted.
Validation and test predictions never select a model. Undefined ratios are JSON null.
All saved models are exploratory alternatives; no automatic deployment/freezing occurs.

`comparison.json` reports split/scenario confusion counts, ratios, class sizes and independent
trial counts; each window has a model, detailed metrics and prediction CSVs. The one-second
report explicitly checks previous aggregate metrics and individual saved prediction rows.
The reconstruction manifest contains input/output hashes and per-trial exclusions/tails.

## Interpretation limits

At 8/10 seconds there are only two positive test windows from two independent attack trials.
Window variants are paired views of the same original data, not additional independent trials.
Existing held-out data have been inspected; this is exploratory reuse, not a new untouched test.
Closure exclusions and endpoint gauges can suppress evidence of short attacks. The V2 workloads
are not identical to the planned six-second attack or the current legitimate-slow generator.
No final window is selected from this comparison alone. Future live aggregation must implement
the same contract independently of synchronization; changing sample_interval alone has not
been established equivalent. Offline classification does not establish attack-to-alert delay.

## Plotting and executed run

`plot_window_comparison.py --input /path/to/comparison.json --output /path/to/new/figures`
uses Matplotlib to create PNG/PDF curves, absolute-count confusion matrices and flat split/scenario
metric CSVs. It reads results only. For this run, plotting used existing Windows Matplotlib 3.11.2;
no packages were installed in the VM's research environments. Fitting and reconstruction were
executed inside Ubuntu. The VM artifact root is `/home/roua-hc/EECE499/window-exploration-v1`.
See `exploratory_reports/window-v1.md` and `.json` for actual results, provenance and limitations.
