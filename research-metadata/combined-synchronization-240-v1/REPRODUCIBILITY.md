# Combined 240-trial analysis: reproduction and provenance

## Scientific scope

This descriptive synthesis combines the original 200 accepted trials with the subsequent 40-trial I10/I20 extension. It is not a retrospectively relabeled original 240-trial design. The extension manifest explicitly identifies its post-original-results status. Each trial retains `campaign`, `execution_revision`, `attempt_id` and `evidence_path` in the exported CSV/JSON. Original and extension replacement mappings remain separate in `final-audit.json`.

Both campaigns used execution commit `f2843d7af09b79bbe007b2850c09706a0a6f3f40`, frozen LR/W1/C=0.1 and model SHA-256 `fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8`. The separate extension tooling is hash-bound by the extension manifest/amendment and is versioned in `../../research-tooling/interval-extension-v1/`.

Original raw evidence: `/home/roua-hc/EECE499/sync-campaign-lr-w1-final-v2`.

Extension raw evidence: `/home/roua-hc/EECE499/sync-interval-extension-v1`.

Original analysis: `/home/roua-hc/EECE499/final-synchronization-analysis-v2`.

New numerical output: `/home/roua-hc/EECE499/combined-synchronization-240-v1-a02`.

The archived extension manifest, final `campaign-audit-02.json`, design seal and replacement amendment are in `extension-provenance/`. The original 200-trial reports and package remain in `../final-synchronization-v2/`. Full raw inputs and model remain VM-local; a public clone cannot perform the raw replay without them.

## Actual numerical command used on the VM

```bash
/home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python -B \
  /home/roua-hc/EECE499/combined-analysis-tooling-240-v1/analyze_combined.py
```

`analysis/analyze_combined.py` and `analysis/shared_analysis.py` are the exact numerical tooling. The latter preserves the existing extraction/statistics implementation. The analysis verifies both campaigns' evidence hashes, unchanged pipeline/model contracts, extension ledger SHA chain and replacement authorization; replays all 40 extension raw audits and live evaluations; independently recomputes confusion from actual completed decisions; and retains the original 200 exported trial records. It does not launch traffic, train a model or rerun the original 200 raw replays. The original results retain their previously completed 200 raw-audit and evaluator replays.

A write guard forbids writes outside the fresh numerical output directory. Output files are exclusive. For another replay, copy the two analysis scripts to a separate tooling directory and change only `OUT` to a fresh destination; preserve input paths and record the copied script hashes. Do not rerun over the existing package or change the execution checkout merely to match the publication commit.

The initial analysis attempt created an empty `/home/roua-hc/EECE499/combined-synchronization-240-v1` directory and stopped on a missing `div` helper import before writing results. The corrected attempt used the separate `-a02` destination above. This was an analysis-code correction, not an experimental retry; no trial or raw evidence was changed.

## Aggregate verification and reporting

From the repository root, with Python, NumPy and Matplotlib installed:

```bash
python research-metadata/combined-synchronization-240-v1/analysis/report_combined.py \
  research-metadata/combined-synchronization-240-v1
```

This command independently checks trial identities, original result preservation, campaign/cell counts, event denominators, confusion aggregation, latency handling and CSV/JSON consistency. It generates the Markdown report, paper-summary CSV, verification JSON and overview figure in PNG/PDF/SVG. There were 642 passing checks for the published package. Run reporting on a disposable copy if preserving every output byte, because it regenerates derived files. Matplotlib is available in the Windows analysis environment; system Python on the VM does not have it. The renderer's fallback path is specific to that Windows workspace; a normal Matplotlib installation avoids that fallback.

The overview figure compares all conditions and marks extension conditions in orange. Latency displays detected-event median/IQR; misses remain in recall denominators. Small per-condition event populations and between-campaign timing differences limit inference. The overall 135/144 detection fraction depends on this particular mix of conditions and is not a general detector performance estimate.
