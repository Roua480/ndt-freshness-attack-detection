# Synchronization campaign design and technical pilot
Independent audit: PASS. Six pilot attempts completed; zero main trials executed. All pilot records remain excluded from main statistics.

## Frozen design
RF W=6, five frozen features and existing threshold are unchanged. Model SHA-256: 5581d323b33c6a5fe6bc10cc012496118a1d412c31037dee8a5b1a41d8b71d01.
Pilot source: d69aad39af51d2b4c373b1438caefdb5fa05caf7.
Design seal: 0d6ac1e9e5a2ed603553751bc73c00a618ed27bf88763faafd7746ff1759e1dd.
The approved current instructions supersede the older consolidated protocol's one-second baseline and old trial budget.

Ten unique conditions share one baseline: T=6/12/18/24 seconds (delay/loss zero); holding delay=0/1/2/5 seconds at T=6; loss=0/10/20/30% at T=6. No combined impairments.
All conditions include normal, legitimate-slow, low, medium and high workloads using unchanged approved implementations. Full plan: 200 trials, four repetitions/category/condition (120 attacks, 80 controls). Fallback: 100 trials, two repetitions (60 attacks, 40 controls); it is the full plan's first-two-repetition subset, not an additional campaign.
Per-repetition randomized order and matched workload seeds are frozen in the JSONL ledgers.

Each trial measures 180 seconds. Attack credit ends 60 seconds after actual independent onset. Scheduler origin A is the integration measurement start, not the topology startup or first source observation. Planned onset is A+ceil(48/T)*T+phase*T. Repetition phases are 0.125, 0.625, 0.375, 0.875. Conservative formation/publication/onset allowances require at most 168 seconds; 180 was selected before pilot execution. Actual phases and launch lateness are retained; onset differences are not used to exclude valid misses.

## Independent pilot findings
| Condition/workload | Wall seconds | Mean decision age seconds | Event outcome | Live delay seconds |
|---|---:|---:|---|---:|
| Baseline normal |200.58|9.53|Not applicable|—|
| Baseline medium |197.50|9.62|Active|12.267|
| Baseline slow |196.78|9.44|Not applicable|—|
| T=24 medium |197.63|17.80|Active|9.644|
| Loss=30% medium |197.35|13.74|Active|13.922|
| Delay=5 medium |194.61|14.31|Late|15.482|

All six streams had 179 contiguous observations per trial. Independently reconstructed all 174 completed six-observation aggregates: constituent identities, endpoint gauges, counter sums and timing matched. Each trial discarded five incomplete trailing constituents; incomplete aggregates were not valid detector inputs.
All actual event horizons were complete. Four attack events were retained: three active detections, one late detection, zero misses. Source-feature-ready opportunities were 5.174, 2.912, 6.715 and 3.673 seconds respectively; these are separate from live decision-completion delays.

Baseline service delivery: 28 accepted/28 selected/29 completed. T=24: 7 accepted, 21 scheduling-superseded, one unscheduled tail. Loss=30%: 13 configured drops/28 selected (46.43% realized), 15 accepted. Delay=5: 28 accepted/28 selected; holding delay was independently checked. Unscheduled or superseded observations are not configured losses.
Decision availability ranged 87.64–94.35% of logged service reads; startup uninitialized reads are included. Repeated-snapshot inference remains enabled. Current-state and source-window confusion metrics remain distinct in the machine-readable audit, including stale post-attack positives.
All 3,900 background requests returned HTTP 200. No service disruption was demonstrated. Six expected BrokenPipe closure exceptions occurred in each attack trial; none occurred in controls. They remain recorded separately from technical infrastructure failures.
Minimum available memory was 838,070,272 bytes, minimum free disk 40,784,441,344 bytes. CPU activity was approximately 51.6–58.2%; swap activity was present. No resource stop threshold or unexpected technical failure was recorded. Cleanup and source/delivery/read/model linkage checks passed.

## Runtime recommendation
Measured mean trial wall time: 197.408 seconds, including mean 17.408 seconds overhead above the 180-second measurement. Driver wall time: 1,186.261 seconds (19.77 minutes).
Full plan: 10.967 hours, or 13.161 hours with 20% reserve.
Fallback: 5.484 hours, or 6.580 hours with reserve.
Recommend the full plan only with a continuous 14-hour VM allocation. A strict 12-hour allocation lacks the planned reserve; use the fallback if the longer allocation cannot be secured. This recommendation uses runtime only, not pilot detection performance. Neither plan is authorized to execute by this report.

## Verification and commands
Ubuntu ML environment: /home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python.
Unit regression: -B -m unittest discover -s tests; 114 tests passed in 2.363 seconds, zero failures/skips. Log: sync-campaign-unit-tests-a02.log.
Syntax: ast.parse over all 61 tracked Python files passed. Frozen selection and historical artifact verification passed through verify_selection and frozen_unchanged.
Independent audit:
  /usr/bin/python3 -B sync_campaign_analysis.py --directory /home/roua-hc/EECE499/sync-campaign-design-pilot-v1
Execution used only the sealed pilot runner's --execute-pilot authorization; main execution remains locked. The append-only execution ledger records starts, finishes, hashes and evidence paths. Audit input hashes cover all accepted pilot attempt records.
A follow-up shell wrapper had a CRLF here-document terminator error after its Python checks printed PASS; no experiment was rerun and the Python checks completed before that wrapper error. The unit-test log independently records successful completion.

## Implementation and preservation
Changes: integration.py adds W6 timing-origin evidence without changing scheduler behavior; sync_campaign_contract.py freezes plans and metrics; sync_campaign_pilot.py implements sealed six-case execution and provenance; sync_campaign_analysis.py independently audits results; tests/test_sync_campaign.py adds focused tests; SYNC-CAMPAIGN-PROTOCOL-v1.md documents the contract.
No model fitting, held-out observation analysis, topology/workload change, inference caching, main experiment, paper change or merge occurred. Previous frozen selection and referenced historical analysis artifacts remain unchanged.

## Limitations and next decision
One attack per pilot treatment, different onset phases and shared-VM scheduling prohibit causal or statistical treatment comparisons. The shorter observed T=24 delay does not establish improvement. Actual timings, source coverage, startup unavailability and repeated decisions must be retained in analysis.
Repeated one-second decisions are correlated; inference is trial/event based. Report event counts with conditional delays and retain missed events. Accepted JSON payload volume is not total network bandwidth.
The full plan has only four independent attack trials per intensity/condition; uncertainty must be reported. Planned main plots and aggregation rules are frozen in plot-specification.json. No main results exist yet.
Review and explicitly approve full versus fallback before implementation/authorization of main execution. Preserve the frozen six-pilot design and all attempts.