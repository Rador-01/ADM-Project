-- Run in a new psql session AFTER the Builder captures the post-deletion snapshot.
\set ON_ERROR_STOP on
BEGIN;
CREATE TEMP TABLE selected_ids (id INTEGER PRIMARY KEY) ON COMMIT DROP;
\copy selected_ids FROM 'experiments/fixtures/deleted_ids.csv' WITH (FORMAT csv, HEADER true)

DO $$
BEGIN
    IF (SELECT count(*) FROM selected_ids) <> 100
       OR (SELECT count(*) FROM public.secrets) <> 900
       OR EXISTS (SELECT 1 FROM public.secrets r JOIN selected_ids s USING (id)) THEN
        RAISE EXCEPTION 'Logical deletion verification failed';
    END IF;
END $$;

SELECT count(*) AS remaining_rows FROM public.secrets;
SELECT count(*) AS deleted_ids_still_visible
FROM public.secrets r JOIN selected_ids s USING (id);
COMMIT;
