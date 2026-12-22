# NDT synchronization freshness and IoT attack detection

EECE 499 research testbed studying synchronization interval, holding delay and update loss.

**Start here:** [latest versus historical research](docs/RESEARCH-INDEX.md) · [release-readiness checklist](docs/RELEASE-READINESS.md). The audited 200-trial main campaign and the ongoing I10/I20 extension are the latest research. Earlier RF studies are preserved separately in the index.

## Final experimental setup

The final campaign uses **Logistic Regression, W1, C=0.1**, with its frozen training-fitted scaler, feature order and decision policy. The RF artifact in `models/frozen_detector/` belongs to earlier work.

Experimental execution revision: `f2843d7af09b79bbe007b2850c09706a0a6f3f40`. Publication documentation may have a later revision; experimental provenance remains tied to the recorded execution revision.

| Component | Implementation |
| --- | --- |
| Telemetry and synchronization | `http_telemetry.py`, `pipeline.py`, `integration.py` |
| Inference | `detector_worker.py`, `detector_client.py`, `corrected_live_contract.py` |
| Corrected collection | `corrected_collection.py` |
| Selection and frozen verification | `corrected_detector_analysis.py`, `corrected_frozen_detector.py` |
| Final campaign | `final_sync_campaign.py`, `campaign_recovery.py` |
| Final analysis | `research-metadata/final-synchronization-v2/analysis/` |

## Completed campaign

The 200-trial campaign below is complete and audited. A separate I10/I20 interval-extension campaign is still running as of this publication preparation. Its results are not included in the 200-trial summaries. Its tooling is preserved in `research-tooling/interval-extension-v1/`; those scripts retain their original VM paths and import the pinned execution checkout.

The preserved final audit reports 200 valid trials from 203 attempts. Three invalid originals remain preserved with authorized replacements. Ten conditions were evaluated with four independent repetitions in each of five categories. All 120 attack events were eventually detected within the evaluation horizon; current-state classification and detection latency remain separate outcomes. Findings apply to the evaluated single-VM workloads.

Read the [final report](research-metadata/final-synchronization-v2/FINAL-SYNCHRONIZATION-REPORT.md), [audit](research-metadata/final-synchronization-v2/FINAL-AUDIT-SUMMARY.md) and [metric definitions](research-metadata/final-synchronization-v2/METRIC-DEFINITIONS.md). These are preserved outputs, not a fresh VM verification performed during publication cleanup.

## Reproduction and availability

[Reproduction instructions](research-metadata/final-synchronization-v2/REPRODUCIBILITY.md) record Ubuntu input paths and exact analysis commands. The corrected raw dataset, campaign evidence and final model require the research VM; public availability has not been established. A clone alone cannot reproduce raw replay. Install Python dependencies from `requirements-ml.txt` in a separate environment; full execution additionally requires Ubuntu, Mininet, Eclipse Ditto and configured testbed services. Scripts contain research-specific paths that require review before execution. Preserve original evidence and use a fresh analysis output directory.

Model SHA-256: `fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8`.

Campaign manifest SHA-256: `045e32ef793abb06d6eddcb359bc7bbdf105de890041ef73cc65bd6d2e22670b`.

## Historical work

The [historical README](docs/HISTORICAL-README.md) preserves earlier RF descriptions and results. Its current-detector and pending-experiment statements are superseded by this page. Earlier models, datasets, window studies, pilots and discontinued campaigns remain in their existing locations and Git history. Do not pool them with the final 200-trial campaign.

## Publication preparation

Before release: verify the live VM revision and audit artifact availability and tracked-file/history privacy. Cite the eventual stable release tag and full commit SHA together with the experimental execution revision. No release is claimed yet. Keep the original execution checkout unchanged and prepare publication changes separately.

VM checkout policy: the active campaign execution checkout stays pinned to the experimental revision above. A separate `eece499-publication-main` checkout tracks GitHub `main`. This permits documentation synchronization without invalidating running source-integrity checks.

The two checkouts have identical runtime source, but different commit IDs because main includes publication additions. Raw VM datasets and the final LR model are not all stored in GitHub. Continue the active extension on the frozen execution checkout; reconcile its checkout with main after completion and auditing. Do not restart completed trials to obtain a matching publication commit.

## License and citation

Licensed under the [MIT License](LICENSE). Software author: Roua Hajj Chehade. Citation metadata is provided in [CITATION.cff](CITATION.cff); release-specific metadata will be added when a stable release is created.

## AI assistance

OpenAI ChatGPT/Codex assisted with code development, experiment tooling, analysis support and documentation preparation. AI assistance is disclosed here for transparency and is not independent validation of the scientific claims. Roua Hajj Chehade is the software author and is responsible for reviewing the implementation, interpreting the evidence and approving the research claims. AI tools are not listed as authors.
