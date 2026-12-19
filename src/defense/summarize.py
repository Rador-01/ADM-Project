import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import median

from experiments.evaluate_recovery import evaluate_parser, read_parser_records, read_records

METRICS = ("pointer_recovered", "residual_additional_recovered", "combined_recovered",
           "pointer_recovery_rate", "residual_additional_recovery_rate",
           "combined_recovery_rate", "false_positives", "unknown_candidates",
           "unknown_exact_matches", "partial_entries", "duplicate_entries")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def score(directory, snapshot_name, evaluation_name, truth):
    rows = read_parser_records(directory / f"{snapshot_name}_parser.csv")
    result = evaluate_parser(truth, rows)
    with (directory / evaluation_name).open(newline="", encoding="utf-8-sig") as file:
        saved = list(csv.DictReader(file))
    if len(saved) != 1:
        raise ValueError(f"{directory}: expected one evaluation row")
    for key, value in result.items():
        if float(saved[0][key]) != float(value):
            raise ValueError(f"{directory}: inconsistent evaluation field {key}")
    metadata = load(directory / f"{snapshot_name}.json")
    heap = directory / f"{snapshot_name}.heap"
    if (digest(heap) != metadata["sha256"] or heap.stat().st_size != metadata["bytes"]
            or metadata["pages"] * 8192 != metadata["bytes"]):
        raise ValueError(f"{directory}: snapshot mismatch")
    return result, metadata


def reduction(before, after):
    return (before - after) * 100 / before if before else None


def summarize_trial(directory):
    config = load(directory / "config.json")
    if (config["condition"] != "E2" or config["paired_vacuum"] is not True
            or config["selected_deletions"] != 100 or config["original_rows"] != 1000):
        raise ValueError(f"{directory}: not a planned paired E6 trial")
    events = load(directory / "execution.json")["events"]
    names = [event["event"] for event in events]
    ordered = ["delete_committed", "snapshot_started", "vacuum_completed",
               "verified_after_snapshot", "completed"]
    if any(names.count(name) != 1 for name in ordered) or (
            [names.index(name) for name in ordered] != sorted(names.index(name) for name in ordered)):
        raise ValueError(f"{directory}: incomplete or misordered execution")
    if "failed" in names or "cleanup_failed" in names:
        raise ValueError(f"{directory}: failed trial or cleanup")
    if events[names.index("delete_committed")]["count"] != 100 or (
            events[names.index("verified_after_snapshot")]["value"] != "900|0"):
        raise ValueError(f"{directory}: deletion verification mismatch")
    elapsed = float(events[names.index("vacuum_completed")]["duration_seconds"]) * 1000
    if not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError(f"{directory}: invalid duration")
    env = load(directory / "environment.json")
    if env["block_size"] != "8192" or env["autovacuum"] != "off":
        raise ValueError(f"{directory}: unexpected environment")
    truth = read_records(directory / "ground_truth.csv")
    if len(truth) != 100:
        raise ValueError(f"{directory}: unexpected ground truth count")
    before, pre = score(directory, "after_condition", "evaluation.csv", truth)
    after, post = score(directory, "after_vacuum", "evaluation_after_vacuum.csv", truth)
    if pre["relfilenode"] != post["relfilenode"]:
        raise ValueError(f"{directory}: unexpected relation rewrite")
    row = dict(trial=config["trial_id"], seed=config["seed"], git_head=config["git_head"],
               image_id=env["image_id"], postgres_version=env["version"], vacuum_wall_ms=elapsed,
               before_bytes=pre["bytes"], after_bytes=post["bytes"],
               before_pages=pre["pages"], after_pages=post["pages"],
               heap_delta_bytes=post["bytes"] - pre["bytes"])
    for metric in METRICS:
        row[f"before_{metric}"] = before[metric]
        row[f"after_{metric}"] = after[metric]
    for method in ("pointer", "combined"):
        metric = f"{method}_recovery_rate"
        row[f"{method}_relative_reduction_pct"] = reduction(before[metric], after[metric])
    return row


def write_csv(path, rows):
    with path.open("x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or args.out.resolve().is_relative_to(args.evidence.resolve()):
        parser.error("choose a new output directory outside evidence")
    rows, attempts = [], []
    for directory in sorted(args.evidence.iterdir()):
        if not directory.is_dir():
            continue
        try:
            row = summarize_trial(directory)
            rows.append(row)
            attempts.append(dict(attempt=directory.name, status="completed", detail=""))
        except (ValueError, KeyError, OSError, TypeError) as exc:
            attempts.append(dict(attempt=directory.name, status="invalid_or_failed", detail=str(exc)))
    if len(rows) != 5 or sorted(row["seed"] for row in rows) != list(range(42, 47)):
        for attempt in attempts:
            print(attempt)
        parser.error("require exactly five valid trials with seeds 42-46; retain all failed attempts")
    if len({(row["image_id"], row["postgres_version"]) for row in rows}) != 1:
        parser.error("trials used different database images or versions")
    rows.sort(key=lambda row: row["seed"])
    stats = []
    for key in rows[0]:
        if key in ("trial", "seed", "git_head", "image_id", "postgres_version"):
            continue
        values = [row[key] for row in rows if row[key] is not None]
        stats.append(dict(metric=key, n=len(values), median=median(values) if values else None,
                          minimum=min(values) if values else None, maximum=max(values) if values else None))
    args.out.mkdir(parents=True)
    write_csv(args.out / "per_trial.csv", rows)
    write_csv(args.out / "summary.csv", stats)
    write_csv(args.out / "attempts.csv", attempts)
    print(f"Summarized {len(rows)} paired trials; retained {len(attempts)} attempt records.")


if __name__ == "__main__":
    main()
