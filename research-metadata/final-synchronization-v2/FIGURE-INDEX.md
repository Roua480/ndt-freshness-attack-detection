# Figure index

Main paper: figures 01, 03, 04, 05 and 08; remaining figures are supplementary options. All exported as PDF, PNG (350 dpi), and SVG.

## 01-service-freshness — Main paper

Service_A decision-completion information age. Points show median and IQR of trial means (20 trials/condition); dashed line is median trial p95. Age uses actual observation endpoints, not configured delay.

Metric / research link: Measured service age; trial unit. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 02-availability-delivery — Supplementary

Decision availability is completed decisions per actual in-window service read attempt, averaged across 20 trials. Accepted/selected is pooled service update accounting. Missing updates usually leave a readable stale snapshot; neither ratio is the fraction of measurement time covered.

Metric / research link: Decision availability and measured acceptance. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 03-attack-event-detection — Main paper

Active and within-horizon detection use all 12 independently executed attacks per condition. Error bars are descriptive Wilson 95% intervals for active detection, not decision-level uncertainty. All 120 attacks were detected within 60 s; late alerts remain distinct.

Metric / research link: Event recall and active/late outcomes. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 04-live-detection-latency — Main paper

Live latency from independent onset to first attributable positive decision completion; median/IQR and individual attacks, 12 detected events per condition. Short/long markers distinguish 6/15 s attacks. Misses would be null and excluded from conditional latency, but all 120 were detected here.

Metric / research link: Actual NDT attack-to-alert latency. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 05-current-state-classification — Main paper

Descriptive pooled decision-level precision, recall and F1, comparing predictions to actual attack status at decision completion. Counts pool 20 trials per condition, including unchanged-snapshot decisions; they are not independent repetitions. Unavailable decisions are omitted from confusion counts but retained in availability/event analysis.

Metric / research link: Current-state classification effectiveness. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 06-attack-duration — Supplementary

Attack duration sensitivity. Left: active detections/all events (all were eventually detected). Right: median live latency among detected events. Six attacks per duration/condition; descriptive subgroup comparison.

Metric / research link: Balanced subgroup event/latency comparison. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 07-attack-load — Supplementary

Configured attack load sensitivity. Left: active detections/all events (all were eventually detected). Right: median live latency among detected events. Four attacks per load/condition; load denotes configured connections, not measured service-impact severity.

Metric / research link: Balanced subgroup event/latency comparison. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 08-benign-false-alerts — Main paper

Median trial FPR, four normal and four legitimate-slow trials per condition. Active-session FPR uses independent slow-session timestamps at decision completion. A lower active-session FPR under delay can reflect displaced alerts after closure rather than better specificity; all 40 slow trials produced false alerts.

Metric / research link: Benign specificity and temporal displacement. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 09-freshness-detection-association — Supplementary

Trial-level measured service age versus live latency and event outcome (120 attacks). Spearman rho=0.731. This is an exploratory association across controlled conditions, loads and durations, not an independent causal estimate.

Metric / research link: Direct measured-freshness/outcome relationship. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 10-cumulative-detection — Supplementary

Early-time cumulative detection probability, denominator all 12 events per condition. The view covers 0–12 s of the predefined 60 s horizon; all observed detections occurred by 9.14 s. Missed events would remain in the denominator and lower the plateau.

Metric / research link: Probability of alert by elapsed time. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.

## 11-source-window-vs-current-state — Supplementary

Source-window classification labels the snapshot observation window and excludes attack closure-straddling windows. Current-state classification labels actual attack status at decision completion and retains stale post-closure alerts as false positives. These answer different questions and must not be conflated.

Metric / research link: Temporal classification semantics. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.
