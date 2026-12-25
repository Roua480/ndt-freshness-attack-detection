# EECE 499 read-only dashboard

This is a supporting demonstration viewer, not an experimental controller or a new detector. It does not contact Ditto, load the model, start/stop trials, edit run files, or calculate replacement final detection metrics. It imports the existing evaluator as-is.

## Ubuntu / Firefox

From this branch's repository directory, as your ordinary VM user:

```bash
python3 -m venv .venv-dashboard
.venv-dashboard/bin/python -m pip install -r requirements-dashboard.txt
.venv-dashboard/bin/python -m streamlit run dashboard.py --server.address 127.0.0.1 --server.headless true --browser.gatherUsageStats false
```

Open **http://127.0.0.1:8501** in Firefox inside the VM. No sudo or Ditto credentials are needed. Keep this environment separate from `.venv-ml`. The sidebar defaults to this checkout's `runs` directory; point it to `/home/roua-hc/EECE499/eece499-testbed/runs` if necessary. `EECE499_RUNS_DIR` can set that default. Reading requires ordinary filesystem read permission; do not run the dashboard as root to work around unreadable logs.

After installation, the third command is the only startup command. Ctrl+C stops the dashboard without affecting experiments. **Disable it during formal timing/CPU experiments**: rendering and polling consume resources on the shared VM. The server is bound to loopback; there is no authentication system or remote deployment infrastructure.

Select an experiment from the dropdown. Enable Live refresh for three-second local-file polling and discovery of new directories. Turn it off for historical viewing. This refresh cadence is independent of research collection, observation, synchronization and detector settings. The sidebar run-root setting survives fragment refreshes. No browser reload is required while a session is active (Streamlit's `st.fragment(run_every=...)`).

## Four tabs

1. **Network and Architecture**: recorded topology from `integration-manifest.json.topology`, with node roles/IPs/interfaces and links. A separate diagram shows the actual implemented local collection, delivery, REST and model-pipe path; these arrows are not Mininet links. No fallback topology is invented for missing manifests.
2. **Telemetry and Digital Twin**: entity selection across logged streams; collected versus observed or confirmed publication values; timestamps and sequence identity; measurement history. Observed values are what the observer logged, not a claim about Ditto's present state. Confirmed values are reconstructed by joining collector observations to accepted delivery records on run/stream/sequence. Their provenance is explicit. Latest read errors/uninitialized reads remain unavailable instead of silently displaying an older prediction as current.
3. **Synchronization and Freshness**: configured values separately from realized journals; all-stream or service-only update accounting; actual service observation-window duration chart; service decision-age plot/summaries and availability. Configured probability is a fraction (0.3 means 30%).
4. **Attack Detection**: latest logged outcome/time/age, predictions with independent attack-interval shading, strict evaluator event outcome/delay, current-state versus source-window metrics, confusion matrix, unavailable reads, invalid reasons and integration evidence. Repeated predictions are retained. Preview plots are not final scientific validation. Connecting lines guide the eye between discrete decisions; no new decisions are inferred between points.

## Metric provenance and definitions

| Display | Source / computation |
|---|---|
| Nominal observation interval | Manifest `config.sample_interval`; not a claim that every realized window has exactly that duration |
| Actual service observation window | `collector.jsonl`, `service_A`, `windowDurationNs / 1e9` |
| Update/read intervals, holding delay, loss | Manifest `update_interval`, `read_interval`, `delay`, `loss`; absent settings show Unavailable |
| Collected | Collector records with `kind=observation` in chosen stream scope |
| Queued / accepted / dropped | Delivery statuses `queued`, `accepted`, `configured_drop`; these are event counts, not a sum across lifecycle stages |
| Realized update loss | `configured_drop / (queued + configured_drop)`; undefined denominator displays Unavailable. Unselected or superseded observations are NOT counted as drops |
| Other update outcomes | Delivery status counts, including cancellations/unconfirmed/failures, shown separately |
| Accepted JSON payload volume | Sum of `jsonPayloadBytes` on accepted writes, for all streams or service only; excludes read traffic, resource setup, HTTP/TCP headers. Not total bandwidth |
| Collected values | Latest collector observation for selected entity, by observation end |
| Observed twin values | Latest observer attempt and its `values`, with run/stream/sequence and read timestamps; absent values remain absent |
| Confirmed publication values | Collector snapshot matched to latest accepted delivery identity; confirmed by research pipeline, reconstructed for display |
| Detector versus monitoring fields | Existing evaluator's `FEATURES` metadata, dynamically imported. This is the evaluator contract, NOT per-run attestation of consumed model features. No algorithm/feature names are hardcoded in dashboard code |
| Observation age at decision | Logged `decisionObservationAgeNs / 1e9`, service model decisions only, repeated observations retained |
| Age mean/max/p95 and availability (final) | Unmodified `evaluate_experiment.evaluate()` result |
| Age/availability while running or invalid | Explicit provisional journal preview; nearest-rank p95; executed service decisions / logged service attempts. Not nominal polling coverage |
| Current outcome | Latest logged service read's decision kind/prediction (0 Normal, 1 Attack, otherwise Unavailable); not a live query or a freshness guarantee |
| Ground truth | Independently recorded `probe-ground-truth.json.actualStartMonotonicNs` and `actualEndMonotonicNs`; no prediction-derived truth |
| Event outcome/delay and classification | Existing evaluator only. One event per attack trial; current-state labels at decision completion; source-window labels by overlap, excluding closure-straddling windows |
| Invalid reasons | Integration result `invalidTrialReasons` plus exact strict evaluator validation rejection. No final metrics for rejected runs |

Times are monotonic nanoseconds within one host clock epoch, not UTC/wall-clock timestamps. Plots use measurement-start-relative seconds if recorded, otherwise seconds from the earliest logged timestamp; never compare these axes across VM boots. Counters/features retain their logged names/units and aren't rescaled or renamed into invented measurements.

## Completion and missing data

- **Completed** means both result and trial metadata exist. Final metrics additionally require clean parseable, stable journals and a successful strict evaluation.
- **Invalid** means recorded integration failure/invalidation; a strict evaluation rejection is labeled **Invalid for final evaluation**. Legacy runs without verification metadata are rejected faithfully.
- **Running / finalizing** is an explicit inference from files modified within 30 seconds without completion evidence. There is no process heartbeat in existing logs; it cannot prove liveness, and a recently copied unfinished run can look active.
- **Unavailable / stopped** means no recent file/completion evidence. Missing or partial JSON is tolerated with visible warnings. Partial JSONL records are omitted ONLY from provisional previews, never from final evaluator inputs. Mixed/missing run IDs are excluded from previews and warned about; final evaluation reads originals strictly.
- Final evaluator results are cached by file size and nanosecond modification times; updates invalidate the cache. File signatures are checked before/after evaluation. This is best-effort read consistency, not an atomic snapshot protocol. Refresh rereads journals; intended for short research trials, not unlimited archival logs.

## Existing-log limitations (no pipeline changes made)

- Exact live process liveness and current Ditto state cannot be established from logs alone. Accurate liveness would minimally require a run heartbeat; current Ditto inspection would require an explicit read. Neither is implemented.
- The worker announces feature names to its parent, but integration does not save the per-run model contract. Accurate historical feature-usage attestation would minimally require saving that initialization metadata. The UI labels the current evaluator contract honestly instead of changing the research pipeline.
- Observer records do not duplicate source observation start/end; the UI joins them to the collector using identity. Without that collector record, timestamps and confirmed values remain unavailable.
- Docker deployment, container networks and actual Ditto URL are not attested by trial logs; the dashboard does not display assumed endpoint/network details.
- The present evaluator supports `service_A`, binary predictions and one attack event per trial. The UI uses its metadata/results rather than embedding a particular classifier. A future evaluator contract change may require adapting the viewer; unsupported records are not reinterpreted silently.

## Checks

```bash
.venv-dashboard/bin/python -m unittest discover -s tests -v
.venv-dashboard/bin/python -m py_compile dashboard.py dashboard_data.py
```

Dashboard tests use actual checked-in `dataset-finalval-normal-01` journals. Temporary copies simulate interrupted appends and corrupted/missing completion metadata; these tests are not new experimental outcomes. Streamlit AppTest exercises four tabs, entity/provenance selection, live toggle and empty roots. It is not Firefox or live Mininet validation.

### Required live-verification01 cross-check (pending transfer/access)

Select `dataset-live-verification01` and compare the final evaluator-driven panel against `live-verification-results.json`. All decision counts, age statistics, availability, confusion counts, event outcome/delay and accepted payload counts must match before declaring this trial validated. No successful validation of that unavailable VM run is claimed.

An opt-in test performs that numerical cross-check without generating any data:

```bash
EECE499_VALIDATION_RUN=/home/roua-hc/EECE499/eece499-testbed/runs/dataset-live-verification01 \
EECE499_EVALUATION_OUTPUT=/home/roua-hc/EECE499/eece499-testbed/live-verification-results.json \
.venv-dashboard/bin/python -m unittest discover -s tests -p test_dashboard_live.py -v
```

Without both paths the test is explicitly skipped. Do not count that skip as successful real-trial validation.
