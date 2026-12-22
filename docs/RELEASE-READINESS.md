# Release readiness

Status checked on 2026-12-22. This is a research snapshot while the interval extension continues, not a completed release declaration.

| Requested outcome | Status | Remaining work |
| --- | --- | --- |
| Main contains the validated implementation | Published | The completed 200-trial implementation is on main; the extension has not finished its final audit |
| VM runs the corresponding commit | Partial | The VM publication checkout tracks main. Active execution remains clean at `f2843d7af09b79bbe007b2850c09706a0a6f3f40`; runtime files match. Commit IDs differ because publication adds documentation/artifacts. After execution and audit finish, reconcile the execution checkout without rewriting provenance |
| Final detector and experiment scripts are versioned | Partial | Detector code, selection contract/hash and campaign/extension scripts are tracked. The actual final LR model bundle is VM-local; publish or archive it with selection metadata and an availability policy |
| Results trace to their source revisions | Completed main campaign documented | Final reports identify the execution revision, manifest/model hashes and preserved attempt mapping. Complete equivalent provenance for the extension after its audit |
| Historical experiments remain preserved | Preserved | Earlier Git history/artifacts remain; VM evidence and invalid attempts remain in place. Not every raw historical artifact is on GitHub |
| README identifies LR/W1/C=0.1 and historical RF | Done | See README and research index |
| Synchronization experiment status is accurate | Done for this snapshot | Main campaign complete; I10/I20 extension running. Update after final extension audit |
| Installation, artifact access and exact reproduction | Partial | Dependencies, recorded paths, commands and hashes are documented. Raw inputs/model remain VM-local; clean public end-to-end reproduction has not been demonstrated. VM full report verifier additionally needs Matplotlib |
| License and citation | Done | MIT and CITATION.cff credit Roua Hajj Chehade; add release-specific version metadata at release time |
| Credential/privacy review | Partial | Tracked text was pattern-scanned; all reachable Git objects were scanned for high-confidence secret signatures. No such historical signature was found; the working-tree match was a fixture. This is not a complete manual privacy review or security clearance |
| Current versus historical index | Done | See RESEARCH-INDEX.md; runtime paths are preserved |
| Stable paper release/tag | Pending | Finish extension auditing and release checks, then create a stable tag/release and record its full commit in the paper |

## Synchronization policy during execution

VM publication checkout: `/home/roua-hc/EECE499/eece499-publication-main`.

Protected execution checkout: `/home/roua-hc/EECE499/eece499-rf-comparison`.

The publication checkout can track main while execution stays pinned. Do not switch, pull, edit or move the active execution checkout during the campaign. A byte-identical runtime and a matching publication checkout do not mean all VM datasets, models or raw records are already in GitHub.

The 634-check cross-format verifier passed in the Windows analysis environment. On the VM, the publication/main commit match, clean checkouts, unchanged runtime source, final model hash, extension tooling equality and 114 archived artifact hashes were independently checked. The full cross-format verifier did not run there because Matplotlib is absent from the system Python environment.
