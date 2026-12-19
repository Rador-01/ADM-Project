# J3 E6 prediction: standard VACUUM

H2: the median combined exact deleted-record recovery rate after standard VACUUM is lower than the median before VACUUM across five paired repetitions. The pointer-based recovery median is also expected to decrease. An unchanged or higher median falsifies the corresponding prediction. Additional residual recovery is measured separately; we do not predict that it will necessarily be zero.

A committed DELETE makes a row invisible to normal queries, but its obsolete tuple may remain in the heap. VACUUM reclaims space that is no longer needed by active transactions. It may remove the references to obsolete tuples and compact pages. Some bytes may persist, and VACUUM is not a secure erasure operation.

The experiment uses the existing J3 runner and evaluator, with 1,000 original synthetic rows, 100 selected deletions and independent seeds 42 to 46. Use fresh isolated PostgreSQL 16 containers, 8 KB pages, autovacuum disabled and no concurrent workload. Take paired heap snapshots immediately after deletion and after VACUUM public.secrets, without an intervening table read. Verify SQL visibility only after both snapshots. Use the same scoring policy as the attack experiments: distinct complete ID and secret matches explicitly classified as deleted, with additional residual matches counted only once. Unknown, partial and duplicate records are diagnostics, not confirmed recoveries.

Record recovery rates, false positives, relative reduction when the baseline is nonzero, heap size and page counts, and VACUUM wall-clock command duration in milliseconds. The duration includes the Docker/psql invocation overhead and excludes snapshot acquisition, parsing and dataset preparation. Report median and range; do not assume a numerical cost or file-size decrease.

This prediction is for the new paired E6 experiments only. Earlier baseline, workload and Builder sample observations informed the prediction but are not the five new E6 measurements.
