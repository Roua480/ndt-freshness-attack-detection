# Frozen metric definitions and interpretation

## Units and clocks
- Independent experimental unit: one planned trial / accepted execution attempt. Repeated reads and predictions are correlated observations, never independent repetitions.
- LR with C=0.1, train-fitted StandardScaler, threshold 0.5, five ordered HTTP features; model hash is in final-audit.json. W=1 means one nominal-one-second source constituent, preserving actual boundaries/durations. It is not an exact periodic one-second clock.
- Synchronization interval: telemetry selection opportunities anchored to recorded measurement/scheduler origin. Added delay: application-level holding before publication. Configured update loss: probabilistic selection drop. Observer target interval: one second. These do not impair Mininet HTTP links.
- Information age at read: read completion minus source observation end. At decision: decision completion minus source observation end. Feature-ready time is a separate timestamp; age is not simply configured delay.

## Classification
- Primary current-state unit: a completed valid service_A decision inside the measurement interval. Actual attack status at decision completion is positive on [independent onset, independent closure); all other times and both benign categories are negative.
- Repeated predictions on unchanged snapshots remain in decision-time confusion counts. TP/TN/FP/FN are independently recomputed. Precision=TP/(TP+FP), recall=TP/(TP+FN), F1=2TP/(2TP+FP+FN), FPR=FP/(FP+TN). Undefined ratios remain null/em dash, never silently zero.
- Source-window classification instead labels observation-window overlap with the actual attack and excludes strict closure-straddling windows. It does not measure current attack state; it is reported separately.
- Confusion matrices exclude unavailable/uninitialized/outside-measurement decisions. They do not convert unavailability to FN. Event denominators retain every actual attack regardless of available observations.
- Condition-level classification pools counts from the planned equal-category trial mixture, then recomputes rates. This is descriptive decision-weighting and is not an estimate for a different real-world attack prevalence. Trial-level metric distributions remain separate; no decision-level confidence intervals are used.

## Availability and delivery
- Decision availability = valid completed decisions / actual service read attempts beginning within measurement. This is not the fraction of measurement time covered and not a count against an ideal 180-tick schedule.
- Initialized-twin availability = initialized snapshots / those service read attempts. It can differ slightly from decision availability when inference finishes outside measurement.
- Completed aggregates, scheduler-superseded/unscheduled aggregates, selected updates, configured drops, queued updates, accepted updates and horizon cancellations remain distinct. Unselected observations are not configured losses.
- Realized configured loss = configured drops / selected updates; accepted/selected and accepted/completed are separate measures. Horizon cancellation is not configured loss. Holding realization uses release minus selection and includes scheduler queueing; publication interval uses successive confirmed service publication timestamps.
- Primary freshness is service_A only. Condition table mean age is the unweighted mean of 20 trial means; p95 column is the mean of 20 within-trial nearest-rank p95s. Per-trial medians are in per-trial-results.csv. Figure 01 uses median/IQR of trial means and median of trial p95s, documented in plot-data.json.
- Accepted JSON payload volume across all six streams is available in per-trial-results.csv. It is not total network bandwidth or measured bandwidth savings.

## Events and timing
- One independent attack event per attack trial; 120 total, 12/condition, four/load/condition and six/duration/condition. Primary operational attribution retains completed closure-straddling source windows.
- A positive decision is attributable only when the actual read aggregate overlaps that attack and has a constituent HTTP status timestamp during the attack with positive incomplete-request evidence. It must complete no later than onset+60 s. Unrelated benign positives and pre-onset alerts cannot count as attack detections.
- Active = first attributable positive decision before actual closure; late = at/after closure but within 60 s; missed = no attributable alert within horizon. All events remain in denominators. Delay is decision completion minus actual onset; misses have null delay, not zero.
- Latency distributions condition on detected events. All 120 events were detected here, so the final latency distributions contain all attacks. Offline source-feature-ready opportunity delay is distinct and must not be substituted for live NDT latency.
- Cumulative detection probability at t uses all actual attacks in its denominator, including misses. Figure 10 explicitly shows the early 0–12 s portion of the fixed 60 s horizon.

## Benign specificity, aggregation and uncertainty
- Normal and legitimate-slow traffic are separate. Slow active-session FPR uses independent session start inclusive / closure exclusive at decision completion; full-trial FPR also counts post-session stale alerts. Before/active/after counts are in slow-session-timing-summary.csv.
- Median/IQR summaries use independent trials or attack events. Within-trial p95 uses nearest rank; across-trial quartiles use linear interpolation. Event Wilson intervals are descriptive binomial intervals for controlled trials, not a power/generalization guarantee. Matched seed/phase blocks and small four-trial cells limit inference.
- Baseline-relative rate changes are percentage points; latency differences are conditional medians of separate sets, not a paired causal estimator. The OFAT design does not estimate factor interactions. Spearman association is exploratory and confounded by synchronization condition, workload and duration.
