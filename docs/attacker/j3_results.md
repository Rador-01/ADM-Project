# J3 Attacker results and evidence audit

**T1: Page Carving of PostgreSQL heap files**  
Houda Toudali (Attacker), with Riad Benbrahim (Builder) and Aya Benjelloun (Defender & Writer)  
Experimental date: 19 December 2026. Offline audit of the supplied artifacts.

## 1. Experimental design

The attacker receives a read-only copy of the heap and knows the fixed table schema, not the original deleted values. Each formal trial uses a fresh isolated PostgreSQL 16.16 container with synthetic short text, 8,192-byte pages, disabled server and table autovacuum, no network, and temporary storage. There are 1,000 original rows and 100 selected deletions per formal trial. The five seeds 42–46 are reused across conditions to align their datasets and selected IDs; repetitions use separate containers. E2 measures immediate post-delete recovery, E4 investigates idle delays, and E5 applies separate insert or update workloads to surviving data after deletion. SQL verification follows the required snapshot; the E5 workload itself intentionally accesses the table. The independent synthetic ground truth was not passed to the parser.

The explicit-deleted-claim recovery rate is the number of distinct complete `(id, secret)` pairs in deletion ground truth recovered with status `deleted`, divided by 100, multiplied by 100. Pointer recovery follows line pointers; additional residual recovery counts correct residual matches not already recovered via pointers. Combined recovery is their union. Unique complete deleted claims not in the target ground truth are counted as false positives, even when the bytes represent a valid old row version. Unknown, partial and duplicate candidates are separate diagnostics. This scoring policy is described as provisional in the recorded documentation.

## 2. Offline audit

The audit examined all 48 attempt directories: 45 successful formal trials, two successful pilots (E1 and E2), and one failed E4 attempt. All formal conditions contain exactly one successful evaluation for each planned seed. The E1 pilot and all 46 deletion trials passed the baseline exact-match check, for 47 successful baselines in total.

- All 93 heap snapshots matched recorded SHA-256, relation size and page count; re-parsing with the unchanged Builder parser reproduced every saved parser CSV row. This is a replay with the same parser, not an independent implementation of PostgreSQL decoding.
- Seeded fixtures were regenerated and verified exactly, including update and insert fixtures. An independent set-based scoring implementation matched every recorded evaluation metric for the 45 formal trials and E2 pilot. The post-condition live tuple multisets also matched the expected surviving and newly inserted/updated values.
- The 46 completed deletion trials recorded 100 committed deletions, snapshot acquisition before SQL verification, and the expected live row count with zero selected deleted IDs visible: 900 without inserts, 1,000 after 100 inserts and 1,400 after 500 inserts.
- All 47 completed attempts recorded the same image ID and environment. The boundary of this audit is the archived evidence: SQL was not rerun, host access was not independently monitored, and CHECKPOINT plus copying is not an atomic filesystem snapshot.
- Git history and code hashes identify runner commits `0baaaf1` (17 formal trials) and `fe87dde` (28 formal trials). The fix changed readiness, failure logging and resumption, not fixture generation, scoring or the Builder parser. Of 240 recorded code hashes across all attempts, 144 exactly match Git blobs; 96 match the two Builder parser files after LF-to-CRLF conversion. The unchanged prediction document hash matches exactly on all attempts. Its draft text was committed at `0baaaf1` before the first recorded pilot at 18:52 UTC. No finalized approval of the document or scoring protocol is present in the supplied evidence; the predictions below are therefore evaluated as recorded draft predictions, not a verified team-approved preregistration.

## 3. Results

Five fresh repetitions per formal condition. All rates are percentages; ranges are observed min–max, not confidence intervals. Additional residual median is computed separately and need not add to the pointer median.

| Condition | Pointer median (range) | Additional residual median | Combined median (range) | Recovered total / 500 | False positives per trial |
|---|---:|---:|---:|---:|---:|
| E2 immediate | 100 (100–100) | 0 | 100 (100–100) | 500 | 0 |
| E4 idle 0 min | 100 (100–100) | 0 | 100 (100–100) | 500 | 0 |
| E4 idle 1 min | 100 (100–100) | 0 | 100 (100–100) | 500 | 0 |
| E4 idle 5 min | 100 (100–100) | 0 | 100 (100–100) | 500 | 0 |
| E4 idle 10 min | 100 (100–100) | 0 | 100 (100–100) | 500 | 0 |
| E5 100 inserts | 100 (100–100) | 0 | 100 (100–100) | 500 | 0 |
| E5 500 inserts | 100 (100–100) | 0 | 100 (100–100) | 500 | 0 |
| E5 100 updates | 3 (0–6) | 1 | 5 (3–7) | 24 | 100 |
| E5 500 updates | 0 (0–0) | 0 | 0 (0–0) | 0 | 500 |

**H1, immediate recovery:** Supported for the tested schema and environment: both medians are 100%, exceeding the predicted 50% threshold. All targeted deleted pairs were still accessible through pointers immediately after deletion.

**H3, elapsed time:** Supported by the recorded outcomes: pointer and combined medians differ by zero percentage points across all four planned conditions, within the draft five-point tolerance. Monotonic delete-to-snapshot-start intervals were close to 0, 60, 300 and 600 seconds. The two clock anomalies described below qualify the interpretation of real wall-clock elapsed time. This demonstrates no observed decrease during the tested idle periods with autovacuum disabled, not persistence for arbitrary durations or active databases.

**H4, activity:** Partially supported. The prediction of lower medians holds for both update workloads and both recovery metrics. It is not supported for either insert workload, whose recovery remains 100%. Heap size medians grow from 9 pages (E2) to 10 and 13 pages after 100 and 500 inserts, consistent with additional heap allocation rather than removal of the targeted tuples in these trials. Updates can create obsolete versions and access/prune/reorganize pages; the observed difference is consistent with pruning and space reuse, but no internal PostgreSQL trace establishes the precise physical cause for every tuple.

**Value of residual carving:** Under 100 updates, pointer recovery totals 14/500; residual carving adds 10 distinct correct matches, raising the combined total to 24/500. The five combined rates are 3%, 7%, 3%, 6%, and 5%. Seed 45 particularly demonstrates the extra capability: zero pointer matches, six additional residual matches. Under 500 updates, neither method reconstructs a complete target pair. Across the 45 formal trials, there were no unknown, partial, incomplete or unsupported candidates under the recorded policy; 59 residual duplicate entries and 986 metadata-only entries were retained as diagnostics.

### False-positive interpretation

For every update trial, all incorrect explicit-deleted-claim pairs exactly matched the original `(id, secret)` pairs of IDs selected by that trial's independent `updates.csv` fixture. The replacement values were also present among expected live results. Across five 100-update trials and five 500-update trials, this accounts for all 3,000 false positives, with zero remaining unexplained pairs. These are real obsolete pre-update values, not necessarily fabrication or decoding errors. They are false positives for the narrower task of identifying explicitly deleted ground-truth rows. The parser's header-based status is not a full PostgreSQL visibility check and does not distinguish all update and delete events.

## 4. Deviations and limitations

- Failed E4 seed 44 (5 min, original attempt) ended after 3.876 seconds with `FATAL: the database system is shutting down`, no recorded DELETE, and no recovery evaluation. The pre-fix runner did not retain the failed container log. A temporary-server readiness race is plausible from the code and error, not proven by the failed container. The subsequent retry `retry-01` preserves the original planned identity and succeeded with the new TCP/authentication check. Both attempt directories remain intact. Only the successful attempt contributes a measured outcome.
- E4 5-minute seed 43: monotonic delay 300.012 s versus timestamp-derived delay 299.979 s, but total wall time exceeds recorded monotonic runtime by 1,099.631 s; the discrepancy occurred after snapshot verification. The runner README reports a journal clock change, but the journal itself is absent from the archive. Seed 44 retry: monotonic delay 300.019 s versus wall-clock delay 424.318 s, discrepancy 124.298 s during the waiting window. Both are flagged, retained and included, not silently discarded. Removing either flagged successful trial descriptively would not change the observed five-minute median/range, since all five outcomes are 100%; this is a sensitivity observation, not an exclusion rule. True physical elapsed time for the retry is uncertain (suspend versus clock adjustment not established).
- Synthetic, schema-specific uncompressed non-null data, a small relation, one server version and five seeds per condition limit generalization. Results quantify exact complete target reconstruction under this parser and policy, not all recoverability. Missing tuple pointers or zero reconstructed pairs do not establish physical erasure. Host filesystem remnants, WAL, backups, memory, indexes and arbitrary damaged headers are outside scope. The attack uses a read-only copy; no database access at recovery time is required.
- Four separate E5 workload intensities are the conditions in the committed draft, but no independent team approval artifact is supplied. The full existing unit suite could not be replayed in this offline audit environment because `psycopg` is absent (22 runnable tests passed; the remaining parser/evaluator sample tests depend on that package). The user's earlier full-suite result was 30 passing tests. The 93 direct heap replays and independent metric comparisons did not require `psycopg`.
- E3 was optional and not performed. No VACUUM defense measurements were supplied: H2 remains unevaluated, and secure erasure is not claimed.

## 5. Figures and reproducibility

All figures use the audited CSVs; PDFs are vector graphics for the final paper and PNGs are 300 dpi for slides. The E5 comparison reports condition medians with min–max whiskers; the residual contribution plot uses individual trials so separate medians are not improperly stacked.

- [E2 immediate recovery](../../results/j3_audit/figures/figure_e2_immediate.pdf)
- [E4 idle recovery](../../results/j3_audit/figures/figure_e4_idle.pdf)
- [E5 workload comparison](../../results/j3_audit/figures/figure_e5_workload.pdf)
- [Pointer versus additional residual carving](../../results/j3_audit/figures/figure_pointer_vs_combined.pdf)

Full trial data, attempt records, checksum manifest, code-version verification, diagnostic fields and reproducibility commands: [J3 audit package](../../results/j3_audit/README.md). No new database experiment was performed during this audit.
