"""Score decoded synthetic records. This is an evaluator, not a heap parser."""
import argparse
import csv
from pathlib import Path

RESULT_COLUMNS = ["trial", "condition", "mode", "total_rows", "deleted_rows",
                  "recovered_rows", "false_positives", "recovery_rate"]


def read_records(path):
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if not {"id", "secret"}.issubset(reader.fieldnames or []):
            raise ValueError(f"{path}: expected CSV columns id,secret")
        records = []
        for line, row in enumerate(reader, start=2):
            try:
                if row["secret"] is None or row["secret"] == "" or None in row:
                    raise ValueError("missing or extra fields")
                records.append((int(row["id"]), row["secret"]))
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{path}: invalid record on line {line}") from exc
        return records


def evaluate(ground_truth, recovered, mode):
    expected = set(ground_truth)
    if not expected or len({record[0] for record in ground_truth}) != len(ground_truth):
        raise ValueError("Ground truth must contain nonempty records with distinct IDs")
    candidates = set(recovered)
    correct = len(expected & candidates)
    # Only count false positives if the parser explicitly claims these are deleted rows.
    false_positives = len(candidates - expected) if mode == "claimed-deleted" else None
    return {
        "deleted_rows": len(expected),
        "recovered_rows": correct,
        "false_positives": false_positives,
        "recovery_rate": 100 * correct / len(expected),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recovered", type=Path, help="CSV exported by the Builder's parser")
    parser.add_argument("--ground-truth", type=Path, required=True)
    parser.add_argument("--mode", required=True, choices=["all", "claimed-deleted"],
                        help="all decoded rows, or only rows claimed to be deleted")
    parser.add_argument("--results", type=Path, help="optional CSV for recording a real trial")
    parser.add_argument("--trial", help="trial identifier")
    parser.add_argument("--condition", help="experiment condition")
    args = parser.parse_args()
    if args.results and not (args.trial and args.condition):
        parser.error("--results requires --trial and --condition")
    try:
        result = evaluate(read_records(args.ground_truth), read_records(args.recovered), args.mode)
        print(f"Deleted rows: {result['deleted_rows']}")
        print(f"Correctly recovered: {result['recovered_rows']}")
        fp = result["false_positives"]
        print(f"False positives: {fp if fp is not None else 'not measured (all decoded rows)'}")
        print(f"Recovery rate: {result['recovery_rate']:.2f}%")
        if args.results:
            if args.results.resolve() in (args.recovered.resolve(), args.ground_truth.resolve()):
                raise ValueError("Results must be a separate file")
            has_header = args.results.exists() and args.results.stat().st_size > 0
            if has_header:
                with args.results.open(newline="", encoding="utf-8") as file:
                    if next(csv.reader(file)) != RESULT_COLUMNS:
                        raise ValueError("Unexpected results CSV header")
            with args.results.open("a", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=RESULT_COLUMNS)
                if not has_header:
                    writer.writeheader()
                writer.writerow(dict(result, trial=args.trial, condition=args.condition,
                                     mode=args.mode, total_rows=1000))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
