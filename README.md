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

Only the secrets schema (integer and text), no NULLs, no TOAST or compressed values. Only rows reachable through line pointers, leftover bytes in free space are not searched yet. A row locked with SELECT FOR UPDATE would also show as deleted.
