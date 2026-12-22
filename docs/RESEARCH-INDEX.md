# Current and historical research index

## Latest research used for the paper

The current result set is the **combined 240-trial evaluation**. The original 200-trial report is preserved as one component of that set, not the complete latest result.

| Stage | Entry points | Status |
| --- | --- | --- |
| Corrected workload and raw collection | `revised_workload_contract.py`, `corrected_collection.py`, `CORRECTED-COLLECTION-v2.md` | Preparation of the corrected dataset; distinct from the earlier RF datasets |
| Frozen LR/W1/C=0.1 detector | `corrected_detector_analysis.py`, `corrected_frozen_detector.py`, `corrected_live_contract.py` | Final selection/inference code is versioned; actual frozen model remains VM-local |
| Completed main synchronization campaign | `final_sync_campaign.py`, `campaign_recovery.py` | 200 accepted trials; audited results in [final-synchronization-v2](../research-metadata/final-synchronization-v2/FINAL-SYNCHRONIZATION-REPORT.md) |
| Completed interval extension, I10/I20 | [versioned extension tooling](../research-tooling/interval-extension-v1/) | 40 accepted trials; final audit PASS; 41 attempts with one invalid original preserved |
| Latest combined results | [combined-synchronization-240-v1](../research-metadata/combined-synchronization-240-v1/COMBINED-RESULTS.md) | 240 accepted trials, 12 conditions; 135/144 attack events detected and nine missed; original and extension identities retained |
| Current reporting and figures | [combined analysis scripts](../research-metadata/combined-synchronization-240-v1/analysis/), [combined overview](../research-metadata/combined-synchronization-240-v1/figures/combined-240-overview.png) | Summaries, figures, provenance and hashes for all 240 trials |
| Preserved original reporting | [original analysis scripts](../research-metadata/final-synchronization-v2/analysis/), [original figure index](../research-metadata/final-synchronization-v2/FIGURE-INDEX.md) | Original 200-trial outputs remain unchanged |

The extension adds synchronization conditions while retaining the frozen detector. Its results are combined descriptively under the [documented analysis protocol](../research-metadata/combined-synchronization-240-v1/REPRODUCIBILITY.md). It was designed after the original results. The preserved 200-trial reports do not include extension trials; the latest combined report includes both stages explicitly.

## Shared runtime code

`topology.py`, `workloads.py`, `http_telemetry.py`, `pipeline.py`, `integration.py`, `detector_client.py`, `detector_worker.py` and the existing campaign/evaluation helpers are shared dependencies. Some retain historical RF/W6 names, including `live_rf_w6.py` and `evaluate_live_w6.py`. Their names alone do not identify the selected detector: the final campaign binds the corrected LR contract explicitly. Running a historical entry point with its defaults can select an older configuration.

These paths are preserved because moving shared code would change imports and exact-replay paths. This index separates scientific stages without changing runtime behavior. Both campaigns are complete.

## Preserved historical work

| Earlier work | Locations | Interpretation |
| --- | --- | --- |
| Original RF datasets and models | `dataset_manifests/`, earlier datasets under `runs/`, `models/rf_*`, `models/frozen_detector/` | Historical training/validation artifacts; `models/frozen_detector/` is not the final LR bundle |
| Earlier feature/training studies | `train_finalv1_detector.py`, `train_v2_5features.py`, `train_v2_6features.py` | Earlier RF studies |
| Prospective window and RF comparison | `PROSPECTIVE-RECONSTRUCTION.md`, `PROSPECTIVE-RF-COMPARISON.md`, `HELDOUT-RF-W6.md`, `LIVE-RF-W6.md`, `LR-RF-COMPARISON.md` | Earlier evidence and methodology; read each stage's own provenance |
| Initial synchronization design and pilot | `research-metadata/sync-campaign-v1/`, `SYNC-CAMPAIGN-PROTOCOL-v1.md`, `MAIN-CAMPAIGN-EXECUTION-v1.md` | Historical design/pilot records; superseded for the final campaign |
| Earlier project overview | [historical README](HISTORICAL-README.md) | Preserved verbatim; its current-detector and pending-experiment statements are superseded |

Historical branches and Git history remain preserved. Invalid original attempts and discontinued campaign evidence remain on the VM and are not silently removed or pooled into final scientific results. Their presence on the VM does not imply all raw evidence is distributed by this repository.
