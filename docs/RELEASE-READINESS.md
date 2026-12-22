# Release readiness

Status checked on 2026-12-22 after the extension completed. Both campaigns and the descriptive 240-trial synthesis are audited; this is not a completed public-release declaration.

| Requested outcome | Status | Remaining work |
| --- | --- | --- |
| Main contains the validated implementation | Published | Main includes experiment tooling, both stages' provenance and the audited descriptive 240-trial results |
| VM runs the corresponding commit | Separate roles | The VM publication checkout was synchronized to main at the last successful verification. The completed experiments retain execution revision `f2843d7af09b79bbe007b2850c09706a0a6f3f40` for exact replay; its experimental runtime files match the published implementation. This does not mean every VM file or the execution checkout has the current main commit ID |
| Final detector and experiment scripts are versioned | Partial | Detector code, selection contract/hash and campaign/extension scripts are tracked. The actual final LR model bundle is VM-local; publish or archive it with selection metadata and an availability policy |
| Results trace to their source revisions | Both stages documented | The combined export retains campaign identity, execution revision, evidence path and attempt ID; both stages' manifest/audit hashes and replacement mappings are recorded |
| Historical experiments remain preserved | Preserved | Earlier Git history/artifacts remain; VM evidence and invalid attempts remain in place. Not every raw historical artifact is on GitHub |
| README identifies LR/W1/C=0.1 and historical RF | Done | See README and research index |
| Synchronization experiment status is accurate | Done for this snapshot | Original 200 and extension 40 complete; extension final audit PASS; 240-trial synthesis independently verified |
| Installation, artifact access and exact reproduction | Partial | Dependencies, recorded paths, commands and hashes are documented. Raw inputs/model remain VM-local; clean public end-to-end reproduction has not been demonstrated. VM full report verifier additionally needs Matplotlib |
| License and citation | Done | MIT and CITATION.cff credit Roua Hajj Chehade; add release-specific version metadata at release time |
| Credential/privacy review | Partial | Tracked text was pattern-scanned; all reachable Git objects were scanned for high-confidence secret signatures. No such historical signature was found; the working-tree match was a fixture. This is not a complete manual privacy review or security clearance |
| Current versus historical index | Done | See RESEARCH-INDEX.md; runtime paths are preserved |
| Stable paper release/tag | Pending | Finish remaining release checks, then create a stable tag/release and record its full commit in the paper |

## Synchronization policy during execution

VM publication checkout: `/home/roua-hc/EECE499/eece499-publication-main`.

Protected execution checkout: `/home/roua-hc/EECE499/eece499-rf-comparison`.

Both campaigns are now complete. The publication checkout tracks main while the original execution checkout stays pinned for exact replay and preserved source-integrity verification. A byte-identical runtime and a matching publication checkout do not mean all VM datasets, models or raw records are already in GitHub.

The 240-trial synthesis passed 642 aggregate/report checks. Its VM analysis matched all 40 extension raw-audit and live-evaluator replays and verified 1,144 extension and 5,721 original evidence hashes. The original 200 exported trial records and original report package remain preserved. See the combined package for the two-stage design limitation and nine valid missed events.

The 634-check cross-format verifier passed in the Windows analysis environment. On the VM, the publication/main commit match, clean checkouts, unchanged runtime source, final model hash, extension tooling equality and 114 archived artifact hashes were independently checked. The full cross-format verifier did not run there because Matplotlib is absent from the system Python environment.
