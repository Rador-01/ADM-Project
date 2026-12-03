-- Run only after predictions are committed and the initial snapshot is ready.
\set ON_ERROR_STOP on
BEGIN;

CREATE TEMP TABLE selected_ids (id INTEGER PRIMARY KEY) ON COMMIT DROP;
CREATE TEMP TABLE expected_deleted (id INTEGER PRIMARY KEY, secret TEXT NOT NULL) ON COMMIT DROP;
\copy selected_ids FROM 'experiments/fixtures/deleted_ids.csv' WITH (FORMAT csv, HEADER true)
\copy expected_deleted FROM 'experiments/fixtures/ground_truth.csv' WITH (FORMAT csv, HEADER true)

DO $$
BEGIN
    IF (SELECT count(*) FROM t1_lab.lab_records) <> 1000
       OR (SELECT count(*) FROM selected_ids) <> 100
       OR (SELECT count(*) FROM expected_deleted) <> 100
       OR (SELECT count(*) FROM t1_lab.lab_records r
           JOIN selected_ids s USING (id)
           JOIN expected_deleted e ON e.id = r.id AND e.secret = r.secret) <> 100 THEN
        RAISE EXCEPTION 'Dataset or selected records do not match the baseline fixtures';
    END IF;
END $$;

-- Preserve the actual database values before deletion, for the evaluator only.
\copy (SELECT r.id, r.secret FROM t1_lab.lab_records r JOIN selected_ids s USING (id) ORDER BY r.id) TO 'experiments/fixtures/ground_truth_db.csv' WITH (FORMAT csv, HEADER true)

DO $$
DECLARE
    deleted_count INTEGER;
BEGIN
    DELETE FROM t1_lab.lab_records r USING selected_ids s WHERE r.id = s.id;
    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    IF deleted_count <> 100 THEN
        RAISE EXCEPTION 'Expected 100 deletions, got %', deleted_count;
    END IF;
    RAISE NOTICE 'Deleted % rows', deleted_count;
END $$;
COMMIT;

-- Stop here. Capture the post-deletion heap snapshot BEFORE verification queries.
