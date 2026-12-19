# ADM Project T1: Page Carving

After a DELETE in PostgreSQL, can someone who copies the raw table file read the deleted rows? We write a Python parser for raw heap pages, try to recover deleted rows, and test VACUUM as a defense.

Seed paper: J. Wagner, A. Rasin, J. Grier. Database forensic analysis through internal structure carving. Digital Investigation 14 (DFRWS 2015). doi:10.1016/j.diin.2015.05.013

Everything runs locally in Docker with synthetic data.

## Team

- Houda Toudali
- Aya Benjelloun 
- Riad Benbrahim

## Setup

Needs Docker and Python 3.

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
docker compose up -d --wait
python -m database.generate --rows 1000 --seed 42
python -m database.env_info
```

Take a snapshot (copy of the raw table file) into snapshots/:

```
python -m database.snapshot after_delete
```

Run the parser on a snapshot:

```
python -m src.parser snapshots/after_delete.heap --rows deleted
```

`--rows` can be all, deleted or live. `--csv out.csv` saves every record.

The parser finds rows in two ways, shown in the method column. The pointer method follows each line pointer of a page to its row, like PostgreSQL does. The residual method scans the bytes of the page that no line pointer covers, in 8 byte steps. It keeps a spot only if it looks like a row header of our table (header of 24 bytes, 2 columns, no NULLs, valid xmin and ctid) followed by a readable value. It never uses the ground truth.

Pointer records have the status live, deleted (xmax set) or no data (the pointer no longer leads to a row). Residual records have the status deleted (xmax set), unknown (xmax not set but no pointer leads to the row), partial (the header looks right but the value is broken, only the id is kept) or duplicate (an old copy of a row already found, left behind when PostgreSQL compacted the page). A duplicate is never counted as a recovery. The summary prints one line per method.

Check the parser against pageinspect (right after a snapshot) and run the tests:

```
python -m tests.check_pageinspect snapshots/after_delete.heap
python -m unittest
```

Open psql: `docker compose exec postgres psql -U t1 -d carving`

Reset everything: `docker compose down -v`

## Schema

```sql
CREATE TABLE secrets (
    id integer NOT NULL,
    secret text NOT NULL
) WITH (autovacuum_enabled = false);
```

Values look like SECRET-000042-k3f9a1. The same seed always gives the same data. The full dataset is saved in data/ as a CSV.

## Parser limits

Only the secrets schema (integer and text), no NULLs, no TOAST or compressed values. The residual method only finds rows whose header survived. A row with an overwritten header is not found, even if part of its value is still in the file. A missing pointer does not prove the bytes are erased. Deleted is what the row header claims, not a visibility check: a row locked with SELECT FOR UPDATE or deleted by a transaction that rolled back would also show as deleted. The pageinspect check only compares pointer records.
