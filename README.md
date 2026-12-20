# T1: Page Carving of PostgreSQL Heap Files

A PostgreSQL `DELETE` can make a row invisible to SQL while its bytes remain in a heap file. This project parses copied heap pages to recover deleted synthetic records and measures how standard VACUUM affects recovery.

Team: Riad Benbrahim (Builder), Houda Toudali (Attacker), and Aya Benjelloun (Defender and Writer).

## Threat model and scope

The attacker has a read-only heap file copy and knows the PostgreSQL version and table schema, but has no database access or ground truth during recovery. The parser follows line pointers and searches uncovered page regions for residual tuples. An independent evaluator compares exact ID and secret pairs with synthetic ground truth. Experiments use a local PostgreSQL 16 Docker laboratory. File acquisition, WAL, backups, indexes, memory and physical disk recovery are outside scope.

## Repository structure

- `database/`: schema, synthetic data generation, environment capture and heap snapshots.
- `src/parser/`: heap parser; `src/defense/`: paired VACUUM summary and plot.
- `experiments/`: trial runner, evaluator, audit and plotting scripts. See [experiment instructions](experiments/README.md).
- `tests/` and `samples/`: offline unit tests and fixed synthetic heap snapshots.
- `predictions/` and `docs/`: hypotheses, methodology and results reports.
- [results/j3_audit/](results/j3_audit/): attacker trial summaries, evidence manifest and figures.
- [results/e6/](results/e6/): paired VACUUM results and figure.
- [paper.pdf](paper.pdf) and [presentation_adm.pdf](presentation_adm.pdf): final paper and presentation.

## Installation

Use Linux or Windows Subsystem for Linux (WSL 2), Python 3.12, Git, and Docker with Compose. On Windows, enable Docker Desktop's WSL integration and run the following in the WSL terminal. On Linux, use a working Docker Engine and Compose plugin. Install the Python virtual-environment package for your distribution if `python3 -m venv` is unavailable.

```bash
git clone https://github.com/Rador-01/ADM-Project.git
cd ADM-Project
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Run the remaining commands from the repository root. Python dependencies are `psycopg[binary]`, `matplotlib` and `numpy`.

## Live attack and defense demonstration

The following runs one new synthetic paired trial in a disposable, network-isolated Docker container. It captures an attack snapshot immediately after deletion and a second snapshot after standard VACUUM, before SQL verification. It records both evaluations and removes only its own container. The first runner command is a dry run; the second performs the experiment. It does not use the persistent Compose database.

```bash
demo_dir=$(mktemp -d)
python -m experiments.run_j3_trials --condition E2 --paired-vacuum \
  --base-seed 42 --repetitions 1 --output-root "$demo_dir"
python -m experiments.run_j3_trials --condition E2 --paired-vacuum \
  --base-seed 42 --repetitions 1 --output-root "$demo_dir" --execute
python -m src.parser "$demo_dir/e2-r01-s42/after_condition.heap" --rows deleted
python -m src.parser "$demo_dir/e2-r01-s42/after_vacuum.heap" --rows deleted
cat "$demo_dir/e2-r01-s42/evaluation.csv"
cat "$demo_dir/e2-r01-s42/evaluation_after_vacuum.csv"
printf 'Trial evidence: %s\n' "$demo_dir"
```

The trial directory holds the synthetic fixtures, snapshots, metadata, parser output and independent evaluations. For five-trial protocols and failed-attempt handling, see [experiment instructions](experiments/README.md) and [defense methodology](docs/defense.md).

## Reproduce the published figures

These commands use committed summary CSVs and do not connect to PostgreSQL or run experiments. The attack plotting script creates four PDF/PNG figure pairs; the defense script creates the paired VACUUM PDF. `mktemp` avoids overwriting the committed figures.

```bash
figures_dir=$(mktemp -d)
python -m experiments.plot_j3_results --audit results/j3_audit --out "$figures_dir"
python -m src.defense.plot --summary results/e6/summary.csv \
  --out "$figures_dir/figure_vacuum.pdf"
printf 'Figures: %s\n' "$figures_dir"
```

## Verified findings

Each condition below has five synthetic trials, with 1,000 original rows and 100 selected deletions. Recovery is the percentage of exact deleted ID and value pairs explicitly classified as deleted. Combined recovery includes unique pointer and residual matches. Values are medians; ranges and trial evidence are in the linked results.

| Condition | Pointer recovery | Combined recovery |
|---|---:|---:|
| Immediately after DELETE | 100% | 100% |
| Idle 0, 1, 5 or 10 minutes | 100% each | 100% each |
| 100 or 500 inserts | 100% each | 100% each |
| 100 updates | 3% | 5% |
| 500 updates | 0% | 0% |
| After standard VACUUM | 0% | 12% (8% to 17%) |

The paired VACUUM trials had 100% median recovery before VACUUM, an 88% median relative reduction in combined recovery, and an 85.2 ms median command duration including Docker and psql overhead. VACUUM left the heap at nine pages in those trials. Update trials produced deleted claims for old versions of updated records, counted as false positives against the selected deletion ground truth. Two five-minute idle trials have documented clock anomalies. See the [attacker results](docs/attacker/j3_results.md), [J3 audit](results/j3_audit/) and [E6 results](results/e6/).

## Tests

Run all offline unit tests, including parser, evaluator, trial runner and defense tests:

```bash
python -m unittest discover -v
```

The optional pageinspect comparison requires a running PostgreSQL laboratory and a snapshot of the current table state:

```bash
python -m tests.check_pageinspect snapshots/after_delete.heap
```

## Technical limitations

The parser supports the project's two-column integer and short text schema, 8 KB pages, and inline values. It does not support arbitrary schemas, NULL values, TOAST pointers or compressed values. Residual carving requires enough tuple header and value bytes to survive; unknown, partial and duplicate candidates are not counted as confirmed deleted recoveries. Deleted status is a header-based heuristic, not a complete transaction visibility check. CHECKPOINT and file copying are not atomic under concurrent writes. VACUUM reclaims space but does not guarantee secure erasure, and failed recovery does not prove data was erased.

Seed paper: J. Wagner, A. Rasin and J. Grier, “Database forensic analysis through internal structure carving,” Digital Investigation 14, 2015, doi:10.1016/j.diin.2015.05.013.
