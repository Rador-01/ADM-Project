# ADM Project T1: Page Carving

After a DELETE in PostgreSQL, can someone who copies the raw table file read the deleted rows? We write a Python parser for raw heap pages, try to recover deleted rows, and test VACUUM as a defense.

Seed paper: J. Wagner, A. Rasin, J. Grier. Database forensic analysis through internal structure carving. Digital Investigation 14 (DFRWS 2015). doi:10.1016/j.diin.2015.05.013

Everything runs locally in Docker with synthetic data.

## Team

- Houda Toudali
- Aya Benjelloun
- Riad Benbrahim

## Requirements

Docker Desktop and Python 3 (tested with 3.12). The only Python dependency is psycopg, listed in requirements.txt.

The database runs in Docker from compose.yaml: PostgreSQL 16 (image postgres:16, version 16.16 when we tested), 8 KB pages, data checksums off and autovacuum off. It listens on port 5433 of localhost with user t1, password t1 and database carving. These are lab only credentials. The pageinspect extension is installed on the first start, only to check the parser. docs/environment.txt records the exact version and settings, and `python -m database.env_info` writes it again.

## Setup

From the repository root:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
docker compose up -d --wait
python -m database.generate --rows 1000 --seed 42
```

On Windows, activate with `.venv\Scripts\activate`. Run every script as a module from the repository root.

Open psql: `docker compose exec postgres psql -U t1 -d carving`

Reset the database: `docker compose down -v`, then `docker compose up -d --wait` and run `python -m database.generate` again.

## Schema and data

```sql
CREATE TABLE secrets (
    id integer NOT NULL,
    secret text NOT NULL
) WITH (autovacuum_enabled = false);
```

`python -m database.generate` drops and recreates this table, then inserts the rows in id order. Values look like SECRET-000042-k3f9a1, and the same seed always gives the same data. The dataset is saved to data/dataset_n1000_s42.csv. This CSV is the ground truth, the parser never reads it.

Both columns are NOT NULL and the values are short, so rows have no null bitmap and nothing is TOASTed or compressed. A row is 49 bytes and takes 56 bytes in the page because of alignment. A page holds 136 rows, so 1000 rows fill 8 pages.

## Snapshots

`python -m database.snapshot <name>` copies the raw table file at one moment. This copy is the stolen file of our threat model. The script finds the file path in the catalog without reading the table, runs CHECKPOINT so every change is written to the file, and copies the file out of the container with docker cp into snapshots/<name>.heap. It checks the size and writes snapshots/<name>.json with the time, source path, page count and sha256.

Never run a SELECT on secrets between the DELETE and the snapshot. Reading a nearly full page makes PostgreSQL prune it, which removes the pointers of the deleted rows and overwrites most of their bytes.

Example run:

```
python -m database.generate --rows 1000 --seed 42
docker compose exec postgres psql -U t1 -d carving -c "DELETE FROM secrets WHERE id % 10 = 0;"
python -m database.snapshot after_delete
python -m src.parser snapshots/after_delete.heap --rows deleted
```

The parser prints the 100 deleted rows and ends with:

```
pages: 8  pointers: 1000  live: 900  deleted: 100  no data: 0  errors: 0
residual: deleted: 0  unknown: 0  partial: 0  duplicate: 0
```

## Parser

```
python -m src.parser snapshots/after_delete.heap --rows deleted --csv snapshots/after_delete.csv
```

The parser reads the file directly, without SQL or pageinspect. It prints the page headers and two summary lines. `--rows` can be all, deleted or live. `--csv` saves every record. Write the CSV into snapshots/ so it is not committed by mistake. From Python:

```python
from src.parser.heap import parse_file

pages, records = parse_file("snapshots/after_delete.heap")
```

Each record has page, lp, lp_flags, lp_off, lp_len, xmin, xmax, status, id, secret, error and method. The CSV has the same columns.

The parser finds rows in two ways, shown in the method column. The pointer method follows each line pointer of a page to its row, like PostgreSQL does. The residual method scans the bytes of the page that no line pointer covers, in 8 byte steps. It keeps a spot only if it looks like a row header of our table (header of 24 bytes, 2 columns, no NULLs, valid xmin and ctid) followed by a readable value. It never uses the ground truth.

Pointer records have the status live, deleted (xmax set) or no data (the pointer no longer leads to a row). Residual records have the status deleted (xmax set), unknown (xmax not set but no pointer leads to the row), partial (the header looks right but the value is broken, only the id is kept) or duplicate (an old copy of a row already found, left behind when PostgreSQL compacted the page). A duplicate is never counted as a recovery.

## Tests

```
python -m unittest
python -m tests.check_pageinspect snapshots/after_delete.heap
```

The 7 unit tests need no database. They use three fixed snapshots in samples/: after_delete (right after deleting the ids ending in 0), after_select (the same after one SELECT count(*) pruned the pages) and after_vacuum (the same after VACUUM, with no SELECT before). They compare the decoded values with the generator, and check residual recovery, duplicates and a broken row.

The pageinspect check compares every page header and line pointer of a snapshot with pageinspect, PostgreSQL's own raw page reader. It compares with the table as it is now, so run it right after the snapshot. It should print 0 mismatches.

## Parser limits

Only the secrets schema (integer and text), no NULLs, no TOAST or compressed values. The residual method only finds rows whose header survived. A row with an overwritten header is not found, even if part of its value is still in the file. A missing pointer does not prove the bytes are erased. Deleted is what the row header claims, not a visibility check: a row locked with SELECT FOR UPDATE or deleted by a transaction that rolled back would also show as deleted. The pageinspect check only compares pointer records.

## Files

database/ holds the schema, the data generator, the snapshot script and the connection settings. src/parser/ is the parser. tests/ has the unit tests and the pageinspect check, and samples/ the three test snapshots. docs/ holds the proposal, the environment record, the defense notes and the paper text. data/ and snapshots/ are created when you run the scripts and are not committed.
