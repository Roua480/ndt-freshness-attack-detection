# Prospective train/validation Random Forest window comparison

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

This is a descriptive validation-stage comparison, not final window selection or
test-facing detector training. No prospective test data or original raw data are
opened. The historical train_finalv1_detector.py is inspected but never executed:
it loads a test split and is unsuitable for this stage.

## Fixed fitting and selection contract

For each nominal W=1/3/6/8/10/15/20/25 separately, fit the following three RFs on
window-Ws/train.csv only, in the existing row order:

| Candidate | Trees | Maximum depth | Minimum leaf samples |
|---|---:|---:|---:|
| 1 | 200 | 4 | 2 |
| 2 | 200 | 6 | 3 |
| 3 | 200 | None | 5 |

All use class_weight=balanced, random_state=499, n_jobs=-1, and remaining sklearn
defaults (recorded in the report). There is no scaling, imputation, resampling,
threshold change or cross-window fitting. Reject invalid/nonfinite inputs.

Only active_http_connections, incomplete_http_requests, max_incomplete_age_seconds,
accepted_connections_per_window and completed_requests_per_window enter X, in that
order, as float64. Labels, category, intensity, timing and provenance do not enter X.

Evaluate all candidates on validation.csv and choose the largest validation F1
at each W. On exact ties, keep the earliest historical candidate, as the older
script does. No overall winning W is selected. Primary W=1/3/6/8/10; 15/20/25 are
exploratory. Validation is used for RF selection, so selected scores are optimistic
descriptive evidence, not independent final generalization estimates.

Precision/recall/F1 use the historical zero_division=0 convention, with explicit
defined flags. Negative-only category recall is not meaningful; inspect its false
positives/FPR instead. Each confusion matrix has rows=true, columns=predicted,
with order normal/attack: [[TN,FP],[FN,TP]]. No probability threshold is optimized;
the sklearn model.predict decision is retained.

## Event association and offline timing

The validation catalogue contains nine actual attacks (three per intensity).
Every event stays in the denominator, including events with zero eligible positive
source windows. A detection requires prediction=1 on a classification-eligible,
source-positive window belonging to that event's trial. Positive predictions on
other windows are sample false positives and do not create event detections.

Report source coverage (covered/9), conditional detector event recall
(detected/covered), and all-event offline recall (detected/9) separately. A miss
with no eligible positive group is source-window-coverage limited, not a classifier
failure or a synchronization failure. Other covered misses are conditional
classifier misses. No technical model failure is silently treated as a valid miss.

The first detected opportunity is the positive eligible group with earliest
feature_available_ns, breaking ties by window end and sample ID. Report both that
group's window_end_ns minus actual attack start and feature_available_ns minus
actual attack start. Median delays include detected events only; the denominator
is always reported. They do not include live inference, polling, Ditto, delivery
delay/loss or NDT freshness. They are offline reconstructed opportunities, not
live detection timestamps or network synchronization latency. Changing coverage
can change the detected subset and its median delay.

## Enforcement and independent verification

A Python file audit hook denies all prospective raw/test reads and reconstruction
input writes. Only train/validation CSV matrices are fitted/predicted; the allowed
event catalogue supplies independent timing. Full reconstruction file hashes are
checked before/after. Trial/sample sets are disjoint across train/validation.

The independent verifier imports no comparison implementation. It checks saved
models, exact five feature names, fit sample identities, input/output hashes,
prediction provenance, confusion/category/event metrics and selection ties. It
fits all 24 configurations again using training rows only and requires identical
tree-array fingerprints and class predictions. Probability comparisons allow
1e-12 for parallel floating-point summation; class predictions and metrics must
remain identical. It never evaluates a test split. No second detector is used.

The models saved under candidate-specific paths are comparison artifacts, not a
new final deployed model. Nothing overwrites the historical frozen detector.

## Commands in the Ubuntu VM

Use the already installed ML environment; no packages need installation:

~~~sh
cd /home/roua-hc/EECE499/eece499-rf-comparison
PYTHONDONTWRITEBYTECODE=1 /home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python -B -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 /home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python -B compare_prospective_rf_windows.py \
  --inputs /home/roua-hc/EECE499/prospective-window-reconstruction-v1 \
  --output /home/roua-hc/EECE499/prospective-rf-window-comparison-v1
PYTHONDONTWRITEBYTECODE=1 /home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python -B verify_prospective_rf_windows.py \
  --output /home/roua-hc/EECE499/prospective-rf-window-comparison-v1
~~~

Outputs must be new. comparison.json contains every candidate's train/validation
and category metrics; rf-window-validation-summary.csv summarizes selection per W.
The flat candidate/category/event/importances CSVs include selected_at_window flags.
Selected-only category/importances/per-event CSVs are also included. Every candidate
has its own model, predictions, metrics and nine event records. provenance.json
records inputs, environment, fit identities and checksums; verification.json records
independent replay results. No held-out prediction artifact is produced.

## Publication figures

plot_prospective_rf_windows.py reads verified comparison.json/verification.json only.
It writes five 300-dpi PNGs and vector PDFs, plotted data and hashes: F1, TPR, FPR,
event coverage/recalls, and the two offline delay definitions. Filled circles mark
primary candidates; open diamonds/shading identify exploratory values. Every W is
shown. Rate axes start at zero and include the full fraction range. Undefined
delays are gaps, never fabricated zeros. Selected RFs may differ across W; figures
therefore describe the permitted validation-selected pipeline, not a fixed RF-only
causal comparison. All-candidate metrics support inspecting that distinction.

If Matplotlib is absent from the VM, generate plots using the existing host
Matplotlib installation and copy only the resulting figures back. Record that
plotting environment separately; fitting/independent replay still occur in Ubuntu.
Do not install libraries or alter the experiment environment for plotting.

Stop after reporting this evidence. Do not select the final W, use held-out test
data, deploy a model or begin live impairment experiments.
