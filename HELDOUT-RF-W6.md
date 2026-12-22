# Frozen primary RF and independent held-out evaluation

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

The user approved the existing RF W=6 candidate-1 model after the completed
train/validation RF/LR comparison. Do not retrain, change the threshold, choose
another window or evaluate another model based on held-out outcomes.

`freeze_primary_detector.py` forbids every raw dataset read. It exclusively
creates and fsyncs selection.json and its SHA-256 seal, marks both 0444 and verifies
them before any held-out observation access. The record contains the exact model
hash/schema/parameters, original training provenance, validation-only justification,
reconstruction and A/B event policies, threshold, source revisions, tooling hashes
and complete frozen analysis snapshots. This is write-once/hash-verified metadata,
not a claim of administrator-proof filesystem immutability or trusted timestamping.

Only after freeze may `evaluate_frozen_heldout.py` read the 15 accepted test trials
and reconstruct W=6. Shared reconstruction and event functions accept an explicit
test scope; their existing train/validation defaults and algorithms remain unchanged.
All nine actual attack events remain in both A/B denominators. Incomplete tails
are discarded, never padded; actual times and endpoint-gauge/cumulative-delta
semantics are preserved. Policy B retains closure groups with the same independent
attack-period source witnesses and onset+60 s deadline as validation.

`verify_frozen_heldout.py` independently reaggregates raw source observations,
replays predictions/probabilities and independently computes metrics and A/B
attribution. Neither command fits: RF.fit is explicitly blocked. All accesses are
allowlisted to the accepted test files and logged after verifying the frozen seal.
Frozen raw, reconstruction, RF/LR artifacts and the selection record cannot be
written by these processes. Before/after hashes are checked. Errors are preserved;
existing output/attempts are never silently overwritten or retried.

Run in the existing Ubuntu checkout, with PYTHONDONTWRITEBYTECODE=1 (or -B):

```sh
cd /home/roua-hc/EECE499/eece499-rf-comparison
ML=/home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python
OUT=/home/roua-hc/EECE499/prospective-heldout-rf-w6-v1
"$ML" -B -m unittest discover -s tests -v
"$ML" -B freeze_primary_detector.py --base /home/roua-hc/EECE499 --output "$OUT"
"$ML" -B evaluate_frozen_heldout.py --selection-directory "$OUT"
"$ML" -B verify_frozen_heldout.py --selection-directory "$OUT"
```

The held-out raw directories are intentionally root-protected. If reads require
privileges, the user must authorize/execute the evaluation/replay commands through
sudo using the same explicit ML interpreter and -B. Do not chmod/chown/copy or
otherwise alter the frozen raw directory to bypass that protection. No root access
is needed for selection freeze or synthetic tests. Preserve failed attempt evidence
and stop on incompatibility, integrity failure or unexpected execution error.

Output is a new sibling directory containing the selection/seal, held-out access
journals, reconstructed test-only W=6 groups, all/eligible predictions, independent
truth catalogue, per-trial tail/coverage audit, sample/category metrics, per-event
A/B evidence, input/output hashes, independent verification and Markdown report.
Only necessary non-sensitive selection/provenance/results metadata belong in Git;
do not commit raw observations, model binaries or large prediction files.

The completed LR validation report remains scientific comparison evidence. Test
results do not revise selection. Offline feature-ready delays omit inference,
polling, Ditto and synchronization effects. This stage does not deploy a model,
change live observation generation or establish live detection latency. Stop for
review before live integration or synchronization experiments.

## Preserved strict replay failure and supplemental precision audit

The first independent replay encountered a maximum 1.11e-16 probability
difference (3/285 entries); every predicted class matched. Parallel tree-probability
summation need not be bitwise identical. Its log/journal and the original frozen
verifier are preserved unchanged. This is not a model/schema incompatibility.

`verify_frozen_heldout_precision.py` is a separate supplemental replay, with an
explicit `replay-amendment-v1.json` binding it to the unchanged pre-test selection
SHA and its own code SHA. It uses absolute probability tolerance 1e-14 and zero
relative tolerance, reports every numerical discrepancy, and still requires exact
threshold decisions, predictions, metrics and event records. It writes a distinct
a02 access journal. No original evaluation or model is rerun or changed. The
supplemental command is:

```sh
"$ML" -B verify_frozen_heldout_precision.py --selection-directory "$OUT"
```
