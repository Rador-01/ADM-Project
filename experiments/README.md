# T1: Page Carving | Attacker | J2

This package prepares the baseline experiment. It uses synthetic data only and does not contain a heap parser or real recovery results. Run database scripts only on your own disposable local PostgreSQL laboratory.

## Files

- `experiments/generate_dataset.py`: creates 1,000 synthetic records and selects 100 for deletion.
- `experiments/fixtures/dataset.csv`: initial records.
- `experiments/fixtures/deleted_ids.csv`: selected IDs (random selection seed 42).
- `experiments/fixtures/ground_truth.csv`: expected ID/value pairs for the selected records.
- `experiments/prepare_dataset.sql`: loads the dataset into a new test schema.
- `experiments/delete_records.sql`: checks the fixtures, exports actual ground truth, deletes the selected rows and commits.
- `experiments/verify_deletion.sql`: checks logical deletion in a new session.
- `experiments/evaluate_recovery.py`: measures recovery from the Builder's decoded CSV.
- `results/recovery_results.csv`: empty results template.

## 1. Before integration

Use Python 3. No external Python packages are required. The three CSV fixtures are already generated, so you do not need to run the generator now. If you want a fresh dataset, move all three fixture files to a separate trial folder before running:

```sh
python experiments/generate_dataset.py
```

The fixed seed makes the deletion selection repeatable. Values are independently generated with `secrets`, are unique, and are not derived from the IDs. Reuse the supplied dataset to reproduce the same starting values. For new independent trials, save each dataset and its selection seed; never overwrite previous trial data.

Commit the hypotheses before measuring. Confirm PostgreSQL version, schema and parser output with the Builder. The proposed table is `t1_lab.lab_records(id INTEGER PRIMARY KEY, secret TEXT NOT NULL)`. Autovacuum is disabled on this test table, not on the entire server. The primary key index is not an attack input.

## 2. Run with the Builder

The commands below assume that the Builder has exposed the local PostgreSQL laboratory to a local `psql` client, with an empty disposable database named `t1_lab`, port 5432 and user `postgres`. Replace these connection values with the Builder's actual settings. Run from the package root so that the client-side `\copy` paths work. If using `psql` inside Docker instead, the Builder must make this package accessible inside the container and run from the same relative directory. Do not use an existing non-laboratory database.

```sh
psql -h localhost -p 5432 -U postgres -d t1_lab -f experiments/prepare_dataset.sql
```

Expected (not measured): 1,000 rows. Record the actual version, block size and table settings. Ask the Builder to obtain a consistent pre-deletion heap snapshot and validate the parser against the initial dataset. Avoid concurrent sessions and background activity. The preparation script deliberately fails if the test schema already exists; use a new disposable database for another trial.

```sh
psql -h localhost -p 5432 -U postgres -d t1_lab -f experiments/delete_records.sql
```

This saves `ground_truth_db.csv` using the actual values in PostgreSQL before deleting the rows. It checks that these values match the prepared ground truth. The CSV export is a client-side file and is not rolled back if a later SQL operation fails; only use it if the full script completes successfully and commits. Archive it with each trial. Expected: 100 deleted rows.

**Stop after deletion.** Ask the Builder to capture a consistent post-deletion heap snapshot before running the verification queries. Record the snapshot method, time and relation identity. COMMIT alone does not guarantee that a raw file copy contains the latest page contents. Do not copy a changing file and assume consistency. Even with autovacuum disabled, page accesses may trigger pruning.

After the snapshot, verify in a new SQL session:

```sh
psql -h localhost -p 5432 -U postgres -d t1_lab -f experiments/verify_deletion.sql
```

Expected (not measured): `remaining_rows = 900` and `deleted_ids_still_visible = 0`. If any check fails, stop and record the failed trial.

## 3. Evaluate the parser output

The Builder should provide a CSV named `recovered.csv` with at least `id,secret` columns. Keep the full dataset, deletion IDs, ground truth and SQL logs outside the parser's input directory. The parser receives only the heap copy and schema/storage information. The evaluator alone receives the ground truth. Do not use this CSV contract as proof that the Builder has already implemented it.

If the parser returns all decoded records (live and deleted):

```sh
python experiments/evaluate_recovery.py recovered.csv --ground-truth experiments/fixtures/ground_truth_db.csv --mode all
```

If the parser explicitly returns only records it claims are deleted:

```sh
python experiments/evaluate_recovery.py recovered.csv --ground-truth experiments/fixtures/ground_truth_db.csv --mode claimed-deleted --results results/recovery_results.csv --trial 1 --condition after_delete
```

Use `--results`, `--trial` and `--condition` together to save an actual measured trial. The results template assumes the 1,000-row baseline. `all` mode counts unique exact ID/value matches but does not measure deletion-classification false positives. `claimed-deleted` counts each unique claimed ID/value pair absent from ground truth as a false positive, including a live row or a wrong value. Duplicate exact pairs are counted once. An empty recovered CSV must still have the `id,secret` header. Invalid CSV input is reported as an error, not as zero recovery. A header-only result template is supplied because no real experiments have been run.

For pre-deletion parser validation, compare decoded records to the initial dataset separately (all 1,000 records should match); do not log this as a deleted-row recovery trial. For later VACUUM experiments, agree on paired snapshots and controls with the Defender. Keep raw outputs and metadata (version, snapshot hash/time, autovacuum, parser revision, trial and workload) with each trial.

## Status

J2 preparation only. The schema and CSV contract are proposals and must be agreed with the Builder. Python fixture generation and evaluation can be tested without a database. PostgreSQL execution, raw snapshot acquisition and parser integration require the team's local environment.
