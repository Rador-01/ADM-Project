-- Run using psql in a fresh, authorized local laboratory database only.
\set ON_ERROR_STOP on
BEGIN;

-- No DROP or TRUNCATE: fail if this schema already exists.
CREATE SCHEMA t1_lab;
CREATE TABLE t1_lab.lab_records (
    id INTEGER PRIMARY KEY,
    secret TEXT NOT NULL
) WITH (autovacuum_enabled = false);

\copy t1_lab.lab_records (id, secret) FROM 'experiments/fixtures/dataset.csv' WITH (FORMAT csv, HEADER true)

DO $$
BEGIN
    IF (SELECT count(*) FROM t1_lab.lab_records) <> 1000 THEN
        RAISE EXCEPTION 'Expected exactly 1000 synthetic records';
    END IF;
END $$;
COMMIT;

SELECT version();
SHOW block_size;
SELECT reloptions FROM pg_class WHERE oid = 't1_lab.lab_records'::regclass;
SELECT count(*) AS initial_rows FROM t1_lab.lab_records;
-- Next: ask the Builder to capture the pre-deletion snapshot.
