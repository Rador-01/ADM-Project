# T1 baseline integration

Use only the dedicated disposable local laboratory. The Builder's PostgreSQL 16 service uses database `carving`, user `t1`, port 5433 and password `t1`. Install Docker, a local `psql` client, Python 3 and `pip install -r requirements.txt` (psycopg). Run commands from the repository root. The baseline procedure below is for a future controlled trial; do not run it merely to test the evaluator.

The agreed table is `public.secrets(id integer NOT NULL, secret text NOT NULL)` with table autovacuum disabled. There is no primary key or uniqueness constraint. Preparation creates this table with the Builder's definition and fails if it exists; it never drops an existing table. Use a fresh disposable database. Do not run `database.generate`, which drops and recreates the table and generates different data. The compose configuration also disables autovacuum server-wide. Confirm settings for each trial.

`fixtures/dataset.csv` contains 1,000 short synthetic values suitable for the parser. `deleted_ids.csv` contains 100 distinct IDs selected with seed 42; `ground_truth.csv` contains their original values. Values are randomly generated independently of IDs. Preserve these files per trial. The deletion script verifies the fixtures and exports actual database values to `ground_truth_db.csv` before deletion. This export is not transactional: discard it if the script fails. Keep ground truth and fixtures away from the parser; only the evaluator receives them.

## Future baseline procedure

Commit the prediction before any measurement. Start a fresh authorized lab and ensure no concurrent writes or other sessions access the table during snapshot acquisition. Record the commit IDs or hashes of the parser, scripts, fixtures and prediction, and archive the outputs for each trial. The following assumes the service is running and the database has no `public.secrets` table:

```sh
export PGPASSWORD=t1
psql -h 127.0.0.1 -p 5433 -U t1 -d carving -v ON_ERROR_STOP=1 -f experiments/prepare_dataset.sql
python -m database.env_info
python -m database.snapshot baseline
python -m src.parser snapshots/baseline.heap --csv /tmp/baseline_parser.csv
python -c 'import csv; a=list(csv.DictReader(open("experiments/fixtures/dataset.csv"))); b=[r for r in csv.DictReader(open("/tmp/baseline_parser.csv")) if r["method"]=="pointer"]; assert len(b)==len(a)==1000 and all(r["status"]=="live" and not r["error"] for r in b) and {(r["id"],r["secret"]) for r in a}=={(r["id"],r["secret"]) for r in b}; print("Baseline parser matches 1000 records")'
psql -h 127.0.0.1 -p 5433 -U t1 -d carving -v ON_ERROR_STOP=1 -f experiments/delete_records.sql
python -m database.snapshot after_delete
psql -h 127.0.0.1 -p 5433 -U t1 -d carving -v ON_ERROR_STOP=1 -f experiments/verify_deletion.sql
python -m src.parser snapshots/after_delete.heap --csv /tmp/after_delete_parser.csv
python experiments/evaluate_recovery.py /tmp/after_delete_parser.csv --ground-truth experiments/fixtures/ground_truth_db.csv --mode parser --results results/recovery_results_j3.csv --trial 1 --condition after_delete --total-rows 1000
```

Stop if any command fails. Archive the exported ground truth and both snapshot `.heap` and `.json` files, parser CSV, environment information, SQL logs and results before another trial. `database.env_info` overwrites `docs/environment.txt`, so preserve any existing file before running it. Snapshots with the same name and the database ground truth export are overwritten. Use distinct names or archive them first. Five independent trials per condition are planned, not implemented automatically; regenerate and archive fixtures for independent trials, recording their selection seed. The generator refuses to overwrite fixtures. Coordinate fresh database setup with the Builder. Coordinate future paired defense conditions with the Defender; VACUUM trials are not implemented here.

The snapshot tool runs `CHECKPOINT` after querying relation identity and size, then copies the heap and checks its size and records a hash. COMMIT alone does not flush dirty pages. The checkpoint and copy are not atomic with concurrent writes, so keep the table quiescent throughout. Capture immediately after the delete commit, before verification or any other table access, which could prune pages. Snapshot metadata assumes 8192-byte pages; confirm `block_size` is 8192 and the relation is unsegmented. The snapshot lookup uses an unqualified relation name; ensure no other `secrets` table exists. The Builder must address these limitations if those conditions cannot be guaranteed.

## Parser and evaluation

The parser exports pointer and residual records to CSV, including `method`, `status`, `lp_flags`, `id`, `secret`, and `error`. `--csv` exports all records even when `--rows` filters the display. Older J2 parser CSVs without `method` are treated as pointer-only. Unsupported schemas, TOAST and compression remain parser limitations. A missing pointer or candidate does not prove physical erasure.

**The following scoring policy is provisional until the Builder and Defender review it.** The evaluator receives an independent ground-truth CSV of deleted `id,secret` pairs, kept separate from the parser. Ground truth must be nonempty and have distinct IDs. Each complete candidate is matched by both ID and exact secret; unique pairs count at most once per set. A wrong secret for a selected ID is incorrect.

- `pointer_recovered`: ground-truth pairs in complete pointer records explicitly marked `deleted`.
- `residual_additional_recovered`: ground-truth pairs in complete residual `deleted` claims that were not already recovered by pointer claims. `combined_recovered` is the union of those two sets. Each recovery rate uses the number of ground-truth deleted rows as its denominator, in percent.
- `false_positives`: unique complete explicit `deleted` claim pairs absent from ground truth, across both methods. The method-specific false-positive counts can overlap and therefore need not add up to the combined count. These are incorrect claims relative to the supplied ground truth, which must cover the relevant deletions.
- `unknown_candidates`: unique complete residual pairs marked `unknown`; `unknown_exact_matches` counts their matches with ground truth, and `unknown_additional_exact_matches` excludes pairs already recovered by explicit deleted claims. Unknowns are not confirmed deletion claims and are excluded from recovery and false-positive counts.
- `partial_entries` and `duplicate_entries` count parser rows with those residual statuses. `incomplete_entries` counts other candidate rows with errors, missing values or invalid IDs. `metadata_entries` counts pointer-only metadata; `live_entries` counts complete pointer rows marked live; `unsupported_entries` counts rows with unsupported methods, flags or statuses. These diagnostic counts are per output row, not unique pairs. Partial and duplicate rows are not counted as recovery or false positives, even if some fields match ground truth.

Deletion labels come from parser header heuristics, not a complete PostgreSQL transaction-visibility check. All comparisons are conditional on the supplied ground truth and the parser's own duplicate classification. Preserve the parser CSV and logs for later audit; the evaluator cannot determine whether a missing or malformed candidate contained a deleted record.

For a future real trial, after producing and archiving the parser CSV and ground truth, run:

```sh
python experiments/evaluate_recovery.py /path/to/parser.csv --ground-truth /path/to/ground_truth.csv --mode parser --total-rows 1000 --results results/recovery_results_j3.csv --trial 1 --condition after_delete
```

`--total-rows` is the size of the original dataset, not the number deleted. It may be omitted if unknown, in which case the result field is blank; it cannot be smaller than the ground-truth count. The deletion count is derived from ground truth. `--results` is optional and requires `--trial` and `--condition`. J3 parser mode uses the separate `results/recovery_results_j3.csv` schema and refuses to append to the historical J2 `results/recovery_results.csv`; no simulated measurements belong in either results file. The J3 template contains only a header until real trials are run. Store trial details and environment information separately.

For J2 compatibility, `--mode all` and `--mode claimed-deleted` still accept simple `id,secret` CSVs and the historical results schema. `all` does not measure false positives; `claimed-deleted` counts unique incorrect claims. For these modes, provide `--total-rows` when known instead of assuming 1,000. The existing J2 results file remains unchanged by the J3 upgrade.

Run the offline tests with `python -m unittest -v tests.test_parser tests.test_evaluate_recovery`. They use synthetic records and the fixed heap samples; they do not execute database operations or populate results files.
