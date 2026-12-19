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

The execution time is the elapsed wall-clock time around the runner’s VACUUM command, including Docker exec and psql startup overhead, but excluding dataset generation, snapshot acquisition and parsing. This measures the cost seen by the experiment runner, not isolated server execution time.

Experiments will be repeated under equivalent conditions. Results will be reported using the median and spread.

## Limitations

VACUUM is a maintenance operation, not a secure erasure mechanism. Reclaimed space may retain residual bytes.

For J2, the parser recovered tuples through line pointers. The J3 parser also examines uncovered page regions for residual tuples. We measure pointer recovery, additional residual recovery and their deduplicated union. Complete exact ID and value matches explicitly marked deleted count as recovery; false positives and uncertain candidates are reported separately. Zero recovery with this parser does not prove physical erasure.

Our evaluation is limited to the main heap file of the local test table. WAL files, backups, previously acquired snapshots and physical storage recovery are outside the scope.

## Reproduction

Use the attacker's existing isolated J3 runner and independent evaluator. The paired VACUUM mode captures both snapshots before SQL verification. Use five repetitions with seeds 42 to 46. No persistent project database or shared laboratory table is modified.

Commit predictions/vacuum_j3.md before execution. From the repository root (PowerShell):

```powershell
New-Item -ItemType Directory -Path snapshots/e6
python -m experiments.run_j3_trials --condition E2 --paired-vacuum --base-seed 42 --repetitions 5 --output-root snapshots/e6
python -m experiments.run_j3_trials --condition E2 --paired-vacuum --base-seed 42 --repetitions 5 --output-root snapshots/e6 --execute
python -m src.defense.summarize --evidence snapshots/e6 --out results/e6
```

The first runner command is a dry run. The second starts disposable Docker containers without a published port. Use an existing local PostgreSQL 16 image, and record its actual image ID and version. The five successful trials must use the same image and version; compare them with the earlier attack experiment environment. If a trial fails, retain its evidence and use the runner's --start-repetition, --repetitions and --attempt options to resume only missing repetitions. Stop if a failure is unexplained.

Keep the evidence directory separately, including both heap snapshots, parser CSVs, execution events and metadata. Commit the reviewed summary CSVs and relevant figures only. With matplotlib installed (as for the attack figures), reproduce the defense figure from the measured summary:

```powershell
python -m src.defense.plot --summary results/e6/summary.csv --out results/e6/figure_vacuum.pdf
```
The summary script verifies snapshot checksums, recalculates evaluation metrics from the recorded parser output, retains attempt records and summarizes paired results by median and range. The parser output is not independently decoded a second time by this script.

## References

PostgreSQL 16 Documentation, Routine Vacuuming:
https://www.postgresql.org/docs/16/routine-vacuuming.html

PostgreSQL 16 Documentation, VACUUM:
https://www.postgresql.org/docs/16/sql-vacuum.html

PostgreSQL 16 Documentation, Database Page Layout:
https://www.postgresql.org/docs/16/storage-page-layout.html
