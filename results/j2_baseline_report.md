# J2 baseline recovery experiment

## Objective

Validate the raw heap parser on the synthetic dataset, then measure recovery of 100 deleted records in one controlled local PostgreSQL trial.

## Previous blocked attempt (historical)

BLOCKED. On 2026-12-03, Docker and Docker Compose were installed, but the Docker Linux engine was unavailable. `docker ps -a` returned: `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine` and reported that the pipe could not be found. `pg_isready -h 127.0.0.1 -p 5433` reported no response. Container status and existing database contents could not be inspected. No database was created or modified. No measurement was obtained, and the results CSV was not changed.

The documented configuration calls for PostgreSQL 16, port 5433, global autovacuum off, and a table with autovacuum disabled. These are configuration intentions, not observed server settings. Actual server version, page size, relation size and autovacuum settings remain unknown. The schema files specify `public.secrets(id integer NOT NULL, secret text NOT NULL)` for the experimental table, but the live database schema could not be verified. Python 3.14.4, psycopg 3.3.2, psql 18.6, Docker 29.9.2 and Docker Compose 5.6.1 were available.

The parser has no stated version number. Its working-tree SHA-256 hashes were `de23fed78782783a82809fc6170ef0f84a71cd27b3a1d9dcf7c60e6cb62d02b4` for `src/parser/__main__.py` and `2d0f3fd79cecf6f0bc5cfe4cc662c856f753e79b473311a10fe870f26d1c176f` for `src/parser/heap.py`. These files had pre-existing uncommitted changes. Integration commit: `d5ed73dcfcce35666158126a212cf44be659e4e1`. The prediction was committed in `80edbb75214291fde922efa187be52a8218b3bbb`, before this attempted experiment; its SHA-256 was `f9a46453ea814b7e7275670ac3199bfa6076c027974682b4733dc15b93a2bebd`.

## Fixture checks

The dataset contains 1,000 rows, 1,000 distinct identifiers and 1,000 distinct secrets. The deletion selection contains 100 rows and 100 distinct identifiers. Ground truth contains 100 distinct identifiers and matches both the selection and original values. Python's `random.Random(42).sample` reproduces the selected set. The fixture SHA-256 hashes are:

- dataset.csv: `201e39bfe65962306e2df6bae29274836b604b6f68bbec88500af935deb150f4`
- deleted_ids.csv: `d6fe8f31d7a4f457b86f054f653deaae96667584798a49dd3b0c2e17d53cdf4c`
- ground_truth.csv: `eb5253c922a2a148188ffeb588a4bd91a41919e3aba64e12d7cfe724aec4b5a4`

## Commands and results

Read-only checks included `git status --short --branch`, `git log -5 --oneline`, `git log -1 --format='%H %cI %s' -- predictions/j2_hypotheses.pdf`, `docker --version`, `docker compose version`, `docker ps -a`, `pg_isready -h 127.0.0.1 -p 5433`, `python3 --version`, `psql --version`, and `sha256sum src/parser/__main__.py src/parser/heap.py predictions/j2_hypotheses.pdf`. A Python CSV check counted distinct values, compared ground truth with the dataset, reproduced the selection with seed 42, and hashed the fixture files. The repository instructions and listed scripts were inspected without executing their database-modifying operations.

## Parser validation and SQL verification

Not performed. No consistent heap snapshot or actual page size was available, and no rows were loaded or deleted. Consequently, decoded, missing, incorrect, duplicate, unsupported and SQL-visible counts are not measured. No snapshot metadata, parser output, ground truth export, or verification output exists for this attempt.

## Recovery and hypothesis H1

No recovery trial was run. Correct recoveries, incorrect parser claims, missed records, recovery rate, metadata-only entries, unsupported entries and duplicate candidates are not measured. H1 cannot be assessed from this attempt.

## Technical interpretation and limitations

The snapshot implementation requires a running Docker container named `t1-postgres` and connects to its fixed laboratory database. The engine failure prevented safe inspection and establishment of that environment. When the engine is available, first confirm that the fixed target is a fresh dedicated lab and that no existing data will be modified. Confirm the 8192-byte page size and an unsegmented relation before using the snapshot tool. Capture the post-delete snapshot before verification queries. The parser's deleted classification is a header-based heuristic rather than a full transaction visibility check. It does not carve free space, so a missed record would not establish physical erasure. One successful trial would not establish a general conclusion; five independent repetitions per condition are planned later.


## Task 6B: environment validation, 2026-12-03

The earlier engine failure above describes the previous attempt, not the current infrastructure status. The dedicated lab is now available and ready for E1 preparation. No E1 or E2 measurement was made and H1 has not been tested.

### Commands and observations

- `docker inspect t1-postgres --format 'name={{.Name}} image={{.Config.Image}} status={{.State.Status}} health={{if .State.Health}}{{.State.Health.Status}}{{end}} labels={{json .Config.Labels}} ports={{json .NetworkSettings.Ports}} mounts={{json .Mounts}}'` identified the running, healthy `postgres:16` container as Compose project `adm-project`, service `postgres`, using this project's `compose.yaml`. It binds `127.0.0.1:5433` to container port 5432 and uses the `adm-project_pgdata` volume and an initialization-directory bind mount.
- The following read-only catalog and activity queries were executed in the container (no password supplied on the command line):

```sh
docker exec t1-postgres psql -X -U t1 -d carving -v ON_ERROR_STOP=1 -c "SELECT current_database(), current_user, version(), current_setting('block_size') AS block_size, current_setting('autovacuum') AS autovacuum; SELECT n.nspname, c.relname, c.relkind, c.reloptions FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE (n.nspname='public' AND c.relkind IN ('r','p','v','m','f')) OR (c.relname='secrets' AND n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema') ORDER BY 1,2; SELECT a.attname, format_type(a.atttypid,a.atttypmod) AS data_type, a.attnotnull, pg_get_expr(d.adbin,d.adrelid) AS default_value FROM pg_attribute a LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum WHERE a.attrelid=to_regclass('public.secrets') AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum; SELECT conname, contype, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid=to_regclass('public.secrets'); SELECT datname, usename, application_name, client_addr, state, backend_type FROM pg_stat_activity WHERE pid <> pg_backend_pid() ORDER BY datname NULLS FIRST, backend_type; SELECT extname, extversion FROM pg_extension ORDER BY extname;"
```

  PostgreSQL is 16.16 (Debian, x86_64), the connected database is `carving` and user is `t1`; `block_size` is 8192 bytes and global `autovacuum` is `off`. `pageinspect` 1.12 and `plpgsql` 1.0 are installed. There are no public tables, views, materialized views, foreign tables or partitioned tables, and no non-system relation named `secrets` was found. Thus `public.secrets` does not exist: its live columns, constraints, row count, relation size and table-level autovacuum setting are not applicable and cannot yet be verified. No other client backend was visible at inspection time; only four background processes appeared. This is a point-in-time observation, not a guarantee against future connections. No unexpected user relations were observed in the inspected database; this does not establish the contents of other databases.
- `python3 -c "import psycopg; from database.db import DSN; c=psycopg.connect(DSN, connect_timeout=5); print('Host connection:', c.execute(\"select current_database(), current_setting('server_version')\").fetchone()); c.close()"` confirmed the existing host connection reaches `carving` on PostgreSQL 16.16. Initial sandboxed Docker and host-connection attempts failed due to access restrictions; the successful checks ran with elevated access.
- A read-only Python CSV check using `csv.DictReader`, `hashlib.sha256` and `random.Random(42).sample` counted and compared the three files. `dataset.csv` has 1,000 records, IDs 1–1,000 with no duplicates, and 1,000 distinct secrets. `deleted_ids.csv` has 100 distinct IDs; `ground_truth.csv` has 100 distinct IDs, exactly matching the selection and their original values. The selected set matches seed 42. Headers are `id,secret`, `id`, and `id,secret`, respectively. The hashes match the historical fixture checks above.
- The Compose configuration, schema and initialization files, experiment scripts, procedure and measurement plan were inspected. The init directory installs `pageinspect`; it does not create the experiment table. `experiments/prepare_dataset.sql` creates `public.secrets(id integer NOT NULL, secret text NOT NULL)` with `autovacuum_enabled=false`, without a primary key or unique constraint, and loads the existing fixture. This definition agrees with the parser and experiment scripts. The absent table is therefore an expected pre-preparation state. The old `docs/environment.txt` is not a current live observation.

### Readiness and remaining work

No infrastructure blocker was observed for starting E1. Next, use the existing preparation script in this dedicated database, verify the created table, its 1,000 rows and table settings, confirm a single unsegmented relation and no concurrent access, record current parser/script/fixture/prediction hashes and preserve prior artifacts. Then acquire the baseline snapshot and compare parser output to the original dataset as E1. These preparation and measurement steps were not run during Task 6B.

E2 depends on a successful E1, preserved ground truth, and a controlled deletion followed immediately by the post-deletion snapshot before verification queries; the procedure requires a quiescent table because checkpoint and copy are not atomic. Five independent trials per condition remain planned, not automated; later VACUUM comparisons require Defender coordination. Parser classification is a header-based heuristic and does not establish physical erasure. No snapshots, deletions, recovery measurements, or PostgreSQL setting changes were performed in this validation.

## Task 6B: E1 baseline validation, 2026-12-03

**E1 status: PASSED** for this single synthetic baseline. This section supersedes the earlier readiness statements only for E1; the earlier infrastructure and blocked-attempt history is retained. E2 was not run, and H1 is not evaluated.

### Infrastructure recheck and dataset preparation

`docker inspect t1-postgres` with a format showing the name, image, health, Compose labels and port confirmed the healthy `postgres:16` service belongs to this project's `adm-project` Compose configuration and maps `127.0.0.1:5433` to 5432. Read-only `docker exec t1-postgres psql -X -U t1 -d carving -v ON_ERROR_STOP=1 -c ...` catalog and activity queries immediately before preparation confirmed database `carving`, PostgreSQL 16.16, block size 8192, global autovacuum off, segment size 1 GB, no public tables or other relation named `secrets`, and no other client backends. The snapshot-copy process requires continued quiescence; this was a point-in-time check.

The existing `experiments/prepare_dataset.sql` was run with `psql -X -h 127.0.0.1 -p 5433 -U t1 -d carving -v ON_ERROR_STOP=1 -f experiments/prepare_dataset.sql`, with its password supplied through the environment from the existing connection configuration. An initial attempt without a password failed before connecting; the configured-credential retry succeeded: `CREATE TABLE`, `COPY 1000`, and `COMMIT`. The table has exactly `id integer NOT NULL` and `secret text NOT NULL`, no defaults or additional constraints, and `autovacuum_enabled=false`. It contains 1,000 rows and 1,000 distinct IDs. A read-only Python `csv.DictReader`/`collections.Counter` comparison against `SELECT id, secret FROM public.secrets` found 1,000 fixture and 1,000 SQL records, zero missing and zero unexpected, with exact multiset equality. The heap was 57,344 bytes (7 pages), below the 1 GB segment size; `public.secrets` was the only relation named `secrets`, and no other client backend was visible before snapshot acquisition.

### E1 methodology and observations

The Builder's existing workflow was run from the repository root:

```sh
python3 -m database.snapshot e1_baseline
python3 -m src.parser snapshots/e1_baseline.heap --csv results/e1_baseline_parser.csv
```

The snapshot tool performed its documented checkpoint and copied the relation. It recorded 7 pages, 57,344 bytes, source `base/16384/16430`, relfilenode 16430, and local timestamp `2026-12-03T21:15:16`. The parser received only the copied heap; a separate read-only Python CSV comparison then compared its output with the original fixture using pair multisets. Accuracy is the number of unique expected ID/secret pairs correctly represented divided by the 1,000 expected records.

| E1 measure | Observed |
| --- | ---: |
| Expected records | 1,000 |
| Parser line pointers / output rows | 1,000 |
| Correct unique ID/secret pairs | 1,000 |
| Missing expected pairs | 0 |
| Incorrect or extra pairs | 0 |
| Duplicate pairs | 0 |
| Unexpected deleted classifications | 0 |
| Other non-live classifications | 0 |
| Parser errors | 0 |
| Baseline validation accuracy | 100.00% |

All 1,000 rows were classified live. This is parser validation on undeleted records, not deleted-record recovery. The parser supports this limited two-column schema and short inline text; it does not handle TOAST, compression, free-space carving, or arbitrary schemas. Its deleted status is a header-based heuristic rather than a complete transaction visibility check. One baseline does not establish performance for other data or conditions.

### Evidence and readiness for E2

The genuine baseline evidence is `snapshots/e1_baseline.heap`, `snapshots/e1_baseline.json`, and `results/e1_baseline_parser.csv`. SHA-256: heap `18db30640a06dbb39d2f6e426c06d62bbf64b607d0d68886fbaeeb42f996ed08`; metadata `7c03dc2c7af3ed5a5326fe6934edf5ec8a83c3da78853494102d4d0be77eacc1`; parser CSV `ee08cb9acf502e88af07a0d12c358b4f362c311d99b0f45765438501a0bdb0eb`. The original fixture and parser hashes match those recorded above; the preparation script SHA-256 is `3143b59ffed30f127f4504a8bab79c955b9ef0f1579dea69a869c4fdaf79ef90` and snapshot script SHA-256 is `69352edd2067750900780bfcf520c3e6bfa474a767a5f81f61f416765ac84573`. The pre-existing `docs/environment.txt` was not overwritten.

E1 passes and the project is ready to proceed to E2 under the documented controlled procedure, subject to rechecking that the same 1,000-row table remains intact and the lab stays quiescent. For E2, preserve database-derived ground truth, execute the existing deletion script, and capture the post-deletion snapshot immediately after commit and before verification queries. Checkpoint and copy are not atomic with concurrent writes. No deletion, VACUUM, E2 measurement, or recovery-results CSV update occurred in E1.
