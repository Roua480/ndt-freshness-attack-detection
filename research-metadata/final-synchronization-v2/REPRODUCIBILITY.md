# Reproducibility

Execution checkout: `/home/roua-hc/EECE499/eece499-rf-comparison`
Frozen execution revision: `f2843d7af09b79bbe007b2850c09706a0a6f3f40` (unchanged, clean checkout).
Raw campaign: `/home/roua-hc/EECE499/sync-campaign-lr-w1-final-v2`
Analysis output: `/home/roua-hc/EECE499/final-synchronization-analysis-v2`
Model SHA-256: `fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8`.
Manifest SHA-256: `045e32ef793abb06d6eddcb359bc7bbdf105de890041ef73cc65bd6d2e22670b`.

## Actual numerical analysis commands (Ubuntu)
```bash
ML=/home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python
OUT=/home/roua-hc/EECE499/final-synchronization-analysis-v2
"$ML" -B "$OUT/analysis/analyze_final.py"
"$ML" -B "$OUT/analysis/supplement.py"
```
The scripts use exclusive output files. Do not rerun over this final package. For a replay use a separate fresh analysis directory and change only OUT in the copied scripts; retain identical input paths/semantics. No root is required to read the completed public trial records. No experiments are launched.

## Rendering and reporting (existing Windows Python/Matplotlib environment)
```powershell
python analysis/render_results.py <analysis-directory>
python analysis/write_report.py <analysis-directory>
python analysis/verify_results.py <analysis-directory>
```
The renderer uses existing Matplotlib/NumPy only. All experimental metric extraction and independent trial replay ran in Ubuntu; Windows rendering does not access raw campaign data or model data. The fallback Matplotlib path in the renderer is specific to this research Windows workspace; use a normal Matplotlib environment for portability.

No raw dataset is included in this ZIP. Reproduction of raw replays requires the campaign evidence and frozen model on the research VM. The package includes full per-trial summaries, actual event records, code and numeric plot series. Existing evaluation scripts are used with the explicit LR/W1 contract; obsolete `freshness_report.py` and RF/W6 design builders were not executed.

Audit compares all valid raw-evidence records to their saved independent audits and campaign-audit-04.json, checks the SHA chain and 5721 recorded file hashes, then recomputes current-state confusion from actual decisions. A write audit guard prevents the numerical analysis from writing outside its new output directory. Original execution source was not edited or committed by this milestone.

Ratios in CSV/LaTeX are fractions unless explicitly labeled pp; Markdown percentages multiply by 100. All ten LaTeX tables compiled successfully in a standalone five-page Tectonic preview; the existing paper was not compiled or changed here. Figure exports are PDF/PNG/SVG; PNG resolution is 350 dpi.
