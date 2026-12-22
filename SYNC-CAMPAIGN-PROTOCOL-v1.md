# Main synchronization campaign v1 — frozen design, technical pilot only

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

Research question: How do the freshness and availability of NDT updates affect
IoT attack detection effectiveness and timeliness? The fixed instrument is the
approved RF, W=6 source-observation grouping, five ordered HTTP features and
unchanged 0.5 prediction rule. Model SHA-256 is
5581d323b33c6a5fe6bc10cc012496118a1d412c31037dee8a5b1a41d8b71d01.
No training, feature change, intensity optimization or topology change is allowed.

## Reconciliation with the earlier consolidated protocol

The earlier proposed v2 methodology remains historical context. This contract
supersedes its pending model/window selection, 1-second synchronization baseline,
1/5/10/20 interval levels, 90-second trials, 40-second horizon, low/high-only core
matrix and 256/192-trial budgets. The new user instruction requires all five
categories at every level. RF W=6 and its independent held-out evaluation are
already approved; neither is repeated. LR validation remains archived scientific
comparison, not a new held-out or live classifier exercise. Original datasets,
models, pilot results and paper are unchanged.

## Treatments and workloads

Ten unique conditions share one baseline B0. No combined delay/loss treatment:

| ID | Interval s | Added holding s | Configured update loss |
|---|---:|---:|---:|
| B0 | 6 | 0 | 0 |
| I12 | 12 | 0 | 0 |
| I18 | 18 | 0 | 0 |
| I24 | 24 | 0 | 0 |
| D1 | 6 | 1 | 0 |
| D2 | 6 | 2 | 0 |
| D5 | 6 | 5 | 0 |
| L10 | 6 | 0 | 0.10 |
| L20 | 6 | 0 | 0.20 |
| L30 | 6 | 0 | 0.30 |

Every condition includes normal, legitimate-slow, low, medium and high. Existing
background HTTP requests remain unchanged on iot1–iot4. Legitimate slow requests
use the common gradual-header implementation, 4 connections held 15 seconds.
Approved attack counts are 2/6/10 for low/medium/high, held 15 seconds with the
existing two-second partial-header extension mechanism. These are previously
validated bounded scenarios targeting only 10.10.2.10:8000 in the isolated Mininet
testbed. The original workload code is reused verbatim. Fifteen seconds is the
earlier main-workload duration and an approved pilot setting; 6/10/15 diversity
remains in the prospective dataset, not an added campaign duration sweep.

All six telemetry streams remain. Only service_A supplies the fixed detector.
Raw sampling and observer polling remain nominally one second; W=6 is six
consecutive valid source records with actual times, not a six-second polling
change. Synchronization interval, holding and Bernoulli update drop act only in
the existing application delivery controller, never on Mininet traffic links.

## Scheduling anchor, phase and duration

Source inspection verifies that DeliverySchedule.next_due_ns is initialized to
integration measurementStartMonotonicNs, after Ditto resource creation and before
HTTP/source threads begin. It is not Mininet runtime-manifest startup, attack
onset or first source/group completion. A small timing-origin.json exposes this
existing origin A without changing scheduling. Missed scheduler opportunities
are skipped exactly as before; queue, supersession and configured-drop policies
are unchanged.

For period T, repetition phases are [1/8, 5/8, 3/8, 7/8]. Predetermined onset is

    target = A + ceil(48/T)*T + phase*T

The 48-second minimum warm-up exceeds observed initialization and first selection
under T=24. Actual emission may follow namespace process launch. Record target,
actual first emission/closure, actual ((onset-A) mod T)/T, onset lateness, phase
bin, and preceding/following actual service selections. No completion-dependent
schedule re-anchoring, adaptive onset, phase chasing or post-outcome realignment.
Normal controls retain a planned reference phase but no invented attack onset.
Record deviations; do not relabel or exclude an otherwise valid missed event
because its realized phase differs. All comparisons use actual independent truth.

Every comparable trial measures 180 seconds, maximum planned onset 69.75 s.
The event deadline remains actual onset+60 s for every attack. A conservative
planning requirement rounds up to a multiple of six:

    onset offset + 3 s onset allowance + 60 s horizon
    + 6 s source formation + T + configured holding + 3 s publication allowance

The maximum requirement is 168 seconds; choose common 180 seconds. The three-
second allowances are planning assumptions, not hard guarantees or reasons to
hide a trial. Verify the actual horizon and late-delivery evidence after each run;
incomplete actual horizons are technical protocol failures, preserved and stopped.
Post-deadline drain/audit time never extends detection credit beyond 60 seconds.
No padded source tail, horizon shortening or trial-duration adaptation.

## Full and time-constrained plans

| Plan | Repetitions/category/condition | Trials/condition | Total | Actual attacks/condition |
|---|---:|---:|---:|---:|
| Full | 4, all four phases | 20 | 200 | 12 (4 each intensity) |
| Fallback | 2, opposite 1/8 and 5/8 phases | 10 | 100 | 6 (2 each intensity) |

Full totals: 40 trials/category, 120 attacks and 80 controls. Fallback totals:
20/category, 60 attacks and 40 controls. These are mutually exclusive plans;
fallback is the exact r1/r2 subset of full IDs/configurations/relative order, not
another dataset or additional baseline. B0 is executed once per category/repetition
and reused as the reference in three sweep plots, never triple-counted.

The category/repetition seed is 62000+100*categoryIndex+10*repetition (category order
normal, slow, low, medium, high), matched across all conditions. Distinct repetition
seeds provide independent executions; actual traffic/telemetry is not bitwise
identical. Existing controller/background seed semantics are retained. Within each
repetition block, shuffle 50 category-condition trials with seed 4992606+repetition.
Record order once before any pilot outcomes; do not tune seeds or repetitions.

Prior measured 120-second overhead averaged 18.417 s (range 14.106–22.303).
Planning at D=180 therefore estimates full 11.023 h and fallback 5.512 h, excluding
human breaks/failures. With 20% reserve: 13.228 h and 6.614 h. This is an estimate,
not a completed campaign result. The user reported 12–14 h VM availability before
pilot outcomes. Update using actual common-duration pilot overhead. Recommend
full only if its 20%-reserve estimate fits a reserved 14 h slot; otherwise assess
fallback. A strict 12 h window may not provide enough reserve. Runtime, not
detection performance, governs this recommendation. Neither plan is executed now.

Four repeats are pragmatic, not a power calculation. Per-intensity event rates
have 25%-point steps (fallback 50%); pooling the equal three-intensity attack mix
gives 12 or 6 independent events/condition. Fallback has reduced phase coverage and
uncertainty; it supports a limited descriptive study, not equivalent statistical
strength. Do not expand to an unnecessary factorial or a separate duration sweep.

## Technical pilot, frozen before execution

Six separate pilot IDs copy these planned templates: B0-normal-r1, B0-slow-r2,
B0-medium-r1, I24-medium-r2, D5-medium-r3, L30-medium-r4. Normal is first; remaining
five are shuffled once with seed 4992607. This covers baseline, maximum interval,
nonzero holding and nonzero loss plus both controls, with predetermined diverse
phases. Different phases make this pilot a technical check, not a treatment-effect
estimate. All use common D=180 and existing workloads. Pilot records never enter
the full/fallback statistics, even if settings match; final campaign trials remain
new independent executions with main IDs. Expected pilot runtime is about 19.84
minutes, pending the actual pilot benchmark.

## Validity, attempts and provenance

Freeze model/contract, method text, condition/workload/phase ledgers, plot contract,
order and source hashes before running. Files use exclusive creation, fsync,
read-only mode and verified hashes (not administrator-proof immutability).
The existing hash-chained append-only Ledger records each attempted pilot identity,
attempt, full configuration hash, timestamps, outcome, duration and evidence path.
One valid attempt per planned identity; explicit new attempts only after recorded
technical review. Stop on unexpected process, source, schema, model, read/write,
cleanup, truncated-record, resource or horizon failures. Never silently overwrite,
retry or drop an attempt. The runner authorizes only the six sealed pilot IDs;
full/fallback main execution is deliberately locked.

Actual independent emission/closure is required for attack trials; zero emitted
requests is a failed workload execution. Partial opening is recorded as a protocol
deviation, not silently reassigned or excluded. Detector success, minimum observed
incomplete count, source-positive window existence, actual attack detection and
service disruption are not acceptance criteria. Intended telemetry unavailability
and valid misses remain valid results. Existing initialized stale snapshots remain
usable repeated decisions; no age cutoff or prediction caching is introduced.

Retain original cumulative counters/source timestamps, actual group bounds/IDs,
completed/selected/released/sent/acknowledged/confirmed times, read/decision times,
workload truth, HTTP outcomes and schemas/environment/source revision. Resource
monitoring reuses existing /proc utilities and ResourceWatch: stop on an OOM-kill
increment, <2 GiB free disk, or <256 MiB available memory sustained 15 s; sample
each second. CPU/swap pressure is recorded, not used to exclude poor performance.
Known request-close BrokenPipe/ConnectionReset errors remain service outcomes,
not automatically infrastructure failure. Preflight rejects conflicting Mininet
processes/links, bad API configuration or model mismatch. No packages/VM changes.

## Metrics and analysis contract

Preserve current-state decision confusion counts, precision/recall/F1/FPR and
source-window counterparts with closure exclusions. Ground truth uses actual
attack activity at decision completion; repeat predictions are retained but are
not independent samples. Operational B counts each actual event once, including
all completed closure groups, strict source overlap, attack-period incomplete-
request witness and unchanged 60 s deadline. Eligible A remains separate. Every
valid event is in the denominator, including no eligible positive source window
or no attributable twin decision. Misses have null delay, not zero. Distinguish
source coverage, no usable attributed twin decision, and conditional classifier
miss; these are descriptive observed mechanisms, not counterfactual causal proof.

Report active, late, missed rates and counts; conditional detection delay only
among detected events, alongside detected/missed n and active/late separately.
Source opportunity is the first witnessed completed source group within horizon,
independent of classifier prediction; actual NDT detection uses completed model
decision time. Available attributed twin decisions are another opportunity count.
Do not equate source-feature-ready opportunity with live synchronization latency.

Per trial: read/decision age mean/p95/max; decision availability as executed valid
decisions/logged service read attempts, with raw attempts/uninitialized/errors,
achieved rates and gaps. This conditional availability excludes unattempted slots
and worker initialization before first poll; it is not continuous-time uptime.
Retain startup boundaries and report the definition rather than fabricate reads.
Update accounting specifies C completed, S selected, L configured drops, Q queued,
A accepted, scheduling supersessions, unscheduled tail and cancellations/rejections/
technical failures. Report A/C, A/S and A/Q separately; realized configured loss
is L/(L+Q), never an untransmitted raw-observation fraction. Payload metric is
accepted JSON payload volume for all six streams, not total network bandwidth.

HTTP background metrics use full-response records wholly within measured bounds;
report success, typed timeouts/connection/response failures and elapsed mean/p95/max,
with actual-attack-active subsets separately where meaningful. Deliberate slow
probe success is HTTP 200 status-only and includes intentionally slow request
formation, not full-body service latency. Do not infer DoS or detection-before-DoS
without an independently established disruption criterion; none is frozen here.

Independent units are trials/matched repetition blocks. Per condition/category:
retain pooled confusion counts as one labeled view and per-trial metric points
with median/IQR as another. Event rates use all valid event denominators and
descriptive Wilson 95% intervals. Delay distributions condition on detected n;
no hidden imputation. Source coverage and invalid-attempt counts remain visible.
Any scenario-combined F1/precision declares the planned five-category mixture and
actual decision counts. Plot interval, holding and loss sweeps using B0 shared;
show low/medium/high separately, benign/slow FPR controls, freshness, availability,
delivery/realized loss, payload and overhead. No monotonicity or efficacy target.
`plot-specification.json` predeclares axes/panels; no missing main results are drawn.

## Execution boundary

The authorized command is the sealed technical pilot only. Do not call the older
experiment_trial.py as-is: it anchors to topology startup, has historical defaults
and an observed-incomplete-count rejection incompatible with this contract. Reuse
its existing workload code and provenance helpers, not those outdated assumptions.
No original raw/reconstructed directory, historical artifact, main branch or prior
PR is overwritten. No main campaign runner is enabled and no main trial executes.
After six pilot audits, report measured runtime/phase/conditions/horizons, recommend
full versus fallback on runtime grounds, identify issues, and STOP for review.
