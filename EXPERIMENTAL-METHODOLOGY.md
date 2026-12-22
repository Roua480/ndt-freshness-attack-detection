# Experimental methodology

> **Stage-specific research record.** This document preserves an earlier preparation or protocol stage. Pending/locked statuses and detector choices below describe that stage when written, not the completed 240-trial evaluation. See the [current project overview](README.md) and [research index](docs/RESEARCH-INDEX.md).

**EECE 499 — Impact of Network Digital Twin Synchronization Freshness on IoT Attack Detection**  
Protocol v1.0 | 19 November 2026 | Prepared before the main experimental batch

## 1. Objective and scope

Research question: How do the freshness and availability of Network Digital Twin (NDT) updates affect the accuracy and timeliness of IoT attack detection?

The study compares fixed synchronization policies while keeping the testbed, observation features, application workloads and detector fixed. The independent variables are synchronization interval, artificial synchronization delay and application-level update loss. The dependent variables are observed state age, detection accuracy, event detection and delay, availability, and bounded communication and processing overhead indicators. Whether and how these change is an experimental question, not an assumed result.

The study concerns detection of bounded Slowloris activity in an emulated HTTP service. Successful denial of service has not been demonstrated. The work is an empirical study of synchronization, not a claim of a state-of-the-art IDS or a new adaptive synchronization algorithm. Mitigation, adaptive policies, scalability and additional attacks are outside the core study.

This protocol builds on `EECE499_Research_Direction_Updated.docx`, the implemented system and the recorded validation runs. Exact settings, repetition counts and analysis choices below are project-specific design decisions, not literature-mandated parameters or verified supervisor requirements.

## 2. Implemented system and experimental controls

| Component | Fixed implementation |
|---|---|
| Environment | Ubuntu 24.04 VM, Mininet, Eclipse Ditto in Docker, Python |
| Emulated network | Four IoT client hosts (`iot1`–`iot4`), one probe/attacker host (`atk`), two switches (`s1`, `s2`), Linux router (`gw`), HTTP server (`victim`) |
| Access segment | 10.10.1.0/24; clients .11–.14, attacker .200, gateway .1 |
| Service segment | 10.10.2.0/24; gateway .1, victim 10.10.2.10:8000 |
| Monitored group | One logical group A; the two IP segments do not imply two monitored IoT groups |
| Telemetry streams | `iot1`, `iot2`, `iot3`, `iot4`, `gw`, `service_A` |
| Collection | Timestamped interface statistics and instrumented HTTP service measurements; nominal 1 s observation interval |
| Synchronization | Latest unseen observation per stream at each update opportunity; no replay of missed scheduling opportunities or dropped snapshots |
| Twin storage | Run-specific Ditto resources, timestamped observations, sequence identifiers, initialized state and checked writes |
| Detector | Persistent frozen five-feature Random Forest; inputs come only from initialized `service_A` twin state in the live path |
| Polling | Nominal 1 s observer cycle; streams are read sequentially; actual decisions are not guaranteed at exactly 1 s intervals |
| Run duration | 60 s nominal measurement horizon |
| Time reference | Shared host monotonic nanosecond clock; compare timestamps only within a run/clock epoch |

The collector continues sampling at the same nominal rate under every condition. The sender selects the most recent unseen observation for each stream, applies seeded loss and queues non-dropped updates for release after the configured delay. Actual release and confirmation can be later because of processing, scheduling and Ditto API latency. Unselected intermediate observations are not the same as intentionally dropped updates. The impairment applies to synchronization messages for the streams, not to the emulated HTTP data path. The observer retrieves available twin state, which can be reused across several decisions. An initialized old snapshot is not an unavailable input merely because it is old. No new freshness rejection rule is introduced.

The frozen model, VM allocation, container versions/configuration, run duration, collector and observer intervals, topology and workload definitions are held fixed across the main runs. Record VM vCPU/RAM, OS, Python/dependency versions, container image IDs, code revision and model checksum before the batch. Avoid VM suspension and unrelated heavy workloads. Any necessary environment change is documented and handled consistently rather than made only for selected conditions.

## 3. Detector and dataset

The selected detector was trained on the V2 dataset collected in the emulated network, not on an external pretrained flow classifier. V2 contains 30 trials (10 normal, 10 legitimate-slow, 10 attack) and 1,760 labeled windows. Trials, rather than individual rows, form the train/validation/test split: 18/6/6 trials (1,056/352/352 windows). Trial indices 01–06, 07–08 and 09–10 respectively define the split in each scenario. Model selection used validation F1; the held-out test data were not used to fit the model.

The V3 telemetry implementation remains enabled, but the detector uses only these five inputs in the listed order:

1. `active_http_connections`
2. `incomplete_http_requests`
3. `max_incomplete_age_seconds`
4. `accepted_connections_per_window`
5. `completed_requests_per_window`

Use the frozen artifact `models/frozen_detector/model.joblib` and its original model decision rule (`predict`); `predict_proba` supplies the attack score. No retraining, threshold tuning or feature selection during the main batch. Verify `sha256sum -c models/frozen_detector/model.sha256`; expected model SHA-256 is `b78a8b7cd6a2a935f0caf47198733857dc10fc5a5abdb4a65f80732fe217bc16`.

Training labels mark observation windows intersecting the attack interval; windows strictly straddling attack closure are excluded from training and the comparable source-window evaluation. All legitimate-slow and normal windows are benign. Trial ID, mode, labels and timestamps are not model features. The held-out V2 five-feature result was TN=319, FP=14, FN=0, TP=19 (precision 57.6%, recall 100%, F1 73.1%, FPR 4.2%); the false positives were concentrated in legitimate-slow trials. Only two held-out attack trials supported that result. The main experiment batch is additional evaluation of the fixed detector, not another classifier training dataset. The unchanged detector and separate fresh-collector reference are how the study distinguishes classifier limitations from stale-state effects.

## 4. Synchronization conditions

| ID | Update interval (s) | Added delay (s) | Configured loss probability |
|---|---:|---:|---:|
| B0 | 1 | 0 | 0 |
| I1 | 2 | 0 | 0 |
| I2 | 5 | 0 | 0 |
| I3 | 10 | 0 | 0 |
| D1 | 1 | 1 | 0 |
| D2 | 1 | 2 | 0 |
| D3 | 1 | 5 | 0 |
| L1 | 1 | 0 | 0.10 |
| L2 | 1 | 0 | 0.20 |
| L3 | 1 | 0 | 0.30 |

The baseline is a reference configuration, not zero age. The interval levels span shorter and longer intervals than the six-second attack workload. Delays span a useful range relative to that workload and the collection/read timing. The loss levels assess increasing application-level missing updates. Loss is probabilistic; a single trial need not realize exactly the configured fraction. A seeded random generator is shared by the synchronization schedule; identical seeds reproduce draws for identical ordered offers, not necessarily identical drops across differently scheduled live trials. This one-factor-at-a-time design does not estimate interactions among impairments.

## 5. Workloads and repetitions

| Scenario | Workload | Repetitions per condition |
|---|---|---:|
| Normal | Regular HTTP requests from all four IoT clients, no additional probe | 5 |
| Legitimate slow | Same background traffic and four slow legitimate connections that finish the HTTP request; use the multi-header variant validated in `finalval-slow-01`, with a nominal 6 s hold | 5 |
| Attack | Same background traffic and the previously validated bounded Slowloris workload: four incomplete HTTP connections, nominal 6 s hold, existing 2 s header-extension interval | 10 |

Keep these workloads restricted to the isolated Mininet testbed. The normal and legitimate-slow scenarios are both benign; report their false alarms separately because the detector confuses some legitimate slow requests with attack activity. The attack scenario is one workload, not a representative sample of all attacks or IoT protocols. A single matched short attack duration deliberately makes synchronization timing important; conclusions are restricted to this studied workload.

The full design contains 10 conditions × (10 attack + 5 normal + 5 legitimate-slow) = 200 valid planned trials. Nominal measurement time is 200 minutes (3 h 20 min), excluding startup, cleanup, retries and evaluation. The following detailed scheduling choices are prospective and must be encoded by the batch automation:

- Attack repetitions 01–10: scheduled probe start at seconds 20–29 respectively (one offset per repetition). Actual onset and closure are recorded independently; alignment with the real update schedule is checked using timestamps, not inferred from the requested offset.
- Legitimate-slow repetitions 01–05: scheduled probe starts 20, 22, 24, 26, 28 s; no probe for normal trials.
- Match each workload/repetition across the ten conditions. Use distinct, recorded integer synchronization seeds across replicates, reusing the same seed for the matching scenario/repetition across conditions. Proposed deterministic seed mapping: attack `499000 + r`, normal `499100 + r`, legitimate slow `499200 + r`, with r starting at 1.
- Generate a fixed randomized execution order with a separate order seed (proposed 4992026), save the full manifest before starting and preserve it across resumptions. Use a unique run ID and output directory per attempt; no overwrite. No optional stopping or changes to repetitions based on observed detection performance.

These repetition counts are practical for an undergraduate exploratory study, not a statistical power guarantee. With ten attacks per condition, event rates are coarse (10 percentage points per attack); report uncertainty accordingly. The former training, baseline and validation runs must not enter the main batch statistics.

## 6. Ground truth and evaluation

`probe-ground-truth.json` records actual attack start s and end e using the shared monotonic clock. The ground truth is bounded activity of the probe, not an independently established denial of service. Normal and legitimate-slow trials have no attack interval. The observation window [a,b] is defined by actual collector timestamps.

### 6.1 Freshness and polling

For a retrieved observation with end timestamp b, read age = read-completion time − b; decision age = decision-completion time − b. Use seconds after conversion from nanoseconds. The primary freshness metric is age at completed decision, including inference latency. This is an observation-age measure for the implemented twin pipeline, not a claim to implement every formal AoDT component. Report per-trial mean, maximum and nearest-rank 95th percentile decision age. Report read age separately only if derived from the recorded read-age fields; the current evaluation summary computes decision age. Repeated reads of the same observation count as separate real decisions; report update counts alongside them. Age is conditional on successful decisions, so do not silently omit availability information.

### 6.2 Current-state detection

For decision-completion time t, y(t)=1 if s ≤ t < e, otherwise 0. Compare the model prediction with this actual current attack state. Each executed decision is classified TN, FP, FN or TP. Metrics:

- Precision = TP/(TP+FP).
- Recall = TP/(TP+FN).
- F1 = 2TP/(2TP+FP+FN).
- FPR = FP/(FP+TN).

Zero-denominator ratios are undefined (JSON null / N/A), not arbitrarily 0 or 100%. Take this into account especially in benign-only and all-negative prediction trials. Missing decisions are not TNs or FNs in this decision-conditional confusion matrix. Current-state recall alone is therefore not sufficient to characterize the detector.

### 6.3 Historical classification and fresh reference

For the exact source observation behind a twin decision, its attack-window label is 1 if a < e and b > s, otherwise 0. Compare predictions with these historical labels separately (`sourceWindow`); exclude windows strictly straddling e. This evaluates whether a model classified the observation it actually received, not whether that observation represents the current state. Repeated source snapshots can occur in this decision-level metric.

Additionally, apply the same checksum-verified frozen model offline to each eligible raw `service_A` collector observation (`--fresh-reference`) once. Use the same source-window labels and closure-window exclusion. This measures classification performance without synchronization-induced omission or repeated stale reads. The fresh reference is offline and does not measure real-time latency. Do not simply subtract its recall from current-state recall as a causal estimate: the label time bases and observation counts differ. Examine matched workload comparisons, source timestamps and missing observations to explain degradation. Ground truth is used for evaluation only.

### 6.4 Attack-level detection and delay (primary security outcomes)

Use a fixed attribution horizon of 20 seconds from actual attack onset; it is a design choice that gives the tested policies an opportunity to deliver delayed information while defining a finite missed-attack endpoint. With the proposed schedule, the 60 s run covers the horizon. Verify this using actual timestamps for every attack trial.

An attributable positive decision must be based on an observation whose window overlaps the attack interval. For event attribution, use the overlap rule including closure-straddling windows (the closure exclusion applies only to source-window classification and the fresh reference).

- Active: first attributable positive occurs at s ≤ t < e and within the horizon.
- Late: first attributable positive occurs at e ≤ t ≤ s+20 s.
- Missed: no attributable positive by s+20 s.
- Detection delay = t_first − s for active and late detected attacks; null for missed attacks. Report active-only and active-or-late counts/rates, late and missed fractions, and delay among detected attacks with its denominator. Do not impute 20 s as the measured delay for a missed attack. Positives after the horizon are recorded separately, never retroactively counted as timely detection.

Each trial has one attack, so repeated positive decisions do not inflate the event detection rate. Attack-level rates use all valid attack trials for the condition. A positive on a source window unrelated to the attack cannot establish attributable event detection, even if it is a current-state TP. The event metric and current-state metrics answer different questions.

### 6.5 False alarms and availability

Report FP counts/rates separately for normal, legitimate-slow and attack trials. For attack trials, the evaluator distinguishes positives from attack-overlapping source windows after attack cessation (`late_attack_snapshot`) from other benign-time false positives. `legitimate_slow_trial` denotes the scenario, not proof that every positive was caused by the slow connections. Consecutive false positives of the same type in recorded read order form an episode; unavailable reads or non-FP decisions interrupt the episode. This is the evaluator's episode definition, not guaranteed continuity at unobserved times.

Record total actual `service_A` read attempts, executed decisions, uninitialized reads and other unavailable outcomes. Availability = executed decisions / logged read attempts. Also record unavailable attempts starting during the attack. Because the observer is sequential and can skip nominal opportunities, availability of 100% need not mean full time coverage. Report decision/read counts per trial and achieved read/decision rate using measured elapsed time; assess actual timestamp gaps and whether attack-active reads were absent. Do not treat missing polling opportunities as executed negatives. The existing evaluator provides counts and elapsed time; achieved rates can be derived in aggregation. If no service read was logged, the current evaluator rejects the trial; record this as an explicit infrastructure/analysis issue and account for it in run disposition, rather than silently removing it.

### 6.6 Communication and processing indicators

| Metric | Actual measurement boundary |
|---|---|
| Selected synchronization snapshots | `queued` + `configured_drop`, per stream; do not double-count queue and final delivery records |
| Configured drops | Number of `configured_drop` events; realized configured loss = drops / selected snapshots |
| Accepted updates | Confirmed `accepted` outcome events; distinguish cancellations at horizon and failed/unconfirmed writes |
| Publication payload volume | Sum of `jsonPayloadBytes` for accepted writes, separately `service_A` and all streams |
| Processing overhead | `parentProcessCpuNs` for the measured integration-process region; report seconds and measured elapsed time |
| Inference latency | Per-decision `inferenceDurationNs`; mean in existing evaluator |

Accepted JSON payload bytes are not total network bandwidth, full HTTP/TCP traffic or read traffic. Parent-process CPU time does not include all Ditto containers or every subprocess (especially the model worker). Inference duration is elapsed time, not CPU time. The original research plan proposed collector/DT CPU usage; the existing implementation establishes only these narrower indicators. Report that scope transparently. If full Ditto CPU measurement is required by the supervisor, implement and validate it consistently before the main batch rather than claim it was measured. Do not modify processing instrumentation mid-batch.

## 7. Validity, reproducibility and analysis plan

Before the main batch, rerun `python3 -m unittest discover -s tests -v` and the frozen-model checksum check; verify Ditto authentication and responsiveness. Record implementation commit, environment, planned manifest and all seeds. The current runner creates unique run resources and checks run IDs; the evaluator matches decision inputs to raw collector and accepted sequence IDs and verifies value/timing consistency. The 21 tests include synthetic metric and attribution scenarios; seven validation executions exercised the real pipeline. These checks do not prove every possible failure mode is covered.

Use the runner's integration checks (including sufficient accepted/read versions across streams and benign request success) and evaluator consistency checks. Preserve the complete logs and metadata; verify requested settings against actual manifest, expected workload completion (opened/closed connections, recorded timestamps, successful benign completion and verified attack activity where applicable), and absence of unexpected collection/worker/delivery failures. A missed or late attack, ordinary configured drops, uninitialized reads, fewer updates and false positives are valid measured outcomes, not grounds for exclusion. Verify actual onset+20 s is inside the run. Keep failed attempts and reasons in a run ledger; a technical failure is distinguishable from poor detector performance. Retry documented technical failures with the same planned workload/seed and new attempt ID; do not overwrite or choose preferable results. Log failed-run rates by condition and discuss potential selection bias if a setting frequently fails the existing integration checks. Stop and investigate repeated infrastructure failures rather than silently retrying indefinitely. Any revised protocol must be versioned and consistently applied before comparing conditions.

Use `evaluate_experiment.py` on completed runs with `--fresh-reference`. Verify the run ledger and intended replicate counts before aggregation. For each condition and scenario, report per-trial summaries and variability (median/IQR or mean/SD, with sample counts). Pool confusion counts within the same condition/scenario for decision-weighted metrics; also show per-trial distributions and defined denominators. If reporting a combined F1/precision, state the scenario weighting/mixture; it is not a deployment estimate. Decision rows are temporally correlated; treat runs (matched repetition blocks) as the experimental units, not independent predictions. Report Wilson 95% intervals for attack-event proportions as descriptive uncertainty and, where feasible, matched-block bootstrap intervals for comparisons using trial units; with only 5 or 10 replicates, interpret these cautiously and do not claim high-powered population inference. Compare each impairment level with matched baseline runs. Avoid claiming monotonic degradation or statistical significance without supporting evidence. Configured loss can change sender load and scheduling, so a lower observed age in an individual lossy run is possible.

Planned plots: configured interval/delay/loss versus mean and tail decision age; active/late/missed rates and detection delay; current-state recall and F1 alongside source-window and fresh-reference performance (label distinction explicit); false-positive rates by traffic scenario; availability/read counts; accepted update counts and payload volume; parent-process CPU and inference latency. Explore actual age versus current-state accuracy or attack timeliness descriptively (account for different trials/scenarios and avoid treating repeated decisions as independent). Plots and aggregation scripts still need preparation/verification before final analysis.

## 8. Validation evidence and current status

The following runs are preliminary implementation validation only. They must not be counted among the planned 200 trials.

| Validation run | Mean decision age (s) | Current-state recall | Event outcome | First attributable detection (s) |
|---|---:|---:|---|---:|
| `syncval-baseline-03` | 2.168 | 50.0% | active | 3.248 |
| `syncval-interval-03` | 3.730 | 0% | late | 6.238 |
| `syncval-delay-03` | 3.524 | 33.3% | active | 4.137 |
| `syncval-loss-03` | 1.991 | 80.0% | active | 2.073 |
| `finalval-normal-01` | 2.131 | N/A | N/A | N/A |
| `finalval-slow-01` | 1.832 | N/A | N/A | N/A |
| `finalval-interval10-01` | 6.004 | 0% | missed | N/A |

For the first four trials, accepted `service_A` updates were 54, 11, 56 and 43 respectively. The 2 s delay trial recorded a minimum selection-to-release delay of 2.067 s. The 30% loss trial had 15 configured drops out of 58 selected snapshots (25.86% realized). All four passed the snapshot consistency audit; all seven passed integration. The normal trial had 57 TN and zero FP; legitimate slow had 52 TN and six FP, with all four requests completed; the 10 s interval trial had seven FN, no positive decisions and nine uninitialized reads. The latter demonstrates handling of missed attacks, not a universal result for that interval. The new result metadata correctly indicated model execution and attack presence in the final three trials. Historical validation metadata are preserved even where legacy fields were inaccurate; evaluated decisions and probe logs are the evidence of execution. The observed validation outcomes justify feasibility but do not establish the final effects.

Repository evidence: `aadb5cd` (four synchronization validation trials and audit); `0cd2caf` (evaluation script, tests and first report); `e267e46` (final runner corrections, final three validation trials and report). Reports: `validation_reports/syncval-03.json`, `validation_reports/finalval-01.json`. Source files include `topology.py`, `integration.py`, `pipeline.py`, `instrumented_http_server.py`, `http_telemetry.py`, `detector_client.py`, `detector_worker.py`, `experiment_trial.py`, `evaluate_experiment.py` and `tests/`. Preserve raw logs, manifests, ground truth, result summaries and code history. Do not publish credentials, environment files, virtual environments or unrelated temporary files. Use explicit paths when committing ignored run artifacts. Public release only after appropriate review/approval.

## 9. Limitations and remaining work

- No demonstrated service disruption: the label refers to Slowloris traffic activity, not confirmed DoS success or prevention.
- The detector has a known slow-client false-alarm limitation, a small training dataset and a restricted held-out test set; the study evaluates synchronization with this fixed detector, not a general intrusion detector.
- Single emulated topology, one service, one short attack workload, one VM/Ditto deployment; no wireless/physical hardware or broad external validity.
- Application-level impairment, one-factor design, finite observation and attribution horizons; no combined impairment, adaptive synchronization or mitigation conclusions.
- Sequential nominal polling, scheduler jitter, API delays and resource variation influence actual freshness. Missing time coverage and conditional age/decision metrics must be reported. Only limited publication and processing indicators are measured, not comprehensive system costs.
- Modest independent repetition counts, overlapping source windows/repeated observations and resource-related trial failures limit inference. Preserve trial-level uncertainty and report failed attempts.
- Full main-batch automation, randomized manifest generation, preflight and aggregation validation are pending. The 2 s interval, 1/5 s delays and 10/20% loss levels have not yet been individually exercised end-to-end in this validation set; supported by the same mechanism, they need suitable preflight/smoke checks before their main runs. No main research results have been collected.

**Next:** write the System Model based on the implemented network, telemetry, twin, synchronization and detector. Put the numerical matrix, repetitions, ground truth, metrics and analysis plan in Experimental Setup/Methodology. Then prepare and smoke-test the main-run automation, verify the checked-in protocol and environment, run the main batch, analyze results and complete the paper. This is a consolidated proposed-to-freeze protocol, subject to supervisor guidance and the remaining automation checks; it does not imply professor approval or independent access to the VM.
