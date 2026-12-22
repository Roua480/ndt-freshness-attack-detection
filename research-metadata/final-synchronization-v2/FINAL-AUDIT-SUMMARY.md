# Final consolidated audit — PASS

Exactly 200 distinct planned trials contribute one final valid audited attempt each. All three invalid originals remain preserved; only their explicitly authorized a02 replacements enter scientific aggregation. No discontinued-v1 trial is included.

| Check | Count |
|---|---|
| Planned distinct trials | 200 |
| Valid final attempts | 200 |
| Total execution attempts | 203 |
| Preserved historical invalid attempts | 3 |
| Unresolved invalid trials | 0 |
| Incomplete trials | 0 |
| Attack events | 120 |
| Benign trials | 80 |
| Conditions | 10 |
| Independent repetitions per cell | 4 |
| Six-second attacks | 60 |
| Fifteen-second attacks | 60 |
| Raw evidence hashes verified | 5721 |
| Independent raw-audit replays | 200 |
| Independent live-evaluator replays | 200 |

All 200 raw-record audit replays and all 200 separate live-evaluator replays match the saved trial audits and campaign-audit-04.json. The ledger SHA-256 chain, original manifest/plan seal, evidence hashes, actual measurement boundaries, six streams, model hashes, source sequence identities, delivery accounting, decision counts and independent event attribution passed.

Recovery source changes are restricted to bookkeeping/authorization and tests. Frozen experimental pipeline source hashes are unchanged. Every valid attempt uses its recorded authorized execution revision; the frozen detector SHA-256 is consistent throughout.

Design: ten conditions × five categories × four repetitions. Each attack-load/condition cell contains two nominal 6 s and two nominal 15 s attacks; planned phases are 0.125/0.375/0.625/0.875. The sealed parity rule counterbalances duration/phase assignments across conditions. Actual onset times are used for evaluation; planned phase is not assumed achieved exactly.

Actual attack onset lateness: maximum 0.512 s; 77/120 attacks fell in a different quarter-phase bin from the planned bin. These are recorded allowed timing deviations, not exclusions.

Evidence remains in `/home/roua-hc/EECE499/sync-campaign-lr-w1-final-v2/`; this analysis writes only outside it.

Execution revision: `f2843d7af09b79bbe007b2850c09706a0a6f3f40`. Manifest SHA-256: `045e32ef793abb06d6eddcb359bc7bbdf105de890041ef73cc65bd6d2e22670b`. Model SHA-256: `fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8`.
