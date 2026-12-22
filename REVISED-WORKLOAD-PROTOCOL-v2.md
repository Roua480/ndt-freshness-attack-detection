# Corrected workload methodology — pilot and review gate

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

Status: 15 bounded pilot trials authorized by the methodology task. Full
collection, model fitting, final detector selection and main experiments remain
locked. No accuracy target or tuning to force service failure.

## Preservation and root cause

Base: e33ee2c6678f3c3bb971d47d87fe63d8e24d0edc. The previous campaign is inactive:
one interrupted attempt, zero valid completed trials, 199 unattempted. Its
KeyboardInterrupt record and both startup directories are preserved as
exploratory evidence for the previous detector.

Historical configuration: slow counts 1–6 and attacks 3–11; slow holds 3–9 s,
attacks 7–13 s, 60-second trials, 18/6/6 independent trial split. Prospective v1:
slow count always 4, attacks 2/6/10, holds 6/10/15 s, 120-second trials and
30/15/15 split. Both use the same fundamental partial-header versus eventually
completed-request distinction. Normal clients use 1–1.2 s waits and full-response
HTTP measurements. The historical generator source and archived manifests,
precision investigation and published metrics are evidence, not new validation.

The v1 incomplete-count diagnostic perfectly separated previously evaluated
held-out observations. W1 was already perfect, and cross-dataset performance
fell; W6 alone cannot explain the result. Count/category coupling is a workload
shortcut, not proof of literal target-column leakage. The separate raw-backed
train/validation audit checks features, labels, boundaries and split isolation.
Old held-out feature/raw records are not reopened by that audit.

## Unchanged mechanisms

Use the existing isolated Mininet victim 10.10.2.10:8000, topology, server,
collector, six streams, Ditto, delivery and observer. Source collection remains
nominal one second, baseline synchronization interval 1 s, delay/loss zero,
detector intentionally disabled. No attack implementation changes: existing
partial-header writes every 2 s; fixed caps of 10 connections and 15 s hold.
Normal background traffic and request timeouts are unchanged.

Five ordered model features remain active_http_connections,
incomplete_http_requests, max_incomplete_age_seconds,
accepted_connections_per_window, completed_requests_per_window. Extra raw
monitoring fields are not proposed as detector inputs. Gauges are endpoint
values; counts are cumulative differences. Actual timestamps are authoritative.
No labels, categories, timing metadata or intensities enter inference features.

## Frozen pilot before observing outcomes

15 trials: three each of normal, slow, low, medium and high. All measure 120 s,
with nominal onset offsets 27/34/41 s and a complete 60-second attribution
horizon. Every foreground hold is 15 s. Low/medium/high remain 2/6/10 attack
connections; slow controls cover 2/6/10 connections, complete their headers and
observe a valid response using the existing generator. No malicious parameters
exceed already approved settings. Seeds and randomized order are fixed in the
pilot manifest, with a normal trial first; pilots have split=pilot only.

This removes disjoint configured count support. It does not guarantee
indistinguishable features, generalization or any specified accuracy.
There is one slow control at each matched count and three attacks at each
configured intensity: this is characterization, not a powered impact study.

Collection validity is independent of incomplete-count magnitude, separability,
detector performance and service disruption. Technical errors stop the pilot;
all attempts and source records remain. No automatic retries. Full prospective
execution remains rejected by the existing frozen-authorization gate.

## Pilot diagnostics

Independently audit collection, six streams, sequence/counter continuity, actual
boundaries, independent ground truth, model disablement and cleanup. Reuse
existing offline aggregation on pilot data only at 1/3/6/8/10/15/20/25 nominal
seconds. Discard incomplete tails; preserve closure-straddling raw groups,
excluding them only from classification-eligible diagnostics. Keep every actual
event, including zero-eligible-window events. No classifier fitting.

Plot all five features at W1 and W6, separately identifying foreground samples
and the many routine background observations. Report ranges, shared values,
joint-vector conflicts, descriptive single-threshold and exact-value-lookup
separation. Exact lookup on continuous age values can be memorization, not a
credible predictor. Do not redesign settings based on a desired model score.

Measure legitimate background full-response success, timeout/error rates,
status codes, median/p95/p99 elapsed time and successful completion throughput.
Report active, pre-event and recovery phases, plus matched normal reference
intervals. Keep crossing requests explicit. Foreground slow success means
HTTP 200 status observed, not necessarily full-body receipt. Server completion
counters are not equivalent to successful client responses.

Read existing /proc once per second for VM CPU/memory/swap/disk and server
CPU/RSS/thread counts. Monitoring is identical across pilots; no installed
software or victim modification. Resource pressure is a measured limitation.
Known closure exceptions remain distinct from infrastructure failures.

## Meaning of intensity and mandatory review decision

Low/medium/high currently mean configured connection load only. Compare actual
service effects against controls. Do not assert an ordered impact ranking or
DoS from counts, pending sockets, CPU usage or detector predictions.
If success/latency/throughput show no reproducible degradation, the requested
impact-based intensity meaning is NOT validated. Report this limitation and
leave full collection locked for user review; do not increase attack capability
or change victim capacity to manufacture an effect.

## Proposed revised collection, not execution authorization

Start with 60 independent trials, 12/category; 30 train, 15 validation, 15 test.
Within each split slow and attack configured-count support is exactly 2/6/10.
Slow training holds are 10 and 15 s at each count; validation and test slow
controls last 15 s at each count so they span all attack ages. Attack holds
remain 6/10/15 s within each category and split. Source trials remain 120 s,
with the prior onset pattern and complete actual horizons.

This prioritizes overlapping count/age support without more trials or changing
the attack mechanism. Slow duration distributions differ between train and
evaluation controls; disclose this. The empirical pilot must assess other
shortcuts; count overlap alone is insufficient. Three slow evaluation trials
are a limited diversity sample. A later review may require more independent
controls, with a new manifest frozen before collection.

Proposed trial IDs, splits, seeds, order and parameters are written separately
from pilot records. New held-out observations do not yet exist and will remain
sealed through development and validation-only selection. Old investigated
test sets are diagnostic evidence, not replacements for a new untouched test.

## Execution and time

From the existing checkout:

    python3 -B revised_workload_pilots.py --prepare

Preparation is done once after committing source. Privileged execution requires
securely exported Ditto credentials in Ubuntu:

    sudo -v
    sudo -n -E /usr/bin/python3 -B revised_workload_pilots.py --execute

This runs only 15 declared pilot IDs, prints START/PASS, stops at a failure and
never launches a prospective trial or synchronization campaign. Keep terminal
and VM available for approximately 35 minutes. Do not retry on failure.

Pilot and final-stage time estimates are planning values until measured:
15 pilots roughly 34 minutes at prior 135 s/trial. Revised 60-trial collection
roughly 2.25 h plus 20% reserve = 2.7 h. Independent audit 5–15 min;
reconstruction 2–10 min; RF/LR comparison 5–20 min; frozen selection and held-out
replay 5–15 min; controlled live integration about 10–15 min. Those CPU-stage
ranges are estimates, not new measured benchmarks. Human review is additional.
The previous main campaign estimate was 10.97 h full/13.16 h with reserve, or
5.48/6.58 h reduced. Rebenchmark after the new detector/window is selected;
these are not frozen durations for the future corrected main campaign.

Stop after pilot results, overlap plots, service-impact evidence and the revised
collection proposal. Do not collect the final dataset, train a final model,
deploy a detector, restart the main campaign, merge or modify the paper.

## Recorded audit amendment, before further pilot execution

The first normal control collected valid data but the reused v1 auditor rejected
new scheduling statuses: 40 superseded observations and six unselected tail
observations, alongside 668 queued and accepted updates. These are not delivery
failures or lost network packets. The original failed audit event is retained.
The v2-only audit now verifies an exact partition of each source sequence into
queued, scheduling-superseded or unscheduled-at-horizon, and an exact queued
partition into accepted or cancelled. Unknown/technical outcomes still fail.
The v1 auditor's strict behavior is unchanged for original v1 manifests.

A supplemental audit checks the preserved normal records; it does not rerun
normal traffic. A separate immutable amendment binds the new audit source and
the original seal and evidence hashes. Only explicit --continue-reviewed may
append a supplementary acceptance and run the remaining 14 unchanged pilot
rows. The initial failure is never rewritten, and no prospective collection
or main experiment is authorized.
