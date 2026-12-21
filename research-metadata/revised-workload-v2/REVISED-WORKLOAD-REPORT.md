# Corrected workload design: independent pilot review

**Technical pilot audit: PASS. The count-support correction is demonstrated. Impact-based low/medium/high categories are NOT validated; full collection remains locked for review.**

## Campaign status and preservation

The prior synchronization campaign is inactive: one operator-interrupted attempt, zero valid completed trials and 199 unattempted. Its recorded KeyboardInterrupt ended the 180-second trial after 87.336 s; it is retained as exploratory evidence for the previous detector. No new boundary stop was necessary because it was already inactive. Both startup directories, ledgers, models, datasets and historical results remain.

Ubuntu hostname and GitHub branch were checked directly through SSH/Git. Base revision was e33ee2c6678f3c3bb971d47d87fe63d8e24d0edc. Work is isolated on codex/revised-workload-methodology-v2. Actual collection used 3d6140127fe79eaa18c23f54795aa55557c8374a for the normal control and 9269e365367722a65f0116331e3e1d957fc7bb1f for the remaining 14. The audit-only amendment changed no workload/architecture/source-feature mechanism; their six source hashes match across all trials.

## Previous limitation and independent leakage audit

Historical slow counts 1â€“6 overlapped attack counts 3â€“11; holds were 3â€“9 versus 7â€“13 s. Prospective v1 fixed slow at 4 and attacks at 2/6/10, with 6/10/15 s holds. Historical trials were 60 s, prospective trials 120 s. The same partial-header mechanism and eventual legitimate completion distinction apply; background waits remain 1â€“1.2 s and client timeouts 2 s.

The archived investigation reproduces historical precision 57.58%, prospective eligible held-out precision/recall 100%, and prospective W6 performance on historical W6 data of 66.67% precision/50% recall. These are prior results, not newly fitted or re-evaluated models in this stage. It found a perfect count rule on the previously inspected held-out sample; W1 was already perfect. Consequently W6 alone cannot explain the improvement.

The new independent audit recomputed every feature, label and boundary from 45 original raw train/validation trials at all eight windows. It found 30/15 disjoint trial assignments, 45 distinct collector-file hashes, no source-label-time inconsistency, and no direct metadata feature inclusion. It rechecked 187 source/reconstruction hashes. No held-out observation files were opened.

W1 contains 3,552 train / 1,776 validation rows; W6 contains 552 / 276. Of W6 validation rows, 251 share a five-feature vector with training; W1 has 1,637. Routine zero/background vectors repeat without copied raw trials. The earlier simple count rule makes four W1 and one W6 validation error (brief benign count=1 observations); a broader exact-count lookup still separates these finite validation supports. This is a narrower workload shortcut, not proof of literal target leakage. Prior test data are spent diagnostic evidence and cannot serve as the revised untouched test.

## Frozen corrected pilots and actual execution

Fifteen independent pilots, three/category, were frozen before execution, with a normal first and seeded randomized remaining order. Every trial measured 120 s, source sampling was nominal 1 s, foreground holds were 15 s, and onset offsets were 27/34/41 s. Attack counts remain 2/6/10 and header extensions every 2 s. Slow controls use the SAME 2/6/10 counts and existing eventual-completion generator. No attack capability, victim capacity, topology, telemetry features or synchronization mechanism changed. Baseline telemetry conditions are interval=1 s, delay=loss=0; detector is intentionally disabled.

Actual counts: 15 unique attempts, 15 collection-valid trials, 14 direct audit passes plus one supplemental normal acceptance; no normal rerun, no failed workload or discarded attempt. All six streams have 119 observations/trial: 1,785 service records / 10,710 all-stream observations. All modelExecuted flags are false and decision counts zero. 192 JSON files, 177 JSONL files and 52,670 JSONL records parsed without truncation or malformed content. Cleanup ended with no experiment processes or stale testbed links.

Preflight initially found the interrupted campaignâ€™s stale s1/s2 switches; they were confirmed unused and only those OVS bridges were removed. The first normal collector completed correctly but the old auditor rejected scheduling_superseded/unscheduled_at_horizon statuses. The versioned v2 correction requires exact source/queue/terminal partitions, still rejects technical outcomes, and leaves v1 auditing unchanged. All original failure events and normal data were preserved; supplemental acceptance references their hashes. No traffic was rerun to obtain a favorable outcome.

Active execution total: 34.58 min; mean 138.321 s/trial (including 18.321 s overhead). End-to-end from the first normal start through final completion, including the audit-repair/review pause: 41.50 min. Across all six streams, actual source durations ranged 0.291â€“2.187 s; no exact one-second periodicity is assumed.

Minimum available RAM 857.6 MiB, minimum free disk 37.93 GiB, maximum swap used 1.81 GiB. Per-trial VM CPU/swap and server CPU/RSS/thread samples are in resources-ground-truth-audit.json and per-trial-summary.csv. CPU percentages use one core for server utilization and cover the full instrumented trial, not only the attack. Shared-VM pressure and sampling irregularity remain limitations.

## Feature overlap and remaining shortcuts

All five features and exact order remain: active_http_connections; incomplete_http_requests; max_incomplete_age_seconds; accepted_connections_per_window; completed_requests_per_window. Gauges use the final constituent; counters sum validated contiguous differences. No labels/categories/IDs/timestamps are inputs.

The completed pilot shows common incomplete counts 2,6,7,10 for slow and attack foreground observations at W1/W6, with 7 arising from transient background activity. No single feature admits a perfect single-threshold split. Incomplete-count lookup is no longer perfect. The active/incomplete pair has four shared-label support cells at both W1 and W6. Four non-age features also have shared-label cells. Exact continuous-age values are usually unique and therefore admit retrospective memorization; this is not an operational rule or evidence of generalization. Fixed one-second age-bin diagnostics are descriptive only; model inputs were not rounded or changed.

Figures include all five features at W1 and W6, plus an all-completed W6 view retaining closure-straddling groups. The eligible policy excludes attack closure groups but retains benign completion groups; this remains an explicit evaluation asymmetry. Counter/gauge timing combinations, finite synthetic traffic diversity and single-VM scheduling can still create spurious boundaries. No model was trained, scored or tuned to force any desired accuracy. Overlap alone does not establish adequate predictive information: while a benign and malicious request are both pending, these five measurements can be observationally indistinguishable.

## Legitimate service performance and intensity meaning

Each table entry uses requests STARTED during the actual foreground interval (normal uses its matched 15 s reference). Latencies include setup and full response; p95/p99 use nearest rank. The latency columns are medians of the three trial-level statistics, not a pooled percentile. Throughput is median trial successful COMPLETIONS per actual second. Before/after comparisons use equal-duration neighboring intervals where available; crossing requests and any clipping are explicit.

| Configured category | Phase requests | Success | Median latency ms | p95 latency ms | Successful responses/s |
|---|---:|---:|---:|---:|---:|
| normal | 165 | 100% | 4.165 | 7.869 | 3.667 |
| slow | 164 | 100% | 4.242 | 10.082 | 3.596 |
| low | 162 | 100% | 4.385 | 8.231 | 3.600 |
| medium | 161 | 100% | 4.275 | 9.473 | 3.533 |
| high | 169 | 100% | 4.229 | 8.186 | 3.621 |

All 821 workload/reference-phase requests succeeded. Across full measured trials all 6,491 in-bound background requests succeeded; no timeout, connection or response failure was observed. All observed status codes were HTTP 200. Boundary-straddling requests remain in raw logs but are excluded from strictly in-bound totals. Foreground slow success is HTTP 200 status receipt, not guaranteed full-body receipt. Server completed counters are therefore not substituted for client success.

54 expected BrokenPipeError closures occurred in attack trials; no unexpected server/infrastructure exception occurred after the documented audit amendment. These are retained, not treated as evidence of DoS. No consistent low-to-medium-to-high latency/throughput degradation ordering appears. All high trials retained service. No service disruption is demonstrated. Low/medium/high are configured connection loads ONLY; the requested service-impact interpretation remains unresolved.

Three attacks/category and one slow control/count are insufficient for strong generalization or subtle impact claims. Closed-loop clients offer about 3.6 requests/s; throughput is not server capacity. A ThreadingHTTPServer with these bounded loads need not degrade. No new stress capability, victim limit, timeout tuning or parameter escalation is proposed to manufacture disruption.

## Aggregation and source-event coverage

All original raw records are retained. Non-overlapping groups use actual timestamps and discard incomplete trailing groups. Every actual attack event remains in the denominator, including zero-eligible-window events. This is source coverage, not classifier recall or live NDT latency.

| Nominal window s | Actual attack events | Events with eligible positive windows | Zero-eligible events | Operational source evidence events |
|---:|---:|---:|---:|---:|
| 1 | 9 | 9 | 0 | 9 |
| 3 | 9 | 9 | 0 | 9 |
| 6 | 9 | 9 | 0 | 9 |
| 8 | 9 | 9 | 0 | 9 |
| 10 | 9 | 9 | 0 | 9 |
| 15 | 9 | 9 | 0 | 9 |
| 20 | 9 | 6 | 3 | 9 |
| 25 | 9 | 4 | 5 | 9 |

All nine operational source opportunities fit the independently timed event horizon. No detector ran, so these are not successful detections or measured live detection delays. Pilots use 15 s holds only; they do not independently validate the shorter 6/10 s attack durations proposed for the full dataset. Their existing mechanism and old raw evidence support feasibility, but duration coverage remains a limitation of this small pilot.

## Revised collection proposal and mandatory review gate

The separate proposed manifest has 60 new independent trials: 12/category, split 30 train / 15 validation / 15 untouched test. Pilot records are split=pilot and excluded. Within every prospective split, slow and attack count support is exactly 2/6/10. Each count appears twice among six slow training trials, held 10 and 15 s; each appears once for 15 s in validation/test controls. Attack holds remain 6/10/15 s, balanced within each attack category/split. Seeds, IDs, onset offsets, order and bounds are predefined; no future test observations exist or were used.

This retains the previous resource budget while removing disjoint count support. Slow hold distribution changes between training and evaluation controls and must be disclosed. Nine validation/test attacks and three slow controls per split remain small. The new held-out test must stay sealed until validation-only selection and immutable model/window/threshold freezing. Do not reuse investigated old test data for final validation.

**Recommendation: approve the count-overlap correction as a pilot finding, but do not freeze or collect the full dataset yet under a claim of impact-ranked intensity.** Review whether the project can explicitly study configured workload levels/attack attempts without demonstrated disruption, or requires a separately approved impact-validation methodology. Current restrictions do not justify increasing attack capability or changing victim capacity. Preserve the five-feature contract for now, while acknowledging possible intrinsic ambiguity; do not optimize to a target accuracy.

A future synchronization ledger must be regenerated after the new detector/window and common slow-control distribution are approved. The previous ledgerâ€™s fixed slow=4 conditions belong to the old detector and cannot silently become the corrected campaign. No main experiments were restarted.

## Runtime planning

New collection extrapolated from all 15 actual pilot timings: 2.31 h for 60 trials, or 2.77 h with 20% reserve. This is a calculated estimate, not an executed dataset collection.

Independent audit: 5â€“15 min; reconstruction: 2â€“10 min; RF/LR train/validation comparison and replay: 5â€“20 min; selection record/held-out reconstruction and evaluation: 5â€“15 min; live integration verification: about 10â€“15 min. These are planning estimates; reviews, corrective work and VM scheduling add time. No such model stage was run here.

Previous W6 measured campaign forecast remains 10.97 h full / 13.16 h with reserve, or 5.48 / 6.58 h reduced. It is conditional on the old 180 s trial and measured 17.408 s orchestration overhead. New model/window changes require rebenchmarking. With the same 48 s warmup and 60 s horizon, relative intervals up to 4W can require at least about 200 s at W8 and 240 s at W10 before extra margin: full campaigns would be approximately 12.08/14.30 h before reserve, respectively. Do not promise the old 14-hour budget for every future W.

## Verification, commands and artifacts

Final Ubuntu ML-environment unittest run: 140 passed in 2.941 s, zero failed/skipped. Syntax checked 68 then-tracked Python files. Tests cover unchanged v1 behavior, v2 manifests/bounds/seeds/splits/collection lock, count overlap, descriptive rules, request errors and exact delivery partitions. Preservation verifies the immutable selection/historical artifact hashes and 187 old raw/reconstruction inputs. Both model hashes are unchanged: primary 5581d323b33c6a5fe6bc10cc012496118a1d412c31037dee8a5b1a41d8b71d01; historical b78a8b7cd6a2a935f0caf47198733857dc10fc5a5abdb4a65f80732fe217bc16.

The initial preservation command used system Python, which lacks joblib, and stopped before artifact checks. Re-execution in the existing ML virtual environment passed; nothing was installed. Actual test log: /home/roua-hc/EECE499/revised-workload-unit-tests-final.log.

Commands executed included revised_workload_pilots.py --prepare; revised_workload_analysis.py --prior-leakage; root revised_workload_pilots.py --execute; documented --prepare-audit-amendment and root --continue-reviewed; revised_workload_analysis.py --pilots; independent supplement and joint-support scripts; final unittest discovery; preservation verification in the ML environment. Exact CLI paths are in COMMANDS.txt. All attacks stayed in the existing authorized namespace and victim.

VM artifacts: /home/roua-hc/EECE499/revised-workload-methodology-v2/. Windows copy: C:/Users/Lenovo/Documents/ChatGPT/499/output/revised-workload-methodology-v2/. See pilot-validation-summary.json, service-performance-summary.csv, per-trial-summary.csv, prior-train-validation-leakage-audit.json, pilot-analysis-v1/pilot-report.json, independent-validation-supplement.json, joint-support-diagnostics.json and preservation-verification.json. PDF/PNG figures cover W1, W6, all-completed W6 and service impact.

No full dataset was collected; no classifier was fitted, tuned or evaluated; no detector deployed, model threshold changed, branch merged or paper modified. Stop for review.

## Source references and server-resource detail

Functions supporting the contract: revised_workload_contract.py:28 manifest; :56 validate_manifest_v2; :68 validate_delivery_accounting. revised_workload_pilots.py:47 prepare; :64 prepare_amendment; :89 execute. revised_workload_analysis.py:52 leakage; :109 phase_requests; :126 analyse_pilots. collection_contract.py:26 v2 schema dispatch; collection_audit.py:25 audit_attempt; prospective_collect.py:59 independent ground_truth, :91 provenance, :112 execute_pilot. Existing generator workloads.py:31 full-response legitimate_request, :56 background generator, :69 probe_code remains byte-identical.

Service_A actual source durations range 0.290679–2.187490 s. All 18 foreground slow requests observed HTTP 200 status, with 0 recorded failures; their full response bodies are not independently measured.

Server /proc resources below cover the full instrumented trial. CPU is median of three trial means, as percent of one CPU core; RSS/thread columns are category maxima. This is resource context, not proof of capacity exhaustion.

| Category | Server CPU % one core | Maximum RSS MiB | Maximum threads |
|---|---:|---:|---:|
| normal | 1.559 | 22.668 | 3 |
| slow | 1.507 | 22.863 | 12 |
| low | 1.709 | 23.344 | 5 |
| medium | 1.622 | 23.738 | 8 |
| high | 1.698 | 24.281 | 13 |

Both PDF and PNG figures were generated from the audited actual feature CSV and service report. W6 and service-impact plots were visually inspected. No synthetic telemetry was used. The final publication revision and GitHub/Ubuntu match are recorded separately in publication-verification.json; experimental source revisions remain those listed above.
