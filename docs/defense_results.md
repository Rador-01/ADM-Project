# E6: Standard VACUUM results

The paired defense experiment uses five fresh PostgreSQL 16.16 containers with seeds 42 to 46. Each repetition starts with 1,000 synthetic rows and deletes 100. The two snapshots are acquired before and after standard VACUUM. SQL verification is scheduled after both snapshots so that a verification query cannot introduce extra pruning before acquisition. The pre-experiment prediction is in `predictions/vacuum_j3.md` (commit 6c36a50); the measured results are in `results/e6/` (commit b5c897d).

## Results

| Seed | Pointer before | Pointer after | Additional residual after | Combined before | Combined after | Reduction | VACUUM (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 42 | 100% | 0% | 12% | 100% | 12% | 88% | 96.35 |
| 43 | 100% | 0% | 8% | 100% | 8% | 92% | 98.84 |
| 44 | 100% | 0% | 10% | 100% | 10% | 90% | 85.19 |
| 45 | 100% | 0% | 17% | 100% | 17% | 83% | 82.41 |
| 46 | 100% | 0% | 13% | 100% | 13% | 87% | 81.74 |
| Median | 100% | 0% | 12% | 100% | 12% | 88% | 85.19 |

Before VACUUM all 100 target pairs were recovered through line pointers in every repetition. After VACUUM no target pair was recovered through pointers, but the residual method recovered 8 to 17 complete target pairs per repetition. The combined median fell from 100% to 12%. The median relative reduction was 88% (range 83% to 92%). The evaluator reported no false positives, unknown or partial entries in these paired trials. Residual duplicate entries were excluded from recovery.

Both parts of H2 are supported by the reported measurements: the median pointer and combined recovery rates decreased. The residual method changes the interpretation of the defense. If only line pointers had been considered, the result would have suggested that no target records remained recoverable. Instead, 60 of 500 target pairs across the five repetitions were recovered after VACUUM. The remaining records might still leave fragments even if this parser cannot reconstruct them.

## Cost

The elapsed command time had a median of 85.19 ms and ranged from 81.74 to 98.84 ms. This is the wall-clock cost to the runner, including Docker exec and psql startup, not isolated PostgreSQL execution time.

The main heap occupied 73,728 bytes (9 pages) before and after VACUUM in every repetition. No reduction in heap file size was observed. Reclaimed internal space may be reused without shortening the file.

## Interpretation and limits

Standard VACUUM can reclaim obsolete tuple space and remove line-pointer access to deleted rows. Page compaction can overwrite some old bytes while leaving other bytes intact. The observed reduction is consistent with this mechanism, but the experiment does not trace the precise fate of each byte. It measures reconstruction with the current parser, not secure physical erasure.

The reported results use one PostgreSQL version, one small synthetic schema and five repetitions. WAL, backups, indexes, memory and physical device remnants are not part of the experiment. The committed summary and individual rows were checked for numerical consistency. The original E6 raw snapshots and event logs are required for an independent evidence replay; the CSVs alone cannot establish their provenance.

## Sources

- [Prediction](https://github.com/Rador-01/ADM-Project/blob/6c36a5051a90974ca3bc28fdd3539ca3d5a6c6bb/predictions/vacuum_j3.md)
- [E6 result commit](https://github.com/Rador-01/ADM-Project/commit/b5c897d6635f73d333a33b2a3572a1bc143ba3a1)
- [PostgreSQL 16 VACUUM](https://www.postgresql.org/docs/16/sql-vacuum.html)
- [PostgreSQL 16 routine vacuuming](https://www.postgresql.org/docs/16/routine-vacuuming.html)
