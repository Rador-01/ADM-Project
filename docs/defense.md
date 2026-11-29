# Defense

## Mechanism

PostgreSQL uses MVCC to manage row versions. A committed DELETE makes a row invisible to subsequent queries, but its physical contents may remain in the heap file.

We propose standard VACUUM as a defense against deleted row recovery. VACUUM reclaims space occupied by obsolete tuples when they are no longer required by active transactions. This space becomes available for reuse.

We use standard VACUUM rather than VACUUM FULL because our objective is to study recovery within the existing heap file without rewriting the entire table.

## Experimental protocol

The defense will be evaluated using the existing PostgreSQL 16 environment, data generator, snapshot script and Python parser.

For each repetition:

1. Generate a clean synthetic dataset.
2. Delete the selected rows and commit the transaction.
3. Capture a raw heap snapshot.
4. Execute VACUUM secrets.
5. Capture a second raw heap snapshot.
6. Parse both snapshots and compare the recovered records with the ground truth.

Autovacuum remains disabled. No SELECT is executed on the test table between deletion and the second snapshot. This avoids introducing page pruning through an additional table scan.

Predictions must be committed before the corresponding experiments are executed.

## Measurements

The defense will be evaluated using the following metrics:

- Deleted row recovery rate before and after VACUUM.
- Relative reduction in recovery rate.
- VACUUM execution time in milliseconds.
- Heap file size before and after VACUUM, in bytes and pages.

The execution time will cover the VACUUM command itself, excluding dataset generation, snapshot acquisition and parsing.

Experiments will be repeated under equivalent conditions. Results will be reported using the median and spread.

## Limitations

VACUUM is a maintenance operation, not a secure erasure mechanism. Reclaimed space may retain residual bytes.

The current parser recovers tuples that remain accessible through line pointers. A reduction in recovery rate therefore does not prove that the original data has been physically erased.

For J2, we use the existing parser. For J3, we plan to extend recovery to residual bytes in free space.

Our evaluation is limited to the main heap file of the local test table. WAL files, backups, previously acquired snapshots and physical storage recovery are outside the scope.

## References

PostgreSQL 16 Documentation, Routine Vacuuming:
https://www.postgresql.org/docs/16/routine-vacuuming.html

PostgreSQL 16 Documentation, VACUUM:
https://www.postgresql.org/docs/16/sql-vacuum.html

PostgreSQL 16 Documentation, Database Page Layout:
https://www.postgresql.org/docs/16/storage-page-layout.html
