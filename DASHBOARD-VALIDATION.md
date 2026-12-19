# Dashboard validation record

Base implementation: main, babc373c5e1e28416c250ffb109dc86d47c0d9ef. Source and actual historical journals were retrieved using the GitHub connector; the outdated local research checkout was not used.

## Executed successfully

- Existing regression suite before dashboard tests: **28 passed**.
- Final full suite with dashboard tests: **38 discovered; 37 passed, 1 explicitly skipped**. This includes all original 28 regression tests and 9 new dashboard reader/AppTest checks.
- `python -m py_compile dashboard.py dashboard_data.py`: passed.
- Streamlit 1.68.0 / Altair 6.4.0 AppTest: four tabs, default real historical selection, entity switch to iot1, observed/confirmed evidence switch, live toggle and empty-root state completed without app exceptions.
- Real-log temporary-copy tests: incomplete JSONL tail withheld, complete append appears on next load, unavailable files do not become zero counts, invalid status and strict evaluator rejection retained.
- Input hashes before/after data loading and evaluation were identical: run files were not modified.
- Loopback server smoke test: `/_stcore/health` returned `ok` and `/` returned HTTP 200 with Streamlit HTML; temporary server stopped afterward. The check ran outside sandbox network isolation. It did not open Firefox or establish VM access.

## Actual historical evidence

Source: checked-in `runs/dataset-finalval-normal-01/`, unchanged. Direct journal cross-checks agree with dashboard adapters:

| Value | All streams | service_A |
|---|---:|---:|
| Collected observations | 354 | 59 |
| Queued updates | 318 | 58 |
| Accepted updates | 318 | 58 |
| Configured drops | 0 | 0 |
| Accepted JSON payload bytes | 378692 | 64936 |

Provisional service decision ages: mean 2.131342993982456 s, maximum 2.250172099 s, nearest-rank p95 2.219789407 s. Logged decision availability: 0.9827586206896551. These are actual old-journal summaries, not new experimental results.

The current unchanged strict evaluator rejects this historical run with **Detector initialization unverified**. The dashboard correctly withholds final metrics. No legacy metadata was repaired or bypassed.

## Explicitly pending

- `live-verification01` was run inside the user's Ubuntu VMware VM and is not on GitHub or accessible from this workspace. Its logs and `live-verification-results.json` have not been transferred. The opt-in `test_dashboard_live.py` is skipped, not passed. No successful-trial final-metric display validation is claimed.
- Firefox rendering inside Ubuntu, the actual VM's filesystem permissions, and real experiment concurrent monitoring have not been executed here. AppTest and the HTTP smoke check do not substitute for those checks.
- Timed browser auto-refresh is implemented using Streamlit's fragment timer; AppTest exercises reruns/toggle and file-append reading, not a real browser timer/WebSocket session.
- Existing run files have no process heartbeat or saved per-run detector feature contract. Activity state is explicitly inferred; feature usage is labeled from current evaluator metadata, not claimed as historical model attestation.

No research implementation, model, feature extraction, synchronization, topology, generator, evaluator or experimental settings changed. No PR merge was performed.
