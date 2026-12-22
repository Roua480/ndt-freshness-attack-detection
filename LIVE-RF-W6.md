# Frozen RF W=6 live integration

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

Development starts from 9dcc7d994ad822d3d9b1bc71073326c4bcc3d9a1 on
`codex/live-rf-w6-integration`, reusing the analysis checkout. Main, the original
testbed, prospective raw/reconstructed data, RF/LR reports, held-out evidence and
historical model binaries are not replaced.

## Exact model and input contract

`install_primary_rf_w6.py` checks the immutable selection SHA
`ff008f74b7acae746f9da7dac06bdac9a15c029bb691843b317b4e3c808b0e1c`
and copies the selected bytes, without overwriting another model, to
`models/primary_rf_w6/model.joblib` (ignored by Git, mode 0444). The expected
artifact SHA is
`5581d323b33c6a5fe6bc10cc012496118a1d412c31037dee8a5b1a41d8b71d01`.
The old `models/frozen_detector` remains untouched. No model is fit or tuned.

Worker startup validates the artifact checksum, saved window=6, saved feature
order, fitted feature order, binary classes and fixed RF parameters. The startup
handshake and every input validate schema `http-rf-w6-v1`, six source observations,
nominal W=6, feature names/order and declared units. The artifact itself predates
unit metadata; units are pinned externally to the immutable selection contract,
not added to or changed in the model binary. Inference uses the unchanged model's
`predict` (0.5 binary threshold, exact tie normal) and `predict_proba`.

Ordered inputs and units:

1. active_http_connections — connections; endpoint gauge.
2. incomplete_http_requests — requests; endpoint gauge.
3. max_incomplete_age_seconds — seconds; endpoint gauge.
4. accepted_connections_per_window — count per actual window; summed counter deltas.
5. completed_requests_per_window — count per actual window; summed counter deltas.

`EECE499_MODEL_PATH` may locate the same artifact elsewhere; a different checksum
is rejected. `EECE499_ML_PYTHON` selects the existing ML interpreter; default is
checkout `.venv-ml/bin/python` if present, otherwise the existing sibling testbed
ML environment. The worker is still a host-side subprocess using JSON pipes.

## Source collection, aggregation and delivery

Enabling `EECE499_DETECTOR=1` automatically requires six-source aggregation,
nominal one-second source collection and one-second observer polling. An explicit
one-observation setting is incompatible with this primary detector and rejected.
Detector-disabled collection defaults remain unchanged. No prospective collection
is executed by this stage.

`collector.jsonl` retains each raw service observation, actual counter/read/source
status timestamps and cumulative counters. Other IoT/gateway observations retain
their existing collection and delivery representation. `ServiceAggregator`
starts at source sequence 0 and consumes six consecutive valid observations per
group. It preserves the shortened first source, actual boundaries/durations and
max constituent feature-ready time. It never averages gauges or converts counts
to rates. Source/run/time/counter gaps, resets or invalid constituents invalidate
aggregation instead of silently shifting alignment. Incomplete trailing groups
are logged but never published as initialized detector inputs.

`service-aggregates.jsonl` records completed groups and the discarded tail. Each
group has run-scoped aggregateId, aggregate sequence 0,1,... and exact source
sequence IDs. `aggregateCompletedMonotonicNs` separately records actual live
construction completion; the frozen source feature-ready timestamp retains its
offline meaning. No labels, attack timestamps or categories enter aggregation
or inference. Extra HTTP monitoring features remain in the raw source journal;
only the five frozen inputs are supplied to the model.

Only completed service groups enter the existing DeliverySchedule. All six
architectural telemetry streams remain represented in Ditto. Schedule interval,
holding delay and seeded probabilistic update loss operate on telemetry delivery
only; Mininet links and application traffic are unchanged. Aggregation continues
independently when delivery skips, holds or drops updates.

Delivery statuses distinguish scheduling_superseded, unscheduled_at_horizon,
queued, configured_drop, accepted, obsolete_or_duplicate, concurrent rejection,
unconfirmed/failed publication and cancelled_at_horizon. A scheduling skip is not
a configured loss. Realized configured loss uses drop/(drop+queued), not raw
observation counts. Delivery ratios specify completed or selected aggregate
denominators. Accepted JSON payload volume includes all six streams and is not
total network bandwidth.

Source, completion, scheduling, release, send, acknowledgement and confirmation
timestamps/identities are logged. The observer records the exact aggregate read,
read start/end, feature-ready time, source observation age, model hash, decision
start/end and decision-completion age. The subprocess echoes aggregate identity;
timeouts or identity/contract failures invalidate and terminate the session.
Inference intentionally repeats on unchanged valid snapshots. Uninitialized reads
remain unavailable; no inference caching was introduced.

## Evaluation and validity

`evaluate_experiment.py` dispatches W6 manifests to `evaluate_live_w6.py`;
historical manifests retain their prior evaluator semantics. Predictions resolve
to the actual completed, accepted aggregate and exact source constituent records.
Out-of-measurement decisions cannot enter measured metrics. The evaluator audits
source aggregation again and accounts for every completed group in delivery logs.

Current-state classification uses actual attack status at decision completion.
Source-window classification uses source overlap, excluding strict closure
straddles. Repeated decisions remain in both applicable decision-time metrics.
Event evaluation counts an actual event once: active, late or missed. Operational
attribution uses the frozen strict source overlap, attack-period incomplete-request
witness and onset+60 s deadline, but actual live decision completion determines
live detection delay. Eligible-policy event evaluation remains separate. Source
feature-ready opportunity delay is reported separately and is not NDT latency.
Misses have null delays and remain in the denominator.

Technical failures, bad initialization/schema, unexplained no-inference, malformed
source or incomplete measured event horizons are invalid. Intended delivery loss
or holding that prevents usable telemetry is not itself invalid; availability can
be zero. A missed attack, slow client behavior, classification error or lack of
service disruption does not invalidate a controlled trial.

## Verification scope and commands

```sh
cd /home/roua-hc/EECE499/eece499-rf-comparison
ML=/home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python
"$ML" -B install_primary_rf_w6.py --selection-directory /home/roua-hc/EECE499/prospective-heldout-rf-w6-v1
"$ML" -B -m unittest discover -s tests -v
"$ML" -B verify_live_w6_parity.py --inputs /home/roua-hc/EECE499/prospective-window-reconstruction-v1 --output <new-parity-file.json>
```

Parity reads only the explicitly allowlisted 45 train/validation raw collector
files, checks their frozen hashes and compares all 855 W6 groups exactly. No
held-out observation is reopened. Tests cover incomplete groups, sequence/time/run
isolation, counter validation, units/order/window mismatches, stale delivery guards,
invalid model hashes, evaluator boundaries and intended total telemetry loss.

`controlled_live_w6.py --case <normal|slow|attack|impaired> --output-root <new-root>`
executes only that fixed controlled verification case, with root and existing
Ditto credentials supplied through the user's environment. It does not print
credentials or install software. Existing vmstat and /proc data record resources.
Conflicting processes/bridges, low memory/disk, bad authentication or model mismatch
stop preflight. Every case directory is exclusively created; failures and logs
remain. No silent retries or cleanup of another experiment are attempted.

All four cases retain approved 120-second pilot durations, 20-second onset and
two-second partial-header interval. Normal uses pilot-normal-01; slow uses the
four-connection, 15-second pilot-slow-02; attack and impaired reuse six connections
held 15 seconds from pilot-medium-06. Baseline publication interval is 6 seconds,
no holding/loss; impaired adds two seconds holding and loss=0.2 to telemetry only.
These are controlled verification settings, not the final campaign configuration.
Do not escalate workload settings based on results. Actual source/publication
phase, event outcome and wall-clock overhead must be reported rather than assumed.

The initial invocation failed in process preflight on the ps header, before any
Mininet or workload start. Its log is preserved; the parser was corrected and a
regression test added before the fresh logged execution. Full campaign automation,
model deployment to the original testbed, main merges and paper changes are outside
this stage. Stop for review after controlled verification.
