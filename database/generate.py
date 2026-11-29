import argparse
import csv
import random
import string
from pathlib import Path

from database.db import connect

ROOT = Path(__file__).resolve().parent.parent


def make_rows(n, seed):
    rng = random.Random(seed)
    letters = string.ascii_lowercase + string.digits
    rows = []
    for i in range(1, n + 1):
        suffix = "".join(rng.choices(letters, k=6))
        rows.append((i, f"SECRET-{i:06d}-{suffix}"))
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rows = make_rows(args.rows, args.seed)

    with connect() as conn:
        conn.execute((ROOT / "database" / "schema.sql").read_text())
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO secrets (id, secret) VALUES (%s, %s)", rows)
        conn.commit()
        count = conn.execute("SELECT count(*) FROM secrets").fetchone()[0]
        pages = conn.execute("SELECT pg_relation_size('secrets') / current_setting('block_size')::int").fetchone()[0]
        path = conn.execute("SELECT pg_relation_filepath('secrets')").fetchone()[0]

    out = ROOT / "data" / f"dataset_n{args.rows}_s{args.seed}.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "secret"])
        writer.writerows(rows)

    print("rows:", count)
    print("pages:", pages)
    print("heap file:", path)
    print("dataset:", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
