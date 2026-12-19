"""Score synthetic records against independent ground truth; never parse a heap here."""
import argparse
import csv
from pathlib import Path

RESULT_COLUMNS = ["trial", "condition", "mode", "total_rows", "deleted_rows",
                  "recovered_rows", "false_positives", "recovery_rate"]
J3_COLUMNS = [
    "trial", "condition", "mode", "total_rows", "deleted_rows",
    "pointer_recovered", "residual_additional_recovered", "combined_recovered",
    "pointer_recovery_rate", "residual_additional_recovery_rate", "combined_recovery_rate",
    "false_positives", "pointer_false_positives", "residual_false_positives",
    "unknown_candidates", "unknown_exact_matches", "unknown_additional_exact_matches",
    "partial_entries", "incomplete_entries", "duplicate_entries", "metadata_entries",
    "live_entries", "unsupported_entries",
]
HISTORICAL_RESULTS = Path(__file__).resolve().parent.parent / "results" / "recovery_results.csv"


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


def validate_truth(ground_truth):
    expected = set(ground_truth)
    if not expected or len({record[0] for record in ground_truth}) != len(ground_truth):
        raise ValueError("Ground truth must contain nonempty records with distinct IDs")
    return expected


def evaluate(ground_truth, recovered, mode):
    """Keep the J2 simple CSV modes available."""
    expected = validate_truth(ground_truth)
    candidates = set(recovered)
    correct = len(expected & candidates)
    false_positives = len(candidates - expected) if mode == "claimed-deleted" else None
    return {"deleted_rows": len(expected), "recovered_rows": correct,
            "false_positives": false_positives, "recovery_rate": 100 * correct / len(expected)}


def read_parser_records(path):
    """Read parser CSV; older J2 CSVs without a method column are pointer-only."""
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        required = {"id", "secret", "status", "lp_flags", "error"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"{path}: expected parser columns {sorted(required)}")
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError(f"{path}: duplicate CSV columns")
        records = []
        for line, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{path}: malformed CSV on line {line}")
            if "method" not in row:
                row["method"] = "pointer"
            records.append(row)
        return records


def evaluate_parser(ground_truth, rows):
    """Score complete deleted claims; keep uncertain candidates and diagnostics separate."""
    expected = validate_truth(ground_truth)
    claims = {"pointer": set(), "residual": set()}
    unknown = set()
    diagnostics = dict.fromkeys(("partial_entries", "incomplete_entries", "duplicate_entries",
                                 "metadata_entries", "live_entries", "unsupported_entries"), 0)
    for row in rows:
        method, status, flag = row["method"], row["status"], row["lp_flags"]
        if method not in claims:
            diagnostics["unsupported_entries"] += 1
            continue
        if method == "pointer" and flag in ("unused", "redirect", "dead") and not row["id"] and not row["secret"] and not row["error"]:
            diagnostics["metadata_entries"] += 1
            continue
        if (method == "pointer" and flag != "normal") or (method == "residual" and flag != "none"):
            diagnostics["unsupported_entries"] += 1
            continue
        if method == "residual" and status == "partial":
            diagnostics["partial_entries"] += 1
            continue
        if method == "residual" and status == "duplicate":
            diagnostics["duplicate_entries"] += 1
            continue
        if status not in (("live", "deleted") if method == "pointer" else ("deleted", "unknown")):
            # A parser error may leave status empty or a tuple incomplete.
            diagnostics["incomplete_entries" if row["error"] else "unsupported_entries"] += 1
            continue
        try:
            if row["error"] or not row["secret"]:
                raise ValueError("incomplete candidate")
            pair = (int(row["id"]), row["secret"])
        except (ValueError, TypeError):
            diagnostics["incomplete_entries"] += 1
            continue
        if status == "live":
            diagnostics["live_entries"] += 1
        elif status == "unknown":
            unknown.add(pair)
        else:
            claims[method].add(pair)

    pointer = claims["pointer"] & expected
    residual = claims["residual"] & expected
    additional = residual - pointer
    combined = pointer | residual
    incorrect_pointer = claims["pointer"] - expected
    incorrect_residual = claims["residual"] - expected
    unknown_matches = unknown & expected
    total = len(expected)
    return {
        "deleted_rows": total,
        "pointer_recovered": len(pointer),
        "residual_additional_recovered": len(additional),
        "combined_recovered": len(combined),
        "pointer_recovery_rate": 100 * len(pointer) / total,
        "residual_additional_recovery_rate": 100 * len(additional) / total,
        "combined_recovery_rate": 100 * len(combined) / total,
        "false_positives": len(incorrect_pointer | incorrect_residual),
        "pointer_false_positives": len(incorrect_pointer),
        "residual_false_positives": len(incorrect_residual),
        "unknown_candidates": len(unknown),
        "unknown_exact_matches": len(unknown_matches),
        "unknown_additional_exact_matches": len(unknown_matches - combined),
        **diagnostics,
    }


def write_result(path, columns, row, protected):
    if path.resolve() in {p.resolve() for p in protected}:
        raise ValueError("Results must be a separate file")
    has_header = path.exists() and path.stat().st_size > 0
    if has_header:
        with path.open(newline="", encoding="utf-8-sig") as file:
            if next(csv.reader(file)) != columns:
                raise ValueError("Unexpected results CSV header")
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        if not has_header:
            writer.writeheader()
        writer.writerow(row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recovered", type=Path, help="parser CSV, or simple id,secret CSV")
    parser.add_argument("--ground-truth", type=Path, required=True)
    parser.add_argument("--mode", required=True, choices=["all", "claimed-deleted", "parser"])
    parser.add_argument("--results", type=Path, help="optional CSV for recording a real trial")
    parser.add_argument("--trial", help="trial identifier")
    parser.add_argument("--condition", help="experiment condition")
    parser.add_argument("--total-rows", type=int, help="dataset size; omitted means unknown")
    args = parser.parse_args()
    if args.results and not (args.trial and args.condition):
        parser.error("--results requires --trial and --condition")
    try:
        truth = read_records(args.ground_truth)
        validate_truth(truth)
        if args.total_rows is not None and args.total_rows < len(truth):
            raise ValueError("Total rows cannot be smaller than the number of deleted rows")
        if args.mode == "parser":
            result = evaluate_parser(truth, read_parser_records(args.recovered))
            columns = J3_COLUMNS
            print("Provisional J3 policy: deleted classifications are parser claims; unknowns are separate.")
        else:
            result = evaluate(truth, read_records(args.recovered), args.mode)
            columns = RESULT_COLUMNS
        for key, value in result.items():
            print(f"{key}: {value if value is not None else 'not measured'}")
        if args.results:
            protected = [args.recovered, args.ground_truth]
            if args.mode == "parser":
                protected.append(HISTORICAL_RESULTS)
            write_result(args.results, columns,
                         dict(result, trial=args.trial, condition=args.condition, mode=args.mode,
                              total_rows=args.total_rows), protected)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
