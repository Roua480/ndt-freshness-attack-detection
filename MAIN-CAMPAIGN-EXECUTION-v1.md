# Frozen 200-trial execution

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

This is additive authorization for the user-approved full ledger. The sealed
pilot directory remains unchanged, including its original main-execution lock.
The main runner writes a separate authorization referencing that seal and the
exact 200-trial ledger. It cannot execute fallback or pilot rows.

Output: /home/roua-hc/EECE499/sync-campaign-main-v2/
Use the existing checkout on codex/sync-campaign-design-pilot. Do not change
source revision, model or packages while the service runs.

## Overnight prerequisites

Keep Windows on AC, lid open and VMware running. AC sleep, hibernate and display
timeouts were zero; battery sleep was three minutes. Ubuntu AC idle sleep was
'nothing'. No host settings were changed. Avoid manual screen-off given the
reported freezing. Do not suspend/pause the VM, close VMware or reboot the host.
VMware automatic suspension and the cause of the historical host freeze remain
unverified. No guest service can survive host power loss or hypervisor freezing.

The only failed guest service was fwupd-refresh.service, a metadata refresh.
Other failed units block launch. Privileged preflight checks the authenticated
Ditto API, credential presence without values, fixed model and ML environment,
clean GitHub/Ubuntu revision, immutable design/ledger hashes, Mininet isolation,
RAM and disk. Disk estimate uses three times the largest pilot attempt per
remaining trial plus 2 GiB reserve; it does not predict Docker/OS storage growth.

A harmless detached system-manager service writes a proof after systemd-run
returns. PPID 1, invocation identity, system slice and unit success are verified
before trials. The main process uses a system service, Restart=no, dedicated
cgroup, persistent file logging and temporary guest sleep/idle inhibition.
An open SSH connection or Codex conversation is not required.

Credentials pass through a root-owned 0600 file in /run, never command-line
values, Git or experiment logs. The file is deleted after termination.

## Commands

Use existing securely exported credentials in the Ubuntu terminal. Export
DITTO_URL=http://localhost:8080 and EECE499_ML_PYTHON pointing to the existing
eece499-testbed/.venv-ml/bin/python. Then:

    sudo -v
    sudo -n -E /usr/bin/python3 -B sync_campaign_main.py --launch

The returned prompt alone is not success: require LAUNCHED, independent service
inspection and a trial-start record. No sudo password or credentials go in chat.

Progress:

    python3 -B sync_campaign_main.py --status
    systemctl status eece499-sync-main-v2.service --no-pager
    tail -n 12 /home/roua-hc/EECE499/sync-campaign-main-v2/supervisor.log

Progress and ETA depend only on execution times. Attempts use exclusive
directories and immutable IDs. Each completed trial is independently audited
before a read-only numbered checkpoint. Six streams, phase, event horizons,
HTTP outcomes, resource stops, model linkage and exact W6 aggregation use the
audited pilot rules. Additional execution-interruption checks stop on resource
heartbeat gaps above 30 seconds or adjacent wall/monotonic increments differing
by more than five seconds. They do not reject ordinary source-sampling jitter.

Valid missed, late or false-positive decisions, configured loss and scheduling
supersession are not retry or invalidation criteria. Closure exceptions remain
recorded. Frozen integration and evaluator rules remain unchanged.

## Completion or interruption

Unexpected technical failure stops execution, preserves records and triggers
an audit of available trials. No automatic retry or restart. Failed/incomplete
attempts, missing audits and changed source require review.

--resume-launch only accepts fully audited checkpoints, skips accepted IDs and
preserves frozen order. It refuses failed/incomplete attempts, a running unit
or a stale credential file; it never silently removes prior evidence.

Final artifacts are audits/aNN/independent-audit.json, per-trial.csv and
per-condition-category.json. Incomplete execution is coverage against 200,
never renamed as fallback. Pilot records remain excluded. All actual valid
attack events stay in denominators; conditional delays report detected counts.
Repeated reads are correlated, not independent experimental repetitions.

Preparation passed 126 non-attack tests, replayed all six pilots (174 exact
aggregates), and preserved 166 pilot files plus historical frozen artifacts.
Evidence: sync-main-preparation-v1/preparation-verification.json and
sync-main-unit-tests-a01.log outside frozen datasets.


Startup amendment: the first service launch failed Git ownership validation before any trial began. Its v1 authorization, persistence proof and logs are preserved. The v2 service performs local Git reads as the checkout owner, without global trust exceptions. The detached proof now verifies the complete execution startup context. All 131 tests passed; see sync-main-unit-tests-a03.log. No trials were retried, because no trial had started.
