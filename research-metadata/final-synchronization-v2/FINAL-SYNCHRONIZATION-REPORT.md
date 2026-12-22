# Final synchronization results and paper handoff

## Scope and audit

**Audit verdict: PASS.** All 200 planned independent trials are included once. There were 203 execution attempts, with three technically invalid originals preserved and replaced through explicit immutable authorizations. The discontinued 150-trial campaign is excluded. No valid misses, late detections or false alerts were filtered out.

The 200 accepted attempts consumed 10.967 summed trial-wall hours. Including all attempts, 11.082 h were executed; elapsed wall time including interruptions was 14.074 h. Completion: 2026-12-22T00:44:42.292173+00:00. These are execution records, not isolated component-overhead measurements.

## Main answer to the research question

Within the evaluated single-VM testbed, less-fresh NDT information mainly reduced **timeliness and current-state classification**, rather than eventual event detection within the generous 60-second horizon. All 120 attacks were eventually detected. Added holding delay had the largest observed impact among the tested factor ranges. Slower synchronization and update loss increased measured age, but several latency/outcome trends were non-monotonic. These observations do not establish universal thresholds or detector generalization.

## Experimental population and metric semantics

Ten conditions; 20 trials per condition: four normal, four legitimate-slow, and four per each of three attack loads. There are 12 attacks/condition, balanced six short and six long; each load/condition has two 6 s and two 15 s attacks. LR/W1/C=0.1 and its frozen train-fitted scaler/threshold/features are unchanged. All measurement intervals are 180 s; event attribution horizon is 60 s.

Classification below uses actual attack status at **decision completion**, retaining repeated-snapshot decisions and stale false positives. Event detection below uses independent timestamps and source-evidence attribution. Read availability is measured per actual read attempt, not per second. See METRIC-DEFINITIONS.md for formulas, policies and denominators.

## Synchronization freshness and availability

| Condition | Mean service age (s) | Decision availability | Realized loss |
|---|---|---|---|
| B0 | 1.972 | 100.00% | 0.00% |
| I2 | 2.456 | 100.00% | 0.00% |
| I3 | 2.824 | 99.44% | 0.00% |
| I4 | 3.314 | 99.04% | 0.00% |
| D1 | 2.834 | 99.44% | 0.00% |
| D2 | 3.798 | 98.93% | 0.00% |
| D5 | 6.830 | 97.19% | 0.00% |
| L10 | 2.034 | 99.86% | 10.04% |
| L20 | 2.157 | 99.86% | 20.13% |
| L30 | 2.310 | 99.77% | 29.88% |

Interval sweep: mean service age increased from 1.972 s (T=1) to 3.314 s (T=4). The mean trial p95 increased from 2.356 to 4.903 s. Confirmed publication intervals were approximately 1/2/3/4 s, consistent with the selected schedule.

Added delay: d=5 raised mean service age to 6.830 s, a 4.859 s increase. Mean decision availability fell from 100.00% to 97.19%, principally reflecting startup uninitialization and boundary handling rather than treating stale values as unavailable. Measured holding/queueing is available separately; configured delay is not substituted for age.

Loss: realized selected-update drop rates were 10.04%, 20.13%, 29.88%. At 30% loss mean age was 2.310 s and mean trial p95 4.105 s, while decision availability stayed 99.77%. A previously accepted snapshot remains readable under lost updates: high availability does not imply freshness.

## Current-state classification

| Condition | TP | TN | FP | FN | Precision | Recall | F1 | FPR |
|---|---|---|---|---|---|---|---|---|
| B0 | 101 | 3320 | 84 | 27 | 0.546 | 0.789 | 0.645 | 0.025 |
| I2 | 93 | 3314 | 96 | 36 | 0.492 | 0.721 | 0.585 | 0.028 |
| I3 | 86 | 3311 | 95 | 41 | 0.475 | 0.677 | 0.558 | 0.028 |
| I4 | 88 | 3284 | 100 | 41 | 0.468 | 0.682 | 0.555 | 0.030 |
| D1 | 89 | 3310 | 94 | 39 | 0.486 | 0.695 | 0.572 | 0.028 |
| D2 | 77 | 3283 | 101 | 51 | 0.433 | 0.602 | 0.503 | 0.030 |
| D5 | 49 | 3185 | 138 | 81 | 0.262 | 0.377 | 0.309 | 0.042 |
| L10 | 100 | 3321 | 82 | 29 | 0.549 | 0.775 | 0.643 | 0.024 |
| L20 | 95 | 3323 | 90 | 33 | 0.514 | 0.742 | 0.607 | 0.026 |
| L30 | 96 | 3305 | 94 | 33 | 0.505 | 0.744 | 0.602 | 0.028 |

Baseline pooled precision/recall/F1 were 54.59%/78.91%/0.645. At d=5 these became 26.20%/37.69%/0.309; FPR rose from 2.47% to 4.15%. These are decisions pooled from the controlled equal-category trial mixture, not independent-trial accuracy estimates or real-world precision.

### Complementary source-window classification

| Condition | Precision | Recall | F1 | FPR |
|---|---|---|---|---|
| B0 | 0.679 | 0.962 | 0.796 | 0.017 |
| I2 | 0.647 | 0.938 | 0.766 | 0.019 |
| I3 | 0.680 | 0.953 | 0.793 | 0.017 |
| I4 | 0.681 | 1.000 | 0.810 | 0.018 |
| D1 | 0.670 | 0.953 | 0.787 | 0.018 |
| D2 | 0.672 | 0.937 | 0.783 | 0.017 |
| D5 | 0.670 | 0.969 | 0.792 | 0.018 |
| L10 | 0.680 | 0.939 | 0.788 | 0.017 |
| L20 | 0.674 | 0.939 | 0.785 | 0.018 |
| L30 | 0.670 | 0.969 | 0.792 | 0.018 |

Source-window F1 changes much less than current-state F1 under holding delay. This supports a temporal explanation: predictions can remain consistent with their old source window while being wrong about the attack status now. Source-window closure exclusions and current-state full boundary treatment must remain explicitly distinct.

## Attack-event detection and live reaction time

| Condition | Events | Active | Late | Missed | Within 60 s |
|---|---|---|---|---|---|
| B0 | 12 | 12 | 0 | 0 | 100.0% |
| I2 | 12 | 11 | 1 | 0 | 100.0% |
| I3 | 12 | 11 | 1 | 0 | 100.0% |
| I4 | 12 | 12 | 0 | 0 | 100.0% |
| D1 | 12 | 12 | 0 | 0 | 100.0% |
| D2 | 12 | 12 | 0 | 0 | 100.0% |
| D5 | 12 | 7 | 5 | 0 | 100.0% |
| L10 | 12 | 12 | 0 | 0 | 100.0% |
| L20 | 12 | 11 | 1 | 0 | 100.0% |
| L30 | 12 | 12 | 0 | 0 | 100.0% |

| Condition | Latency n | Mean (s) | Median (s) | Q1 (s) | Q3 (s) | Min (s) | Max (s) |
|---|---|---|---|---|---|---|---|
| B0 | 12 | 2.358 | 2.237 | 2.069 | 2.726 | 1.538 | 3.175 |
| I2 | 12 | 3.502 | 3.328 | 2.680 | 3.687 | 2.046 | 6.429 |
| I3 | 12 | 3.881 | 4.025 | 2.986 | 4.577 | 2.389 | 6.359 |
| I4 | 12 | 3.719 | 3.524 | 2.813 | 4.546 | 2.333 | 5.424 |
| D1 | 12 | 3.367 | 3.345 | 3.102 | 3.576 | 2.712 | 4.046 |
| D2 | 12 | 4.468 | 4.516 | 4.295 | 4.722 | 3.939 | 4.936 |
| D5 | 12 | 7.416 | 7.272 | 7.085 | 7.507 | 6.704 | 9.139 |
| L10 | 12 | 2.462 | 2.490 | 2.412 | 2.619 | 1.743 | 2.942 |
| L20 | 12 | 3.263 | 2.673 | 2.263 | 3.855 | 1.857 | 6.609 |
| L30 | 12 | 2.884 | 2.475 | 2.174 | 2.695 | 1.269 | 6.242 |

All 120 actual events remain in the denominator, including cases without eligible source windows had there been any. There are no final missed events. Median live latency rose from 2.237 s to 7.272 s at d=5 (+5.036 s). Active detection fell from 12/12 to 7/12, with five late alerts. Thus 100% within-horizon event detection must not be described as perfect timely detection.

Interval latency was non-monotonic: I2/I3/I4 median latencies were 3.328 s, 4.025 s, 3.524 s. I2 and I3 each had one late event; I4 had none. Loss L20 had a greater median delay than L30; only L20 had a late event. Small trial groups, phase realization and random drops prevent a monotonicity claim.

## Attack duration

| Condition | Nominal duration (s) | Events | Active | Late | Missed | Median latency (s) | Decision recall |
|---|---|---|---|---|---|---|---|
| B0 | 6 | 6 | 6 | 0 | 0 | 2.151 | 0.667 |
| B0 | 15 | 6 | 6 | 0 | 0 | 2.484 | 0.837 |
| I2 | 6 | 6 | 5 | 1 | 0 | 3.480 | 0.462 |
| I2 | 15 | 6 | 6 | 0 | 0 | 2.959 | 0.833 |
| I3 | 6 | 6 | 5 | 1 | 0 | 4.436 | 0.361 |
| I3 | 15 | 6 | 6 | 0 | 0 | 3.541 | 0.802 |
| I4 | 6 | 6 | 6 | 0 | 0 | 3.524 | 0.447 |
| I4 | 15 | 6 | 6 | 0 | 0 | 3.609 | 0.780 |
| D1 | 6 | 6 | 6 | 0 | 0 | 3.392 | 0.486 |
| D1 | 15 | 6 | 6 | 0 | 0 | 3.345 | 0.780 |
| D2 | 6 | 6 | 6 | 0 | 0 | 4.248 | 0.342 |
| D2 | 15 | 6 | 6 | 0 | 0 | 4.726 | 0.711 |
| D5 | 6 | 6 | 1 | 5 | 0 | 7.352 | 0.026 |
| D5 | 15 | 6 | 6 | 0 | 0 | 7.201 | 0.527 |
| L10 | 6 | 6 | 6 | 0 | 0 | 2.530 | 0.605 |
| L10 | 15 | 6 | 6 | 0 | 0 | 2.479 | 0.846 |
| L20 | 6 | 6 | 5 | 1 | 0 | 2.346 | 0.583 |
| L20 | 15 | 6 | 6 | 0 | 0 | 3.606 | 0.804 |
| L30 | 6 | 6 | 6 | 0 | 0 | 2.404 | 0.595 |
| L30 | 15 | 6 | 6 | 0 | 0 | 2.475 | 0.804 |

Under d=5, short attacks had only 1/6 active detections (five late) versus 6/6 active detections for long attacks. Short-attack current-state decision recall was 1/39=2.56%, whereas eventual event detection was 6/6. This is direct evidence that a long horizon can mask loss of useful detection opportunities during short events. Subgroups contain only six attacks per duration/condition and two per duration/load/condition; results are descriptive.

## Configured attack load

| Condition | Configured load | Events | Active | Late | Missed | Median latency (s) |
|---|---|---|---|---|---|---|
| B0 | low | 4 | 4 | 0 | 0 | 2.485 |
| B0 | medium | 4 | 4 | 0 | 0 | 2.367 |
| B0 | high | 4 | 4 | 0 | 0 | 2.231 |
| I2 | low | 4 | 3 | 1 | 0 | 4.224 |
| I2 | medium | 4 | 4 | 0 | 0 | 2.939 |
| I2 | high | 4 | 4 | 0 | 0 | 3.332 |
| I3 | low | 4 | 3 | 1 | 0 | 4.249 |
| I3 | medium | 4 | 4 | 0 | 0 | 3.729 |
| I3 | high | 4 | 4 | 0 | 0 | 3.592 |
| I4 | low | 4 | 4 | 0 | 0 | 3.533 |
| I4 | medium | 4 | 4 | 0 | 0 | 3.497 |
| I4 | high | 4 | 4 | 0 | 0 | 3.700 |
| D1 | low | 4 | 4 | 0 | 0 | 3.506 |
| D1 | medium | 4 | 4 | 0 | 0 | 3.472 |
| D1 | high | 4 | 4 | 0 | 0 | 3.091 |
| D2 | low | 4 | 4 | 0 | 0 | 4.435 |
| D2 | medium | 4 | 4 | 0 | 0 | 4.642 |
| D2 | high | 4 | 4 | 0 | 0 | 4.558 |
| D5 | low | 4 | 2 | 2 | 0 | 7.687 |
| D5 | medium | 4 | 2 | 2 | 0 | 7.185 |
| D5 | high | 4 | 3 | 1 | 0 | 7.201 |
| L10 | low | 4 | 4 | 0 | 0 | 2.490 |
| L10 | medium | 4 | 4 | 0 | 0 | 2.547 |
| L10 | high | 4 | 4 | 0 | 0 | 2.493 |
| L20 | low | 4 | 3 | 1 | 0 | 4.575 |
| L20 | medium | 4 | 4 | 0 | 0 | 2.232 |
| L20 | high | 4 | 4 | 0 | 0 | 2.535 |
| L30 | low | 4 | 4 | 0 | 0 | 2.334 |
| L30 | medium | 4 | 4 | 0 | 0 | 2.547 |
| L30 | high | 4 | 4 | 0 | 0 | 2.462 |

Low/medium/high mean configured connection counts 2/6/10. All load categories were eventually detected in every condition. Baseline median latencies were 2.485/2.367/2.231 s for low/medium/high; under D5 they were 7.687/7.185/7.201 s, with active detections 2/4, 2/4 and 3/4 respectively. Do not claim monotonic improvement with load from four events/cell. These load labels do not establish measured service-impact severity or successful denial of service.

## Normal and legitimate-slow false alerts

| Condition | Category | Trials with alert /4 | False alerts | Full FPR | Active-session FPR |
|---|---|---|---|---|---|
| B0 | normal | 0 | 0 | 0.00% | — |
| B0 | slow | 4 | 59 | 8.33% | 83.33% |
| I2 | normal | 0 | 0 | 0.00% | — |
| I2 | slow | 4 | 66 | 9.34% | 87.10% |
| I3 | normal | 0 | 0 | 0.00% | — |
| I3 | slow | 4 | 57 | 8.06% | 73.33% |
| I4 | normal | 0 | 0 | 0.00% | — |
| I4 | slow | 4 | 60 | 8.55% | 78.69% |
| D1 | normal | 0 | 0 | 0.00% | — |
| D1 | slow | 4 | 60 | 8.50% | 79.37% |
| D2 | normal | 0 | 0 | 0.00% | — |
| D2 | slow | 4 | 58 | 8.25% | 71.67% |
| D5 | normal | 0 | 0 | 0.00% | — |
| D5 | slow | 4 | 61 | 8.84% | 55.74% |
| L10 | normal | 0 | 0 | 0.00% | — |
| L10 | slow | 4 | 58 | 8.20% | 83.33% |
| L20 | normal | 0 | 0 | 0.00% | — |
| L20 | slow | 4 | 60 | 8.50% | 80.33% |
| L30 | normal | 0 | 0 | 0.00% | — |
| L30 | slow | 4 | 62 | 8.82% | 85.25% |

Normal controls: zero false alerts in all 40 trials. Legitimate-slow controls: all 40 trials produced false alerts, totaling 601/7039 decisions (8.54%). Full-trial rates are diluted by long benign background periods; active-session rates are the more specific slow-workload diagnostic.

| Condition | Before session FP | Active session FP | After session FP |
|---|---|---|---|
| B0 | 0 | 50 | 9 |
| I2 | 0 | 54 | 12 |
| I3 | 0 | 44 | 13 |
| I4 | 0 | 48 | 12 |
| D1 | 0 | 50 | 10 |
| D2 | 0 | 43 | 15 |
| D5 | 0 | 34 | 27 |
| L10 | 0 | 50 | 8 |
| L20 | 0 | 49 | 11 |
| L30 | 0 | 52 | 10 |

At baseline, 50 active-session and nine post-session false alerts occurred across the four slow trials. At d=5, 34 active-session and 27 post-session false alerts occurred. No pre-session false alerts occurred. All 27 D5 post-session false alerts read source windows overlapping the slow session; across all conditions, 125/127 post-session false alerts had such source overlap. The apparent active-session FPR reduction under delay therefore accompanies displacement of alerts after closure, not established improved detector specificity. All current-state false positives in attack trials occurred after closure and read attack-overlapping source windows (25 at baseline, 77 at D5); these are distinct from legitimate-slow false alerts.

## Baseline-relative changes

| Condition | Mean age change (s) | Median latency change (s) | Event recall change (pp) | Current-state F1 change (pp) | Current-state FPR change (pp) |
|---|---|---|---|---|---|
| I2 | 0.484 | 1.091 | 0.00 | -6.05 | 0.35 |
| I3 | 0.852 | 1.788 | 0.00 | -8.69 | 0.32 |
| I4 | 1.342 | 1.287 | 0.00 | -9.02 | 0.49 |
| D1 | 0.862 | 1.108 | 0.00 | -7.30 | 0.29 |
| D2 | 1.826 | 2.279 | 0.00 | -14.21 | 0.52 |
| D5 | 4.859 | 5.036 | 0.00 | -33.62 | 1.69 |
| L10 | 0.063 | 0.253 | 0.00 | -0.23 | -0.06 |
| L20 | 0.186 | 0.436 | 0.00 | -3.83 | 0.17 |
| L30 | 0.339 | 0.238 | 0.00 | -4.35 | 0.30 |

Across detected attack trials, measured trial mean service age and live latency had Spearman rho=0.731 (n=120). This is an exploratory association confounded by condition, phase, load and duration. Experimentally assigned condition comparisons and measured-age associations are different evidence types. No factor interaction is estimated by this OFAT design.

## Scientific limitations and unexpected findings

- Within-horizon event recall has a ceiling: all 120 attacks detected. The data do not show an impairment-induced increase in final 60 s missed-event rate within these settings. The strongest effects concern active detection, latency and current-state classification.
- The LR detector is a supporting fixed component with weak discrimination of legitimate slow clients. Do not call it universally optimal or generalize to other attack families/topologies.
- Four repetitions per cell, matched seed blocks, six events per duration/condition and two per duration/load/cell are small samples. Uncertainty is descriptive; thousands of reads are not independent replications.
- Whole-trial precision/F1 depend on the chosen 180 s duration and workload mixture. Main-campaign scores are not directly comparable to source-window detector-development scores.
- A single Ubuntu VM shares resources across Mininet, fog software and Dockerized Ditto. Actual one-second collection is irregular; source-window and observer timestamps are authoritative.
- Three technical failures/replacements and a known screen-off-associated runtime interruption remain documented; replacement preserves design but does not prove absence of all host scheduling confounds.
- Realized phase can deviate from nominal phase. Phase records and lateness remain in phase-audit.csv; no valid outcome was excluded for a phase deviation.
- Application telemetry holding/loss are not physical propagation delay, packet loss, wireless fading or actual application-link congestion.
- Accepted JSON payload volume is not total network bandwidth, and shared-resource CPU logs do not isolate component overhead.
- Successful service disruption has not been demonstrated; configured load is not severity.

Actual phase realization: 77/120 attack onsets changed quarter-phase bin from the planned assignment; maximum onset lateness was 0.512 s. Planned counterbalancing does not imply exact actual phase balance. The frozen policy retains these allowed deviations. Condition-level distributions are in phase-realization-summary.csv; interpret fine subgroup/phase comparisons cautiously.

## Recommended figures and tables

Main paper: 01 service freshness; 03 active versus within-horizon event detection; 04 live latency; 05 current-state classification; 08 benign false alerts. Choose 06 duration sensitivity if space permits. Supplementary: availability/delivery, load sensitivity, measured-age association, cumulative detection and source-window/current-state contrast. Captions and exact series are in FIGURE-INDEX.md and plot-data.json. Ten compact LaTeX tables are in tables/; full-precision source CSVs remain authoritative.

## Reproducibility and preservation

All numerical audit/extraction ran in the existing Ubuntu ML environment. Figures were rendered from those summaries using existing Windows Matplotlib tools; no experimental data or classifier was generated on Windows. Analysis scripts reside in analysis/ outside the frozen execution checkout. The original campaign evidence and frozen design/model were not modified. Final cross-format tests are recorded in verification.json.
