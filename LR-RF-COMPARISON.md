# Prospective LR/RF validation comparison

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

Reuse eece499-rf-comparison, starting at 679bd8d. No new worktree, raw collection,
window reconstruction, live aggregation or RF refit is part of this stage. Frozen
raw/reconstruction/RF artifacts remain read-only; all new outputs are separate.

## LR fitting and classification policy A

For each nominal W=1/3/6/8/10/15/20/25, fit three independent sklearn Pipelines:
training-only StandardScaler followed by LogisticRegression. C=0.1/1/10, balanced
weights, pure L2 (sklearn 1.9 l1_ratio=0.0), deterministic lbfgs, random_state=499,
tol=1e-8, max_iter=10000. The installed penalty= parameter is deprecated, so it is
not passed. Default binary predict at probability threshold 0.5 is retained;
exact decision ties choose class 0. No threshold or extra-parameter tuning occurs.

Only the five frozen features enter X in their existing order. Their raw units are
connections, requests, seconds, count/actual window, count/actual window. Category,
intensity, labels, timing and witness records are not features. Scaler means/variances
and model parameters are fitted exclusively on the 30 training trials. Select C per W
by validation F1, smaller C on exact ties. Record warnings/n_iter; stop on failed
convergence rather than silently selecting a nonconverged model.

Policy A is exactly the existing classification-eligible source-window policy:
closure-straddling groups are excluded from sample and event evaluation; all nine
actual validation attacks remain in the event denominator. RF policy-A scores and
event records are checked against their frozen originals and never overwritten.

## Frozen operational policy B (declared before comparative results)

Use every completed validation group, including closure-straddling groups, for
prediction with the already-selected models. Event attribution requires:

1. The same validation trial as the independently recorded actual attack.
2. Strict temporal source-window overlap: window_start < attack_end and
   window_end > attack_start. Positives merely after onset or after closure without
   overlap do not count as detections.
3. An attack-period source witness among that group's constituent observations:
   sourceStatusEnd in [attack_start, attack_end), no later than window end, with
   incomplete_http_requests > 0. The constituent read end must also be within the
   completed group. Overlapping but unwitnessed positives are recorded, not attributed.
4. Feature availability no later than attack_start + 60 seconds, inclusive. This
   horizon is the existing frozen collection attribution horizon, not a tuned value.

The first qualifying prediction=1 ordered by feature_available_ns, window end and
sample ID determines the event. Availability strictly before closure is active;
availability at/after closure is late. Otherwise missed. Count each of the nine
events exactly once. Miss delays are null, never zero. Report covered events,
conditional recall and all-event recall, active/late/missed counts, detected-event
delay denominators and both window-end/feature-ready delay definitions.

The witness is an offline attribution audit, not a model input or an online oracle.
It confirms attack-period incomplete activity in the contributing raw telemetry;
it cannot isolate which connection or feature caused a classifier's positive score.
The aggregates do not identify individual malicious connections. No causal model
explanation or network/freshness measurement follows from temporal attribution.

Measurement, last raw source observation and last completed-window horizons are
reported separately. Discarded incomplete tails can shorten completed-window
coverage even when the 60-second raw measurement horizon is complete. Record
whether a tail overlaps attack evidence; do not silently remove an event or assign
a zero delay. Windows after attack closure without source overlap cannot rescue
an event merely because the model emits an unrelated benign false positive.

## Data protection and reproducibility

The runtime file guard blocks all prospective held-out raw paths and frozen-input
writes. Raw access is restricted to three files for each of the nine validation
attack trials: collector, independent truth and integration result, hash-checked
against the frozen reconstruction manifest. No training/test raw records are read.
Train/validation feature matrices still come only from the existing eligible CSVs.
All-window JSON records are filtered to validation before operational prediction.

The separate verifier fits LR pipelines again on training only; checks scaler
means/variances, coefficients, convergence, predictions, category metrics and C
selection; recomputes both policies independently; and verifies all frozen hashes.
It never calls RF.fit. All selected RF models are loaded read-only, not retrained.

## Ubuntu commands

~~~sh
cd /home/roua-hc/EECE499/eece499-rf-comparison
PYTHONDONTWRITEBYTECODE=1 /home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python -B -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 /home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python -B compare_prospective_lr_rf.py \
  --inputs /home/roua-hc/EECE499/prospective-window-reconstruction-v1 \
  --rf /home/roua-hc/EECE499/prospective-rf-window-comparison-v1 \
  --output /home/roua-hc/EECE499/prospective-lr-rf-comparison-v1
PYTHONDONTWRITEBYTECODE=1 /home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python -B verify_lr_rf_comparison.py \
  --output /home/roua-hc/EECE499/prospective-lr-rf-comparison-v1
~~~

Outputs include all LR candidate models/metrics/predictions, selected C per W,
comparative-summary.csv, category metrics, all-window validation predictions,
per-event detection CSV and detailed JSON witness evidence, frozen policy,
provenance and independent verification. Publication plots read the verified new
comparison only and distinguish A/B, RF/LR, primary/exploratory windows. Plotting
may use the existing Windows Matplotlib installation; no VM package installation
is necessary. All prior artifacts remain unchanged.

Any final-window/classifier recommendation is provisional evidence for review,
not automatic finalization or deployment. Nine validation attacks and selection
on the same validation split limit generalization. Offline feature-ready timing
omits model computation, synchronization, Ditto, polling and network effects.
