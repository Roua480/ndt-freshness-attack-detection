# Stage 2B frozen prospective collection contract

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

This contract records the accepted eight-pilot findings. It authorizes only the
approved prospective manifest, not main synchronization experiments or model work.
The existing prospective-v1.json is byte-for-byte unchanged: its provisional status
is retained as historical metadata, and the separately frozen authorization binds
its exact bytes and content. Trial identities, category/mode, seeds, onset offsets,
hold/connection parameters, durations and splits are unchanged.

## Frozen methodological decisions

- Actual observation boundaries/durations are authoritative. Nominal one-second
  collection is not exact periodicity; retain short first windows and raw timestamps.
- The pilots recorded VM resource pressure, paging and irregular intervals. These
  are disclosed operating limitations, not classifier-dependent exclusion rules.
- Closure-related BrokenPipeError records are retained separately from collector,
  sender and observer failures. They can occur when incomplete clients close and
  the standard HTTP handler subsequently attempts to write a response.
- Server-side completion counters do not prove successful client response receipt.
  Independent client logs supply service outcomes. No service disruption has been
  demonstrated, and neither disruption nor successful detection is an acceptance gate.
- All valid actual attack events remain in event-level evaluation, including those
  with zero eligible positive classification windows or no useful twin observation.
- The five features and existing closure-exclusion semantics are unchanged. Do not
  adjust alignment/intensity based on model performance. No aggregation occurs here.
- Candidate offline durations are 1, 3, 6, 8, 10, 15, 20 and 25 seconds; values above
  10 seconds are exploratory. Listing them does not reconstruct any windows.

The pilot parameters produced the intended bounded 2/6/10 connection differences;
legitimate-slow overlapped attack age/count behavior, as an important benign control.
One slow pilot and two attack durations per intensity do not establish real-world
representativeness, generalization, severity ranking or detector performance. All
background requests succeeded in these pilots. Short six-second events had no
retained positive W=10 groups under the approved fixed grouping/closure policy;
this is source coverage, not a live detection-latency measurement.

## Frozen manifest and randomized order

manifests/prospective-frozen-contract-v1.json binds the original manifest, approved
conditions, candidate durations and stop limits. Its canonical SHA-256 is pinned
in collection_contract.py. manifests/prospective-order-v1.json explicitly records
all 60 trial identities shuffled once with order seed 4992026, distinct from the
workload seeds. That recorded order is validated on every start/resume, never
reshuffled or adapted to outcomes. There are 12 trials/category and 30/15/15
training/validation/test trials. No pilot enters the prospective output directory.

Baseline: sample/read/update intervals one second, added delay zero, update loss
zero, detector intentionally disabled. Existing topology, features and workloads
are unchanged. No existing frozen detector is loaded or replaced.

## Operating conditions and stop rules

Before every trial, require a clean pinned checkout; no experiment/dashboard
process or stale Mininet links; Mininet helper availability; the existing Ditto
environment; and an authenticated read of the preserved normal pilot Thing.
Passwords/headers are never logged. Do not install software or reconfigure the VM.

Require at least 2 GiB free disk and 256 MiB MemAvailable before a trial. Sample
existing /proc resource interfaces every five seconds, including CPU tick totals,
available memory, load, swap counters, disk space and OOM-kill count. Stop on disk
below 2 GiB, any OOM-kill increase, sustained available memory below 256 MiB for
30 seconds, or monitor failure. Stop on unexpected infrastructure, provenance,
source-integrity or cleanup failure. The runner performs bounded cleanup on
interruption; preserve all records and inspect before a new attempt.

CPU load, swapping, jitter, weak detector separability, lack of service disruption
and lack of eligible positive windows are not automatic exclusion criteria. CPU
and paging observations must remain in the audit. No performance-dependent
replacement or automatic parameter adjustment is permitted.

## Execution, restart and held-out isolation

Use only the isolated Stage 2B checkout. The source revision is pinned in plan.json;
changing code on resume is rejected. Outputs must be the new sibling directory
/home/roua-hc/EECE499/prospective-v1-raw. The original V2, pilots, main and PR #3
are not output locations. Check the current commit before execution.

Non-executing plan inspection:

~~~sh
python3 -B prospective_batch.py --output /home/roua-hc/EECE499/prospective-v1-raw \
  --expected-commit <reviewed-stage2b-commit>
~~~

In the Ubuntu terminal already holding the verified Ditto environment:

~~~sh
sudo -v
sudo -E python3 -B prospective_batch.py \
  --output /home/roua-hc/EECE499/prospective-v1-raw \
  --expected-commit <reviewed-stage2b-commit> --preflight
sudo -E python3 -B prospective_batch.py \
  --output /home/roua-hc/EECE499/prospective-v1-raw \
  --expected-commit <reviewed-stage2b-commit> --execute
~~~

The batch takes an exclusive filesystem lock. Each attempt has immutable identity
metadata and a fresh a01/a02/... directory. Ledger events are exclusively created,
fsynced, chmod 0444, hash-linked files; no event is rewritten or deleted by the tool.
This is application-enforced append-only storage, not a claim of root-proof WORM.
Do not edit ledger files; a missing/tampered event stops resume.

Repeating --execute revalidates evidence hashes and skips all valid finished trials.
A crash after the execution receipt but before the final ledger event is reconciled
by integrity audit without rerunning that trial. An interrupted attempt lacking a
receipt is preserved and requires explicit review. Failed trials never retry
automatically: after review, --retry-trial ID --retry-reason TEXT explicitly records
authorization for a fresh attempt. Do not use those flags to silently replace a
valid workload or in response to classifier performance. An interruption itself
does not grant permission to retry; follow the researcher's stop/review instruction.

Test trial parents are root-owned mode 0700. Their logs and CSVs stay behind that
directory boundary. The global ledger/audit exposes only collection provenance
and integrity outcomes; no test classifier evaluation, model selection or feature
distribution comparison is performed. Root can intentionally read these files;
the seal prevents accidental use by the ordinary development account. Do not copy
held-out raw files into model-development directories or source control.

## Evidence and final audit

Output layout:

~~~text
prospective-v1-raw/
  plan.json                         frozen inputs/source revision
  ledger/000001.json ...             exclusive hash-linked event files
  prospective/TRIAL/identity.json    immutable identity across attempts
  prospective/TRIAL/a01/             existing raw collection runner evidence
  prospective/TRIAL/a01.runner.log
  prospective/TRIAL/a01.resources.jsonl
  prospective/TRIAL/a01.execution.json
  audits/TRIAL-a01.json              integrity only, no classifier metrics
  dataset-audit-TIMESTAMP.json       new report for each complete audit
~~~

The independent collection_audit.py checks all streams, actual boundaries, sequence
and counter continuity, independent truth/horizon, unchanged baseline settings,
raw/twin identity/value matching, original one-second labels, HTTP outcome records,
expected versus unexpected server exceptions and detector disablement. The batch
records elapsed times and SHA-256 for attempt files, monitor logs, runner output,
receipt and audit. Unexpected server exceptions stop collection; expected attack
closure BrokenPipeError records are retained. Partial workload realization is
reported, not concealed; zero successful emissions cannot be labeled as an attack.

On completion, the root batch re-audits all valid attempts and evidence hashes,
verifies exactly 60 identities, 12/category and 30/15/15 splits, checks held-out
permissions, and writes an exclusive new dataset audit report. Rerun the same
command with --audit (instead of --execute) for integrity-only verification; it
never starts a workload or predicts. A report is not marked complete until all
60 valid identities exist. Actual execution and an independent post-collection
review remain necessary; tests alone cannot establish dataset completeness.

Pilot wall times suggested approximately 2 h 17 min for 60 trials before manual
preparation, interruptions and auditing. This estimate is not a benchmark of
detector-enabled main experiments or relative synchronization configurations.
