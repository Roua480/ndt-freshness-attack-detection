# NDT synchronization freshness and IoT attack detection

EECE 499 research project evaluating how Network Digital Twin (NDT) telemetry freshness affects attack detection. The completed evaluation contains **240 accepted trials across 12 synchronization conditions**, using a frozen **Logistic Regression detector, W1, C=0.1**.

[Paper and LaTeX source](paper/README.md) · [240-trial results](research-metadata/combined-synchronization-240-v1/COMBINED-RESULTS.md) · [Current versus historical work](docs/RESEARCH-INDEX.md)

## Research setup

The single-VM testbed uses Mininet, an instrumented HTTP service, Python telemetry collection and delivery control, and Docker-hosted Eclipse Ditto. Six telemetry streams are maintained in the twin; the detector uses the five HTTP features from `service_A`. The frozen training-fitted StandardScaler, LR model, feature order and 0.5 decision threshold remain unchanged across conditions. W1 means one nominal-one-second source observation, with actual timing retained.

The controller varies synchronization interval, added holding delay or application-level update loss while the live detector reads twin state. These impairments affect telemetry publication, not the emulated HTTP traffic links. Measurement lasts 180 seconds per trial; event detection uses a 60-second horizon from actual attack onset. This horizon is an evaluation deadline, not a delay imposed before issuing alerts.

| Parameter | Evaluated settings |
| --- | --- |
| Synchronization interval | 1 s baseline; 2, 3, 4, 10 and 20 s |
| Added holding delay | 1, 2 and 5 s, at the baseline interval |
| Selected-update loss | 10%, 20% and 30%, at the baseline interval |
| Traffic categories | Normal, legitimate-slow, and three configured attack loads |
| Repetitions | Four per category and condition; 20 trials per condition |
| Attack durations | Two nominal 6 s and two nominal 15 s attacks per load/condition |

Configured attack loads describe connection counts, not established denial-of-service severity.

## Results: 240 trials

The study comprises an original 200-trial campaign and a subsequent 40-trial I10/I20 extension. Both are complete and audited. There were 244 attempts; four invalid originals remain preserved, with only their authorized valid replacements included in scientific aggregation.

| Evaluation stage | Accepted trials | Attack events | Detected | Missed |
| --- | ---: | ---: | ---: | ---: |
| Original ten conditions | 200 | 120 | 120 | 0 |
| I10/I20 extension | 40 | 24 | 15 | 9 |
| **Combined evaluation** | **240** | **144** | **135** | **9** |

I10 detected **10/12 attacks (83.3%)**; I20 detected **5/12 (41.7%)**. Mean service information age was 1.972 s at baseline, 6.361 s at I10 and 11.261 s at I20. Current-state F1 was 0.6454, 0.3912 and 0.2422, respectively. Event recall, current-state classification and detected-event latency use different denominators and are reported separately.

The extension was designed after the original results. The combined analysis is descriptive and retains campaign identity; shared-VM conditions and different campaign periods limit comparisons. The detector has known false alerts on legitimate slow requests. Findings do not establish universal synchronization thresholds or general intrusion-detection accuracy.

- [Combined report, condition tables and interpretation](research-metadata/combined-synchronization-240-v1/COMBINED-RESULTS.md)
- [Per-trial results and source revisions](research-metadata/combined-synchronization-240-v1/per-trial-results.csv)
- [Overview figure](research-metadata/combined-synchronization-240-v1/figures/combined-240-overview.png)
- [Metric definitions](research-metadata/final-synchronization-v2/METRIC-DEFINITIONS.md)
- [Preserved original 200-trial report](research-metadata/final-synchronization-v2/FINAL-SYNCHRONIZATION-REPORT.md)

## Code and artifacts

| Component | Location |
| --- | --- |
| Telemetry and synchronization | `http_telemetry.py`, `pipeline.py`, `integration.py` |
| Inference and corrected LR contract | `detector_worker.py`, `detector_client.py`, `corrected_live_contract.py` |
| Corrected collection and detector preparation | `corrected_collection.py`, `corrected_detector_analysis.py`, `corrected_frozen_detector.py` |
| Original main campaign | `final_sync_campaign.py`, `campaign_recovery.py` |
| I10/I20 extension | [Versioned extension tooling](research-tooling/interval-extension-v1/) |
| Combined analysis, verification and reporting | [240-trial analysis scripts](research-metadata/combined-synchronization-240-v1/analysis/) |
| Paper | [PDF and self-contained LaTeX source](paper/README.md) |

The selected LR model is identified by its hash and [frozen contract](research-metadata/final-synchronization-v2/frozen-model-contract.json). The actual LR model bundle and raw campaign inputs remain VM-local. The RF models in `models/`, including `models/frozen_detector/`, are historical; see the [model artifact guide](models/README.md).

## Reproduction and provenance

The repository provides experiment and analysis code, exported trial/event results, tables, figures, audit summaries and artifact hashes. Full raw replay additionally requires the research VM's corrected dataset, campaign evidence, selected LR model and configured services. **A public clone is not yet a self-contained raw-reproduction package.**

For exported-summary verification and figure generation, use a disposable copy of the repository, Python, NumPy and Matplotlib. The recorded reporting dependencies are in [requirements-analysis.txt](requirements-analysis.txt); these commands regenerate derived files:

```bash
python -m pip install -r requirements-analysis.txt
python research-metadata/combined-synchronization-240-v1/analysis/report_combined.py research-metadata/combined-synchronization-240-v1
```

Numerical raw replay uses the ML environment recorded in [requirements-ml.txt](requirements-ml.txt). Full testbed execution additionally requires Ubuntu, Mininet, Eclipse Ditto and the documented VM configuration. Exact recorded commands, paths, input requirements and replay limitations are in the [240-trial reproduction guide](research-metadata/combined-synchronization-240-v1/REPRODUCIBILITY.md). Existing experiment entry points are research-specific and should not be treated as a portable one-command campaign launcher.

Experimental execution revision: [`f2843d7af09b79bbe007b2850c09706a0a6f3f40`](https://github.com/Roua480/ndt-freshness-attack-detection/commit/f2843d7af09b79bbe007b2850c09706a0a6f3f40). Later documentation and paper commits do not change the source revision recorded for each trial.

| Artifact | SHA-256 |
| --- | --- |
| Final LR model | `fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8` |
| Original 200-trial manifest | `045e32ef793abb06d6eddcb359bc7bbdf105de890041ef73cc65bd6d2e22670b` |
| I10/I20 extension manifest | `ec59b1a0bc50eb59504d8f110617e1abbd93bfa6a65a6d230b0f401f4aa064bd` |

The combined analysis matched 40 extension raw-audit replays and 40 evaluator replays, verified 1,144 extension and 5,721 original evidence hashes, and retained the original 200 exported trial records unchanged. Aggregate/report verification passed 642 checks. The original analysis retains its prior 200 raw-audit and 200 evaluator replays.

## Historical work

Earlier RF models, training studies, prospective window comparisons, pilots and discontinued campaign records remain preserved in their existing paths and Git history. Top-level stage documents are labeled to distinguish their original status from the completed evaluation. The [research index](docs/RESEARCH-INDEX.md) identifies current, shared and historical components without reorganizing working runtime code. The [historical README](docs/HISTORICAL-README.md) preserves the earlier project overview verbatim.

## License and citation

Licensed under the [MIT License](LICENSE). Author: **Roua Hajj Chehade**. Use [CITATION.cff](CITATION.cff) for software citation metadata and record the full repository commit used for your work.

## AI assistance

OpenAI ChatGPT/Codex assisted with code development, experiment tooling, analysis support and documentation preparation. AI assistance is disclosed for transparency and is not independent validation of the scientific claims. Roua Hajj Chehade is responsible for reviewing the implementation, interpreting the evidence and approving the research claims. AI tools are not listed as authors.
