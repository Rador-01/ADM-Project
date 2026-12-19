# Attacker J3 evidence package

This directory contains an offline audit of the original synthetic trial artifacts. The untouched input is `adm-j3-evidence.zip` (SHA-256 `ff36f60e11e82b6510b63b681e037b2166f9bb5fa07729c5660ded4ac35be933`). The supplied Git bundle has SHA-256 `4697b2687c9501e17f4e000f53c6255aeace06024ac67ae08086f5104f796cd7` and its `attacker-j3` head is `fe87dde7c02ce742eca69618acb069c4779e303e`. Keep the original evidence archive available to teammates or the examiner; it is not duplicated in this overlay. No raw evidence or historical result templates were overwritten.

## Files

- `per_trial.csv`: 45 independently checked formal evaluation records, timings, snapshot hashes, dataset and code verification, and false-positive attribution.
- `summary.csv`: nine conditions, five trials per condition, sums, medians and min–max ranges.
- `attempts.csv`: 48 original attempts including pilots, failed trial, and successful retry; failed attempts have no invented evaluation metrics.
- `pilots.csv`: two pilot outcomes, excluded from formal statistics.
- `anomalies.csv`: the failed startup and the two measured clock discrepancies. Flags are diagnostic (difference >1 s for the idle interval, >2 s for total time); no outcomes were dropped.
- `code_versions.csv`: every recorded file checksum and the corresponding Git verification (exact or CRLF-equivalent).
- `evidence_manifest.csv`: size and SHA-256 for every original extracted file, relative to the `adm-j3-evidence` directory.
- `audit_summary.json`: counts, environment, commit groups and false-positive attribution totals.
- `figures/`: four figures in vector PDF and 300 dpi PNG formats.
- `../../docs/attacker/j3_results.md`: scientific results and limitations.

## Reproduce offline

Use a checkout including commits `0baaaf1` and `fe87dde` and an unmodified Builder parser. Restore the original evidence archive to a directory outside the repository. The audit uses Python standard library plus the existing parser; no PostgreSQL connection or Docker is required. It recalculates the archived seeded fixtures and metric sets, checks Git blobs, re-parses heap snapshots, and requires the expected 45-trial design. It refuses an existing output directory or an output directory inside the evidence.

```bash
python3 -m experiments.audit_j3_evidence \
  --evidence "$HOME/adm-j3-evidence" \
  --out /tmp/adm-j3-audit-recheck
```

Install matplotlib in your analysis virtual environment if needed (this is not a database-runner dependency). Then regenerate figures:

```bash
python3 -m experiments.plot_j3_results \
  --audit /tmp/adm-j3-audit-recheck \
  --out /tmp/adm-j3-audit-recheck/figures
```

Check independently that the regenerated CSVs match this package. PDF/PNG metadata can differ with matplotlib version; the underlying values derive from the CSVs. The working copy used for the audit had matplotlib 3.10.8. Read the report's limitations before using the figures in a paper or defense.
