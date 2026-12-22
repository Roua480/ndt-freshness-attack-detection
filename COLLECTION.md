# Stage 2A: provisional source collection contract

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

This branch prepares collection; it does not validate workload intensity, synchronization
phase, a final observation window, detector performance, or live detection latency.
No prospective collection is authorized or enabled yet. Original V2 data, frozen models,
PR #3, synchronization scheduling, and detector evaluation remain separate.

## Approved provisional manifests

`manifests/prospective-v1.json`: 60 immutable trial identities, 12 per category.
Each category has six training, three validation and three protected test trials.
Training seeds are not shared with validation/test or pilots. All prospective execution,
including the test split, is locked by `authorize_trial`; pilot review and a subsequent
approved implementation change are required to unlock collection. There is no holdout
override. Do not import prospective test measurements into development/model selection.

`manifests/pilot-v1.json`: eight separate pilot identities and seeds, split `pilot`:
one normal, one legitimate-slow, and short/long holds for each attack intensity.
Pilot records are physically partitioned under `OUTPUT/pilot/`, never prospective data.
Do not append either manifest's records to V2 or PR #3 artifacts.

Provisional categories: normal background clients; four legitimate-slow connections;
low/medium/high bounded attacks with 2/6/10 connections. Existing limits remain 1–15
connections, holds 1–15 seconds and attack header interval 1–5 seconds; manifests use
6/10/15-second holds and two-second header intervals. No arbitrary target or external
interface is accepted: the existing attacker namespace and `10.10.2.10:8000` are used.
Intensity is a requested configuration, not a guarantee of detection or service disruption.

Both legacy trial entry points and the new collection runner import the same workload
implementation in `workloads.py`. Legitimate-slow uses the experimental trial's gradual
`Accept-Language` headers, finishes the header block and checks for HTTP 200. This
status-only success differs explicitly from the background client's full-response read.
Failed connections and responses are outcomes, not automatic infrastructure failures.
Partial workload realization is recorded; zero successful initial emissions cannot be
assigned a fabricated attack interval. Legacy trial CLI validity rules are unchanged;
use the new runner for pilots rather than those older detection-oriented guards.

## Non-executing inspection and tests (no sudo)

From this checkout in Ubuntu:

```sh
python3 -B prospective_collect.py --manifest manifests/pilot-v1.json
python3 -B prospective_collect.py --manifest manifests/prospective-v1.json
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v
```

These commands never start a trial. Regression tests use temporary fixtures, mocked
requests, local HTTP test servers and detector-process stubs; no Mininet attack runs.

## Future pilot execution: explicit approval still required

After reviewing this implementation, authorize the pilot separately. In the dedicated
Ubuntu VM, ensure no other experiment is running, use the isolated checkout, and retain
the existing Ditto credentials/subject in the environment. Never put credentials on
the command line or in the manifest. System Python must have the existing Mininet
installation; no ML environment is needed because the detector is deliberately disabled.

Example for the **normal-only first pilot**, not executed during Stage 2A:

```sh
sudo -E python3 -B prospective_collect.py \
  --manifest manifests/pilot-v1.json --trial-id pilot-v1-normal-01 \
  --output-root /home/roua-hc/EECE499/stage2a-pilot-records \
  --attempt-id a01 --execute
```

The runner executes exactly one selected pilot. It does not iterate trials, change
Docker, clean Mininet globally, or run a main experiment batch. A retry needs a new
attempt ID; prior output cannot be overwritten. The first attempt locks the complete
manifest hash and trial parameters. Change a provisional workload only through a
reviewed, versioned manifest with new trial identities/output root; never edit a
previously attempted contract in place. All attempts, including failures, remain auditable.
Avoid running the dashboard or unrelated jobs during subsequent timing pilots.

## Timing and provenance

The topology/integration process retains its one-second collection/read/update settings,
zero added delay and zero configured loss. The runner overrides `EECE499_DETECTOR=0`
only in that child environment and verifies recorded disablement. It does not change the
parent shell or deployed model. Relative synchronization intervals and phase are **not**
implemented in Stage 2A.

Each pilot requests 120 seconds of measured integration. Workload onset is relative to
the first service observation's **start boundary**, not the Mininet startup timestamp.
Actual source intervals, status timestamps, read timestamps, feature readiness, sequence
IDs and sampling lateness remain in `collector.jsonl`. Raw-only start/end cumulative
HTTP counters are added alongside unchanged gauges and per-window deltas. They are not
added to twin payloads or model inputs. Irregular actual durations remain explicit;
the nominal one-second cadence does not establish exactly one-second intervals.

Workload truth comes from sender emission and final socket closure on the shared host
monotonic clock. Keep the server/client/collector logs; the truth does not prove HTTP
service disruption. Closure-straddling windows remain in the raw journal but are excluded
from `labeled-service-A.csv`, as before. Offline overlap labels do not measure live
attack detection delay.

Attempt layout:

```text
OUTPUT/pilot/TRIAL/identity.json                immutable contract lock
OUTPUT/pilot/TRIAL/ATTEMPT/manifest.json        full manifest archive (canonical formatting)
                         attempt.json         identity, split, parameters, code/environment provenance
                         attempt-events.jsonl append-only started/anchor/workload/finished events
                         console.log          existing integration console
                         probe-output.jsonl   independent workload records (non-normal only)
                         collection-result.json
                         run/                 existing collector, delivery, twin, service/client logs
                           probe-ground-truth.json (non-normal only)
                           collection-trial.json (completed audits)
                           labeled-service-A.csv (valid collection only)
```

`manifestSha256` identifies original input bytes; `manifestCanonicalSha256` identifies
the archived JSON contents using sorted compact serialization. The latter supports
verification even if original whitespace differs. Source hashes, Git revision/dirty
status, Python/platform, hostname/boot ID, sanitized Ditto endpoint and actual event
times are recorded. No credentials or model outputs are required for collection.
An attempt with a started event but no finished event is interrupted, never implicitly
successful. The runner attempts bounded SIGINT/termination cleanup on interruption;
after force-killing an unresponsive topology process, inspect Mininet manually before retrying.

## Collection acceptance and pilot review

`collection-result.json` is the collection audit, not the legacy `integrationPassed`
field. Collection requires trustworthy raw records, all six streams, contiguous service
boundaries/sequences, matching counter deltas, valid timestamps and the complete actual
60-second onset attribution horizon within measurement. Collector/worker errors,
unexpected inference, malformed request logs and actual Ditto errors are technical
failures. Twin-version counts, accepted-update minima, successful predictions, observed
incomplete-request minima and service disruption are **not** collection acceptance criteria.
The current pilot contract has no configured impairments; intended unavailability must
also remain distinct from technical errors when main-trial validity is implemented later.

Legitimate request outcomes distinguish typed timeouts, connection failures, response
failures and unexpected errors, retaining phase/type/timestamps. Request records that
straddle measurement end stay in logs but are excluded from the in-bound outcome summary.
Socket timeout is not a global elapsed-time deadline. Slow-client response timing covers
the response stage; `requestStartMonotonicNs` separately records initial request creation.

The next validation step is a separately approved **normal-only pilot**, checking
complete provenance, server/background-client execution, clock/counter continuity,
resource use and actual wall-clock startup/teardown time. Then the remaining seven
controlled pilots can characterize legitimate-slow and provisional attack intensities.
Do not select intensities by requiring detector success or service disruption. Pilot-only
VM resource measurements remain an operational audit task; this branch adds no monitoring
agent. Collection time remains an estimate: eight × 120 seconds = 16 minutes measured
time, plus unbenchmarked startup/cleanup. The 60-trial collection is nominally two hours,
but remains locked. Main-trial budgets, horizons and synchronization phase await live
timing validation; no full/reduced plan is frozen here.
