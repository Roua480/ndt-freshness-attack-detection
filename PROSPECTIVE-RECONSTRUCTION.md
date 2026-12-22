# Prospective train/validation reconstruction

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

This stage reads only the 30 train and 15 validation trials. It never loads test
raw records, reconstructs test windows, fits a model or computes classifier metrics.
The root-owned test permission seals remain in place. The completed independent
integrity report is a prerequisite, not a replacement for reconstruction checks.

## Frozen five-feature semantics

1. active_http_connections: final constituent snapshot's endpoint gauge.
2. incomplete_http_requests: final constituent snapshot's endpoint gauge.
3. max_incomplete_age_seconds: final constituent snapshot's gauge, in seconds.
4. accepted_connections_per_window: sum of constituent deltas, independently
   checked against endpoint cumulative total minus initial cumulative total.
5. completed_requests_per_window: the analogous cumulative/delta count.

Only these five names are declared classifier features. Category, requested
intensity, labels, timestamps, actual duration and sequence IDs are provenance or
ground truth, not additional model features. Server-side completion is not proof
of a client receiving a response. Extra monitoring fields are not detector inputs.

## Alignment, partial windows and actual time

The approved policy defines nominal W as W consecutive source observations, with
candidates 1/3/6/8/10/15/20/25, and values above 10 exploratory. This is not exact
wall-clock rebinning. Each trial starts from its first original service observation;
the shortened first observation is retained. There is no interpolation, timestamp
rounding, rate normalization, padding or cross-trial grouping. Actual start, end
and duration remain explicit. Incomplete trailing groups are discarded and their
sequence IDs/durations audited. Do not silently change alignment after looking at
model behavior. Live aggregation must later match this policy if selected.

Gauges are never averaged or summed. Counters retain their per-actual-window count
meaning. Source endpoint timestamps are no later than window end. Computational
feature readiness can occur after measurement end; it is recorded separately and
does not incorporate a future source observation.

Attack labels are independently recalculated from actual emission/closure overlap;
normal and legitimate-slow are benign. Groups strictly straddling attack closure
remain in all-windows.jsonl with an exclusion flag, and are omitted from classifier
CSVs. All actual attack events remain in workload-events.jsonl even if a candidate
has zero eligible positive groups. Closure exclusion uses offline ground truth;
it must not be applied as label-aware filtering in future live inference.

## Artifacts and verification

Use a new versioned output directory outside prospective-v1-raw. Each window folder
contains train.csv, validation.csv and all-windows.jsonl (including closure audit
groups). No test.csv is created. Every row records trial/attempt/run, split/category,
nominal and actual window size, boundaries, all source sequence IDs, endpoint source
timestamp, feature availability, collector hash, policy hash and independent truth.

reconstruction-manifest.json records input/output hashes, source coverage, excluded
closures, incomplete tails and the allowed/denied trial IDs. Original W=1 rows must
reproduce all train/validation source CSV rows exactly in features/labels/times.
Existing PR #3's pure aggregation is cross-checked at 1/6/8/10 without modifying it
or calling its dataset/training drivers. The extra candidates use the same policy.

The independent validator imports no reconstruction implementation. It verifies
each group's indices, endpoint gauges, cumulative endpoint differences, actual
duration, independent label, CSV/JSON identity, no future source observations,
split isolation, all-event catalogue, coverage accounting and hashes. It writes
reconstruction-audit.json and classification-counts.csv. Those are descriptive
source counts; they are not detector results or live detection latency.

## Ubuntu commands

~~~sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v

PYTHONDONTWRITEBYTECODE=1 python3 -B reconstruct_prospective_windows.py \
  --raw-root /home/roua-hc/EECE499/prospective-v1-raw \
  --independent-audit /home/roua-hc/EECE499/independent-prospective-audit-1797764088467954304/independent-audit.json \
  --legacy-script /home/roua-hc/EECE499/eece499-window-exploration/reconstruct_windows.py \
  --output /home/roua-hc/EECE499/prospective-window-reconstruction-v1

PYTHONDONTWRITEBYTECODE=1 python3 -B validate_prospective_reconstruction.py \
  --artifacts /home/roua-hc/EECE499/prospective-window-reconstruction-v1
~~~

Run as the ordinary VM account; sudo and ML packages are unnecessary. Existing
outputs are never overwritten. Do not train, select an observation window or use
held-out data during this stage. The original raw directory and all prior
experiments/models remain unchanged.
