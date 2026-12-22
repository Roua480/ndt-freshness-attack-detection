# Approved corrected 60-trial raw collection

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

The user approved the exact existing manifest after scientific review. Configured
attack loads do not imply service-impact severity. This stage does not repeat
pilots, fit models, reconstruct windows, deploy a detector or run synchronization
experiments.

Manifest: ../revised-workload-methodology-v2/prospective-manifest.json
SHA-256: d5616c22a609794d121971459eb454868d19ff78e39521466742cf736a5d7113
The proposal file is unchanged. Its historical locked/proposal flags are retained;
the separate immutable authorization.json supplies the new explicit authority.

Output: /home/roua-hc/EECE499/prospective-v2-raw
Unit: eece499-corrected-collection-v2.service
Frozen original order: the approved manifest's existing array, never reshuffled.
60 independent trials, 12/category; 30 train, 15 validation, 15 test.
Test trial directories remain root-owned 0700; only raw integrity auditing is
permitted. All historical and pilot data remain outside this dataset.

Existing prospective_batch handles attempt IDs, fsynced hash-chain events,
resource monitoring, source checks, cleanup, independent per-trial audits, failed
attempt preservation, explicit retry reasons and recovery without repeating
valid attempts. V1 defaults and authorization remain unchanged.
Collection explicitly disables the detector and preserves raw one-second source
observations, actual durations, counters, independent ground truth and HTTP
outcomes. No model features or attack settings change.

Preparation (already performed once after source publication):

    python3 -B corrected_collection.py --prepare

Launch from the Ubuntu credential-configured terminal:

    sudo -v
    sudo -n -E /usr/bin/python3 -B corrected_collection.py --launch

The service runs under the system manager, verifies actual root-service startup
with a harmless detached proof before any workload, and acquires a guest
sleep/idle inhibitor. No open SSH or Codex session is needed. Keep the laptop
plugged in, lid open and VMware running; no guest process prevents host power
loss or suspension. Credentials use a root-only /run file and are never printed
or supplied as command-line values.

Progress and failure inspection (read-only):

    python3 -B corrected_collection.py --status
    systemctl status eece499-corrected-collection-v2.service --no-pager
    tail -n 20 /home/roua-hc/EECE499/prospective-v2-raw/collection.log

Pause safely after the current trial has completed its audit:

    touch /home/roua-hc/EECE499/prospective-v2-raw/STOP_AFTER_TRIAL

After it has stopped, remove only that flag and resume with the same source:

    rm -- /home/roua-hc/EECE499/prospective-v2-raw/STOP_AFTER_TRIAL
    sudo -n -E /usr/bin/python3 -B corrected_collection.py --launch --resume

For urgent termination, systemctl stop sends SIGTERM to the main Python process
(KillMode=mixed), allowing existing Mininet SIGINT cleanup before forced cgroup
termination. Interrupted attempts and receipts are retained. Failures stop the
batch; no automatic retries. A failed attempt requires reviewed --retry-trial
and --retry-reason; never silently replace data.

Completed trials have immutable per-attempt audits in audits/ and acceptance
events in ledger/. At 60 valid trials, the existing final audit is automatically
replayed from raw data and hashes, followed by complete JSON/JSONL parsing.
Result: final-integrity-audit.json (PASS only for all 60 with exact categories,
splits, evidence hashes and held-out sealing). This is integrity-only, with no
classifier evaluation or observation-window reconstruction.

Expected runtime about 2.31 hours; allow 2.77 hours with 20% reserve, based on
the actual corrected pilots. ETA updates from completed execution times,
independently of class separability or service outcomes.
