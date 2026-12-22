# Combined synchronization results: 200 original + 40 extension trials

**Descriptive synthesis; both original populations are preserved.** The original 200-trial campaign and the subsequent 40-trial I10/I20 extension contribute 240 distinct accepted trials across 12 conditions. Four technically invalid originals remain preserved outside scientific aggregation; 244 attempts were executed.

Across all 144 attack events, 135 were detected within the 60-second horizon and 9 were missed. The extension contributes 24 attacks: 15 detected and 9 missed. These counts include valid misses and do not alter the original 120/120 eventual-detection result.

| Condition | Stage | Active | Late | Missed | Event recall | Median detected latency (s) | Mean service age (s) | Decision F1 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B0 | original | 12 | 0 | 0 | 100.0% | 2.237 | 1.972 | 0.6454 |
| I2 | original | 11 | 1 | 0 | 100.0% | 3.328 | 2.456 | 0.5849 |
| I3 | original | 11 | 1 | 0 | 100.0% | 4.025 | 2.824 | 0.5584 |
| I4 | original | 12 | 0 | 0 | 100.0% | 3.524 | 3.314 | 0.5552 |
| I10 | extension | 9 | 1 | 2 | 83.3% | 5.842 | 6.361 | 0.3912 |
| I20 | extension | 5 | 0 | 7 | 41.7% | 7.948 | 11.261 | 0.2422 |
| D1 | original | 12 | 0 | 0 | 100.0% | 3.345 | 2.834 | 0.5723 |
| D2 | original | 12 | 0 | 0 | 100.0% | 4.516 | 3.798 | 0.5033 |
| D5 | original | 7 | 5 | 0 | 100.0% | 7.272 | 6.830 | 0.3091 |
| L10 | original | 12 | 0 | 0 | 100.0% | 2.490 | 2.034 | 0.6431 |
| L20 | original | 11 | 1 | 0 | 100.0% | 2.673 | 2.157 | 0.6070 |
| L30 | original | 12 | 0 | 0 | 100.0% | 2.475 | 2.310 | 0.6019 |

Each condition has 20 independent trials: four normal, four legitimate-slow and four for each of three attack loads. Each condition has 12 attacks, equally split between nominal 6-second and 15-second durations. Trial measurement is 180 seconds; event horizon is 60 seconds. Detector: frozen LR/W1/C=0.1 with unchanged scaler, feature order, threshold and model hash.

## Interpretation and limits

The I10/I20 extension was planned after inspection of the original results. It is not an originally preregistered 240-trial campaign. Preserve campaign identity in every pooled analysis. Conditions were run in different campaign periods on one shared VM; temporal/system differences can confound between-stage comparisons. The combined tables are descriptive and do not establish a universal synchronization threshold or detector generalization.

Misses remain in event-recall denominators and have null latency. Latency summaries condition on detection and must be read alongside missed-event counts. Current-state confusion uses actual attack status at decision completion, including repeated snapshots and stale false positives. Confusion counts are pooled directly; precision/F1 percentages are not averaged across conditions. Repeated decisions are not independent experimental repetitions.

See [original metric definitions](../final-synchronization-v2/METRIC-DEFINITIONS.md), [reproduction and provenance](REPRODUCIBILITY.md), subgroup CSVs, and `final-audit.json`. Original reports remain unchanged in `../final-synchronization-v2/`.

## Validation

The new VM analysis matched 40 independent raw-evidence audits and 40 separate live-evaluator replays to the final extension audit. It verified 1144 extension evidence hashes and 5721 original evidence hashes. The original 200-trial exported results were retained byte-for-byte and trace to their prior 200 independent replays. This package does not claim a new replay of all original 200 trials.

Execution revision: `f2843d7af09b79bbe007b2850c09706a0a6f3f40`. Model SHA-256: `fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8`. The analysis script hashes and both campaign audit/manifest hashes are recorded in `final-audit.json`.
