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

## J3 isolated trial runner

`experiments/run_j3_trials.py` prepares and automates E1, E2, E4 and proposed E5 trials. Its default is **dry-run**: it prints the five planned trials and actions without creating files, connecting to PostgreSQL or invoking Docker. Workload sizes, scoring and [J3 draft predictions](../predictions/j3_draft.md) require team review before measurements; commit the agreed predictions before running trials.

Each repetition creates a new directory under an existing output root and refuses an existing trial directory. Seeds are `base-seed` through `base-seed + repetitions - 1`. Use the same seed schedule for comparable conditions, and a different seed within each condition. Fixtures are deterministic synthetic values generated from separately derived pseudorandom streams; these are not secrets and must not be used as real credentials. The standard dataset contains 1,000 rows; E2/E4/E5 select 100 deletions. E1 is a no-delete baseline. The output is separate from historical J2 fixtures and results.

- E1 loads data, snapshots, and checks all 1,000 pointer records as live exact pairs.
- E2 captures the required snapshot immediately after deletion.
- E4 captures after 0, 1, 5 or 10 minutes of idle time after deletion; use a distinct condition per delay.
- E5 proposes separate `insert-100`, `insert-500`, `update-100` and `update-500` conditions. Updates target surviving rows and intentionally scan the table. Those scans and the old versions created by updates can affect recovery and false positives. Review these workloads with the team before running.

With `--execute`, the runner starts a fresh network-isolated Docker container, uses a tmpfs data directory, disables autovacuum, and stops only that newly created container after the trial. It never resets the project's existing database or Docker volume. It does not publish a port. Do not access the trial container concurrently: isolation cannot prevent a host administrator from using `docker exec`. The required post-delete or post-workload snapshot is taken before verification queries. E5's deliberate workload is the only table access between deletion and snapshot; its update scan can prune pages. Each snapshot uses CHECKPOINT and a file copy, not an atomic filesystem snapshot; the relation must be below 1 GB and use 8 KB pages. The runner validates these constraints and E1 before proceeding.

For each trial, the new directory holds config and code hashes, environment and image ID, reproducible dataset and deletion ground truth, insert/update fixtures, snapshot heaps and metadata, parser CSV and logs, E1 validation, per-trial J3 evaluation (E2/E4/E5), and a duration/event log, including failures where possible. Ground truth is generated separately and the parser sees only the heap. The runner checks the count returned by DELETE and later checks selected IDs are absent, but does not export database-derived pre-delete ground truth; E1 checks the loaded snapshot against the dataset. Review this evidence and invalid trials before analysis. A failed trial directory is retained; choose a new identifier instead of reusing it.

Preview examples, from the repository root, using an existing directory such as `/tmp`:

```sh
python -m experiments.run_j3_trials --condition E1 --base-seed 42 --output-root /tmp
python -m experiments.run_j3_trials --condition E2 --base-seed 42 --output-root /tmp
python -m experiments.run_j3_trials --condition E4 --idle-minutes 5 --base-seed 42 --output-root /tmp
python -m experiments.run_j3_trials --condition E5 --workload insert-100 --base-seed 42 --output-root /tmp
```

Repeat E4 with `--idle-minutes 0`, `1`, `5` and `10`, and E5 with each approved workload. The default is five repetitions; `--repetitions` accepts 1–5. For a later authorized run, replace `/tmp` with a dedicated existing evidence directory, review the printed plan, and add `--execute`. The execution flag starts containers and performs DELETE and, for E5, workload operations in those new synthetic databases. E2's `after_condition.heap` and ground truth can be used as a before-defense reference, and optional paired mode captures both snapshots in the same running container before SQL verification. For a future paired trial, `--paired-vacuum` on E2 prepares a VACUUM and an after-VACUUM snapshot before verification, with separate evaluation and duration. It has not been validated against a live database and needs Aya’s protocol review before use.

### Startup, failure evidence and resuming trials

The official PostgreSQL image first runs a temporary, Unix-socket-only initialization server, stops it, then starts the final server. A socket-based `pg_isready` can succeed during initialization and be followed by a shutdown error. The runner now waits for loopback TCP readiness **and an authenticated query of the intended database** before setup. Its isolated container publishes no ports. Readiness is checked before any table mutation; errors after that point fail the attempt rather than retrying mutations.

Containers are no longer automatically removed on exit. On trial failure, the runner captures `docker logs --timestamps` in the new trial directory as `container.log` before removing its own container. If log capture fails, it records the container ID and leaves that container in place for manual inspection; a cleanup failure is also recorded. Completed trials and previously created directories are never overwritten.

To resume part of a planned five-trial series, keep the original `--base-seed` and use `--start-repetition` plus `--repetitions`. Seeds still equal base seed plus repetition minus one. For a failed directory, `--attempt retry-01` writes to a new `<original-trial-id>--retry-01` directory while retaining the original `trial_id`, repetition and seed in `config.json` and `evaluation.csv`. Attempt labels are recorded separately in `config.json`; never count a failed attempt as an extra repetition. Dry-run first, and check that the intended outputs do not already exist.

The failed E4 trial at `idle-5m/e4-idle5-r03-s44` failed before a recorded deletion; its original files must remain intact. For `idle-5m/e4-idle5-r02-s43`, the recorded delete-to-snapshot monotonic interval is approximately 300.012 seconds, but its wall-clock completion timestamp jumps about 18 minutes beyond the apparent expected time. The system journal records a clock change at that time. This does not establish whether suspend, clock adjustment or another cause was responsible, nor does it establish the real elapsed idle time. Retain the timestamps and flag the trial for interpretation; do not silently discard or replace it. The pre-fix failed container was auto-removed, so its startup log is unavailable.
