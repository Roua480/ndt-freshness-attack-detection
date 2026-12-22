# Paper: combined 240-trial evaluation

[Read the compiled paper](EECE499_240_Trial_Paper.pdf). `main.tex`, `references.bib` and the four vector figure PDFs form the self-contained LaTeX project. Upload these files to Overleaf and select `main.tex`; the IEEEtran conference class is used. The `*-rows.tex` files preserve the generated table rows; those rows are already inlined in `main.tex`.

The paper matches the [combined results](../research-metadata/combined-synchronization-240-v1/COMBINED-RESULTS.md) from publication commit `bbaf04d417ea7bcc476b7a608a96be6f3f15b2d5`: 240 accepted trials across 12 conditions, 144 attacks, 135 detected and nine missed. I10 detects 10/12; I20 detects 5/12. The original 200-trial campaign remains separately identifiable. Experimental execution revision remains `f2843d7af09b79bbe007b2850c09706a0a6f3f40`.

Compilation succeeded with Tectonic 0.17 and bibliography/cross-reference reruns: 10 pages. `validation.json` records 71 checks covering table rows, plotted series, scoped counts, detector evidence, source hashes and references. No final-pass unresolved citations/references, missing glyphs or overfull boxes were found; nonfatal local font-substitution/underfull warnings remain. Overleaf/pdfLaTeX was not independently tested. Existing literature references were preserved rather than independently re-audited.

The paper discloses AI assistance, the post-original-results extension design and single-VM/workload limitations. Public model/raw-data availability, complete privacy review and a stable release tag remain pending. This PDF is a research revision for author review, not a claim of submission or acceptance.
