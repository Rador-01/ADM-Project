"""Prepare synthetic fixtures for the T1 baseline experiment."""
import csv
import random
import secrets
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TOTAL_ROWS = 1000
DELETED_ROWS = 100
SELECTION_SEED = 42


def write_csv(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(columns)
        writer.writerows(rows)


def main():
    FIXTURES.mkdir(exist_ok=True)
    paths = [FIXTURES / name for name in
             ("dataset.csv", "deleted_ids.csv", "ground_truth.csv")]
    if any(path.exists() for path in paths):
        raise SystemExit("Fixtures already exist. Keep them, or move all three files before generating a new trial.")

    # Random values cannot be reconstructed from the record ID or selection seed.
    rows = []
    used = set()
    for record_id in range(1, TOTAL_ROWS + 1):
        secret = "LAB_" + secrets.token_hex(6)
        while secret in used:
            secret = "LAB_" + secrets.token_hex(6)
        used.add(secret)
        rows.append((record_id, secret))

    rng = random.Random(SELECTION_SEED)
    deleted_ids = set(rng.sample(range(1, TOTAL_ROWS + 1), DELETED_ROWS))
    ground_truth = [row for row in rows if row[0] in deleted_ids]

    write_csv(paths[0], ["id", "secret"], rows)
    write_csv(paths[1], ["id"], [(i,) for i in sorted(deleted_ids)])
    write_csv(paths[2], ["id", "secret"], ground_truth)
    print(f"Created {TOTAL_ROWS} records and {DELETED_ROWS} selected deletions (selection seed {SELECTION_SEED}).")


if __name__ == "__main__":
    main()
