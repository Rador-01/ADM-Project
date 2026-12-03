-- Run using psql in a fresh, authorized local laboratory database only.
\set ON_ERROR_STOP on
BEGIN;

-- Fail if the dedicated laboratory table already exists.
CREATE TABLE public.secrets (
    id INTEGER NOT NULL,
    secret TEXT NOT NULL
) WITH (autovacuum_enabled = false);

\copy public.secrets (id, secret) FROM 'experiments/fixtures/dataset.csv' WITH (FORMAT csv, HEADER true)

DO $$
BEGIN
    IF (SELECT count(*) FROM public.secrets) <> 1000 THEN
        RAISE EXCEPTION 'Expected exactly 1000 synthetic records';
    END IF;
END $$;
COMMIT;

SELECT version();
SHOW block_size;
SELECT reloptions FROM pg_class WHERE oid = 'public.secrets'::regclass;
SELECT count(*) AS initial_rows FROM public.secrets;
-- Next: ask the Builder to capture the pre-deletion snapshot.
