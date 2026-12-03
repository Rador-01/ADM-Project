# T1 baseline integration

Use only the dedicated disposable local laboratory. The Builder's PostgreSQL 16 service uses database `carving`, user `t1`, port 5433 and password `t1`. Install Docker, a local `psql` client, Python 3 and `pip install -r requirements.txt` (psycopg). Run commands from the repository root. The commands below are for Task 6B, not Task 6A.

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
python -c 'import csv; a=list(csv.DictReader(open("experiments/fixtures/dataset.csv"))); b=list(csv.DictReader(open("/tmp/baseline_parser.csv"))); assert len(b)==len(a)==1000 and all(r["status"]=="live" and not r["error"] for r in b) and {(r["id"],r["secret"]) for r in a}=={(r["id"],r["secret"]) for r in b}; print("Baseline parser matches 1000 records")'
psql -h 127.0.0.1 -p 5433 -U t1 -d carving -v ON_ERROR_STOP=1 -f experiments/delete_records.sql
python -m database.snapshot after_delete
psql -h 127.0.0.1 -p 5433 -U t1 -d carving -v ON_ERROR_STOP=1 -f experiments/verify_deletion.sql
python -m src.parser snapshots/after_delete.heap --csv /tmp/after_delete_parser.csv
python experiments/evaluate_recovery.py /tmp/after_delete_parser.csv --ground-truth experiments/fixtures/ground_truth_db.csv --mode parser --results results/recovery_results.csv --trial 1 --condition after_delete
```

Stop if any command fails. Archive the exported ground truth and both snapshot `.heap` and `.json` files, parser CSV, environment information, SQL logs and results before another trial. `database.env_info` overwrites `docs/environment.txt`, so preserve any existing file before running it. Snapshots with the same name and the database ground truth export are overwritten. Use distinct names or archive them first. Five independent trials per condition are planned, not implemented automatically; regenerate and archive fixtures for independent trials, recording their selection seed. The generator refuses to overwrite fixtures. Coordinate fresh database setup with the Builder. Coordinate future paired defense conditions with the Defender; VACUUM trials are not implemented here.

The snapshot tool runs `CHECKPOINT` after querying relation identity and size, then copies the heap and checks its size and records a hash. COMMIT alone does not flush dirty pages. The checkpoint and copy are not atomic with concurrent writes, so keep the table quiescent throughout. Capture immediately after the delete commit, before verification or any other table access, which could prune pages. Snapshot metadata assumes 8192-byte pages; confirm `block_size` is 8192 and the relation is unsegmented. The snapshot lookup uses an unqualified relation name; ensure no other `secrets` table exists. The Builder must address these limitations if those conditions cannot be guaranteed.

## Parser and evaluation

The parser takes a copied heap file and exports every line pointer, regardless of `--rows`, with columns `page,lp,lp_flags,lp_off,lp_len,xmin,xmax,status,id,secret,error`. Flags are normal, unused, redirect or dead. Normal pointers may decode an integer and short text; other pointers can contain metadata only. Unsupported or malformed entries are reported separately. TOAST, compression, free-space carving and other schemas are unsupported. A missing line pointer does not prove physical erasure.

`--mode parser` counts unique exact ID and secret pairs claimed deleted and reports unique incorrect claimed pairs as false positives. Live rows are excluded from deleted claims. This is a claim based on xmax and an infomask bit, not a transaction visibility check: locks and aborted transactions can be misclassified. A wrong secret for a selected ID is an incorrect claim, not a correct recovery. Metadata-only and unsupported counts are printed but are not saved in the results template; archive the evaluation output. `--mode all` and `--mode claimed-deleted` accept simple `id,secret` CSV files; all mode does not measure false positives. No simulated results belong in `results/recovery_results.csv`.
