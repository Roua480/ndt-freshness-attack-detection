# Paper Results and Discussion guide

## Results organization

1. Campaign integrity/design and actual timing: 200 accepted trials, 203 attempts, three preserved technical failures; 10×5×4 balanced design; fixed LR/W1.
2. Measured freshness/delivery: show service_A age, update-loss accounting, actual publication intervals and read availability.
3. Separate current-state classification from eventual attack-event detection.
4. Live timeliness and active/late detections, emphasizing the six-second subgroup.
5. Normal versus legitimate-slow false-alerts, including temporal displacement.
6. Descriptive load/duration subgroups and limitations.

## Verified numerical anchors

- T=1→4 s: mean service age 1.972→3.314 s; median live latency 2.237→3.524 s, with a non-monotonic I3 median of 4.025 s.
- d=0→5 s: mean service age 1.972→6.830 s; median live latency 2.237→7.272 s; active event detections 12/12→7/12.
- d=5, short attacks: 1/6 active, 5/6 late; long attacks: 6/6 active. All 12 detected within 60 s.
- d=5 current-state F1 0.309 versus baseline 0.645; source-window F1 approximately 0.792 versus 0.796, showing temporal mismatch.
- Configured loss 10/20/30% realized 10.04/20.13/29.88%; 30% loss mean age 2.310 s, mean trial p95 4.105 s, decision availability 99.77%.
- All 120 events detected within horizon: no supported claim of increased final missed-event rate.
- Normal 0/40 trials with false alerts; legitimate slow 40/40. Full-trial rates hide high active-session false-alert behavior.
- Baseline slow controls: 50 active and 9 post-session false alerts; d=5: 34 active and 27 post-session false alerts.
- Trial mean age/live latency association: Spearman rho 0.731, n=120; descriptive and confounded, not independent causation.

## Discussion supported by evidence

Freshness affects whether an alert remains useful during an attack, even when a long attribution horizon gives perfect eventual event recall. Availability of a readable twin is not freshness: stale snapshots support continued inference under lost updates. Holding delay can turn previously reasonable source-window predictions into late current-state errors. The largest observed penalty in the tested ranges is added holding delay. Short attacks are more exposed to delayed information. Load/phase and random-loss outcomes are not uniformly monotonic.

## Required methodology clarifications

- Final detector is the frozen LR pipeline, not the historical RF; historical folder/script names are not algorithm identifiers.
- W=1 is nominal one-source aggregation with actual durations, not an exact one-second clock.
- Distinguish source window, update interval, holding delay, observer polling, observed age and attack-to-decision latency.
- State the two classification policies, exact 60 s evidence-attribution rule and active/late distinction.
- State that repeated predictions remain in decision-time metrics, while trial/event denominators define independent replication.
- Report four independent repetitions per category/condition, two 6 s and two 15 s attacks per attack-load/condition, planned counterbalanced phases with actual timestamps retained.
- Specify controlled legitimate-slow counts 2/6/10/6 across four repetitions and 15 s holds; do not describe the obsolete count-four control.
- Make technical replacements explicit; no invalid original contributes to the final scientific population.
- Use accepted JSON payload volume terminology if discussing payloads; do not infer network bandwidth.

## Claims not supported

Do not claim universal detector quality, physical fog/cloud distribution, actual wireless packet loss, measured DoS severity, packet-level bandwidth savings, isolated component overhead, factor interactions, monotonic loss-latency effects, improved specificity from lower delayed active-session FPR, or reduced eventual event recall when no final misses occurred. Do not use per-decision sample size as independent n.

## Source of truth

`FINAL-SYNCHRONIZATION-REPORT.md`, `METRIC-DEFINITIONS.md`, full-precision CSVs and `consolidated-results.json` provide all numerical details. `FIGURE-INDEX.md` identifies essential versus supplementary figures. `final-audit.json` and `verification.json` provide integrity and cross-format evidence. The paper itself was not modified.
