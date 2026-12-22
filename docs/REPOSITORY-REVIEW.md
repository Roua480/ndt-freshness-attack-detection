# Repository consistency review

This review covers the public repository's documentation, tracked source syntax, local Markdown links, published numerical artifacts, paper metadata and high-confidence credential patterns. It is not a full functional test of the VM testbed or a complete privacy/security clearance. No experiments were rerun and no detector/evaluation code was changed by this cleanup.

## Final-setup checklist

| Requested outcome | Finding |
| --- | --- |
| GitHub main contains the final validated implementation | **Done.** Main includes the final experimental runtime, versioned main/extension tooling, audited 240-trial synthesis and revised paper |
| VM testbed runs the corresponding main commit | **Not literally the same commit.** The last verified VM publication checkout matched main; the clean experimental checkout remains at `f2843d7af09b79bbe007b2850c09706a0a6f3f40` for exact replay. Experimental runtime source matched. A new SSH check timed out during this review, so current live VM alignment is not newly certified |
| Final detector and experiment scripts are versioned | **Partial.** LR code, frozen contract/hash, main scripts and extension tooling are tracked. The actual selected LR model bundle remains VM-local; the tracked RF bundles are historical |
| Experimental results trace to source revisions | **Done for the published 240-trial result set.** Exports retain campaign, trial/attempt, execution revision and evidence path; both stages' manifest/audit hashes and replacement mappings are documented |
| Historical experiments remain preserved | **Done.** Existing historical paths and Git history remain. Stage notices clarify old protocol statements without changing their original bodies. Raw VM evidence availability is a separate matter |

## Publication-cleanup checklist

| Original finding | Result of this review |
| --- | --- |
| Main points to an older implementation | Fixed previously; main includes the final implementation and combined results |
| README presents RF as current | Fixed; README identifies frozen LR/W1/C=0.1. `models/README.md` explicitly distinguishes the historical `frozen_detector/` directory |
| README says synchronization is pending | Fixed; 240 accepted trials across 12 conditions, comprising the original 200 plus completed extension 40 |
| VM-local dependencies and artifacts are unclear | Partly addressed: recorded commands, environment dependencies, model/manifest hashes and input availability are documented. Raw inputs and final LR bundle are still not publicly archived, and several scripts retain VM-specific paths |
| License/citation missing | Fixed: MIT license and CITATION.cff name Roua Hajj Chehade |
| Credentials/privacy need a complete review | Still open. The pattern scan found no high-confidence secret signatures in reachable Git objects. Its working-tree password match was an explicit test fixture. This is not equivalent to complete manual privacy review |
| Current versus historical work is unclear | Fixed in the research index, root stage notices and model artifact guide. Shared runtime paths were preserved |

The requested **Publication preparation** section and operational checkout-policy text were removed from the root README. The README now describes the project, completed results, implementation, reproducibility, historical work, citation/license and AI assistance. Detailed limitations stay in the reproduction/review documents rather than presenting internal preparation instructions as the project overview.

## Checks and findings

- The repository default branch is main and its description matches the project. GitHub reports it as public.
- All 109 tracked Python source files parsed successfully. This establishes syntax consistency, not runtime correctness on Windows or a fresh Ubuntu installation.
- Local Markdown links were checked across the repository; none were broken.
- All 144 hashes in the original and combined numerical artifact manifests matched. Those archived outputs were not modified.
- README population counts, condition settings, detection outcomes, model hash and both manifest hashes were checked against the archived numerical source/contracts.
- The updated paper is already on main with its PDF, LaTeX source and 71-check validation record. Numerical result and paper files were not modified by this cleanup.
- Earlier top-level protocol documents carried pending/locked or RF-stage descriptions. Added stage-specific notices make clear that those statements are historical, not current project status.
- Reporting needed Matplotlib in addition to the ML dependency list. Added `requirements-analysis.txt` with the recorded NumPy/Matplotlib reporting versions. No clean dependency installation was performed in this review.
- No release or Git tag was present when checked. A full commit URL remains available, but a stable research release is still useful for paper citation.

## Remaining work worth fixing

1. Archive the selected LR bundle with its selection metadata and a clear artifact access policy; retain the recorded SHA-256. Do not substitute the historical RF model.
2. Decide how raw corrected dataset and campaign evidence will be distributed or accessed, then demonstrate reproduction from those documented inputs.
3. Parameterize or document the remaining absolute VM paths and specify the complete testbed/service setup for a fresh installation. The summary-report command is not a full experimental deployment recipe.
4. Complete a manual tracked-file/history privacy review; pattern scanning alone cannot rule out sensitive content.
5. Create a stable release/tag after the remaining release decisions, and add its version to citation metadata and the paper.

No major refactor is needed for these documentation and artifact-availability improvements. Renaming shared RF/W6 helpers or moving historical working code is optional and should be separate from the reproducibility snapshot.
