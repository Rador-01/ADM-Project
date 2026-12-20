# ADM Project T1: PostgreSQL Page Carving

PostgreSQL can leave deleted row contents in heap pages after a committed `DELETE`. This project parses copied heap files to measure recovery of synthetic records and evaluates standard `VACUUM` as a defense.

Team: Houda Toudali, Aya Benjelloun and Riad Benbrahim. The project builds on Wagner, Rasin and Grier, “Database forensic analysis through internal structure carving” (DFRWS 2015), [doi:10.1016/j.diin.2015.05.013](https://doi.org/10.1016/j.diin.2015.05.013).

## Threat model and scope

The attacker has a read-only copy of the table's raw heap file and knows its schema, but does not know the deleted values or need database access during recovery. The parser follows line pointers and scans uncovered page regions for residual tuples. An independent evaluator compares complete `(id, secret)` pairs against ground truth. Experiments use local PostgreSQL 16 and synthetic data, with autovacuum disabled. WAL, backups, indexes, memory and storage-level remnants are outside the evaluation.

## Repository

- `database/`: schema, synthetic data generator, connection settings and heap snapshots.
- `src/parser/`: heap parser; `src/defense/`: defense summary and plot tools.
- `experiments/`: trial runner, evaluator, audit, plotting scripts and fixtures.
- `tests/` and `samples/`: offline tests and fixed heap samples.
- `results/`: committed measurements, including the [J3 audit](results/j3_audit/) and [E6 VACUUM results](results/e6/).
- `docs/` and `predictions/`: methodology, reports and predictions.
- [Paper](paper.pdf) and [presentation](presentation_adm.pdf).

## Installation

Use Linux or Windows with WSL 2. On Windows, run these commands in a WSL Linux shell and enable Docker Desktop's WSL integration. Install Python 3 with `venv` and `pip`, and Docker with the Compose plugin. Python 3.12 was used for the project. From the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The requirements include psycopg with its binary package for database access, and matplotlib and numpy for figures. Offline tests and plotting do not require a running database. The live demonstration requires Docker and an available PostgreSQL 16 image.

## Live attack and defense demonstration

Run only in a disposable local lab. The following starts the Compose database on `127.0.0.1:5433` with lab credentials, creates 1,000 synthetic rows, deletes 100, and captures and parses snapshots before and after `VACUUM`. **The generator drops and recreates `secrets`**, and snapshot names overwrite existing files. Do not run this against data you need to preserve.

```sh
docker compose up -d --wait
python -m database.generate --rows 1000 --seed 42
docker compose exec postgres psql -U t1 -d carving -v ON_ERROR_STOP=1 -c 'DELETE FROM secrets WHERE id % 10 = 0;'
python -m database.snapshot after_delete
python -m src.parser snapshots/after_delete.heap --rows deleted --csv snapshots/after_delete.csv
docker compose exec postgres psql -U t1 -d carving -v ON_ERROR_STOP=1 -c 'VACUUM secrets;'
python -m database.snapshot after_vacuum
python -m src.parser snapshots/after_vacuum.heap --rows deleted --csv snapshots/after_vacuum.csv
```

Do not query the table between deletion and the second snapshot: a table scan can prune pages and change recovery. The parser reads the copied files without SQL. `--rows` filters displayed records; `--csv` exports all records, including residual and diagnostic candidates. Standard VACUUM reclaims obsolete tuple space but is not secure erasure. See [defense methodology](docs/defense.md) and [experiment procedures](experiments/README.md) for paired measurements and evaluation.

## Reproduce figures from committed results

These commands read the committed summary and per-trial CSVs and write figures to `/tmp`; they do not run database experiments. The J3 plotter refuses to overwrite existing output figures, so use a fresh output directory on each run.

```sh
python -m experiments.plot_j3_results --audit results/j3_audit --out /tmp/adm-j3-figures
python -m src.defense.plot --summary results/e6/summary.csv --out /tmp/adm-vacuum.pdf
```

The first command produces the E2 immediate, E4 idle, E5 workload and pointer versus residual plots in PDF and PNG. The second produces the E6 paired VACUUM figure. Repeating the full offline audit requires the separately retained original evidence archive; see the [audit instructions](results/j3_audit/README.md).

## Experimental findings

Each condition has five trials, with 100 selected deletions per trial. Rates below are median combined exact-pair recovery, with observed minimum and maximum. Combined recovery includes pointer matches and additional residual matches; false positives are complete deleted claims outside the selected ground truth.

| Condition | Combined recovery | False positives per trial |
| --- | ---: | ---: |
| E2 immediate | 100% (100–100%) | 0 |
| E4 idle 0, 1, 5 or 10 minutes | 100% (100–100%) each | 0 |
| E5 100 or 500 inserts | 100% (100–100%) each | 0 |
| E5 100 updates | 5% (3–7%) | 100 |
| E5 500 updates | 0% (0–0%) | 500 |
| E6 before / after VACUUM | 100% / 12% (8–17% after) | 0 |

In the update trials, all reported false positives matched old versions of updated rows. In E6, after-VACUUM pointer recovery was 0% while residual recovery accounted for the remaining combined matches; median runner-measured VACUUM time was 85.2 ms. These are small, controlled experiments, not guarantees for other databases. Two E4 trials have recorded clock anomalies; see the [J3 results and limitations](docs/attacker/j3_results.md).

## Automated tests

```sh
python -m unittest -v
```

The suite uses fixed samples, synthetic records and mocks; it does not run database experiments. An optional `python -m tests.check_pageinspect snapshots/after_delete.heap` compares a snapshot with the current live table and requires the running database. Run it immediately after its matching snapshot, before changing the table.

## Technical limitations

The parser targets the project's two-column `integer, text` schema with non-null, short, uncompressed values; it does not support TOAST or arbitrary schemas. Residual carving requires a sufficiently intact tuple header, and missing candidates do not prove physical erasure. The header-based deleted label is not a full transaction visibility check and can also identify old update versions, locks or rolled-back deletes. Snapshots use `CHECKPOINT` followed by a file copy, not an atomic snapshot; keep the table quiescent and use an unsegmented relation with 8 KB pages. Results depend on the tested PostgreSQL version, configuration, workload and scoring policy.
