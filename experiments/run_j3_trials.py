"""Plan or run isolated, synthetic J3 trials. Default is a database-free dry run."""
import argparse
import csv
import hashlib
import io
import json
import random
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from experiments.evaluate_recovery import J3_COLUMNS, evaluate_parser, read_parser_records

STANDARD_ROWS = 1000
STANDARD_DELETIONS = 100
IDLE_MINUTES = (0, 1, 5, 10)
WORKLOADS = {"none": (0, 0), "insert-100": (100, 0), "insert-500": (500, 0),
             "update-100": (0, 100), "update-500": (0, 500)}


def now():
    return datetime.now(timezone.utc).isoformat()


def trial_configs(condition, base_seed, repetitions, idle_minutes=0, workload="none", start_repetition=1):
    if condition not in ("E1", "E2", "E4", "E5"):
        raise ValueError("unsupported condition")
    if base_seed < 0 or repetitions < 1 or start_repetition < 1 or start_repetition + repetitions - 1 > 5:
        raise ValueError("seed must be nonnegative and repetition range must fit within 1 to 5")
    if idle_minutes not in IDLE_MINUTES or (condition != "E4" and idle_minutes != 0):
        raise ValueError("idle minutes are 0, 1, 5 or 10 for E4 only")
    if workload not in WORKLOADS or (condition == "E5") != (workload != "none"):
        raise ValueError("E5 requires a proposed workload; other conditions require none")
    tag = f"{condition.lower()}-idle{idle_minutes}" if condition == "E4" else (
        f"e5-{workload}" if condition == "E5" else condition.lower())
    return [dict(trial_id=f"{tag}-r{i:02d}-s{base_seed+i-1}", condition=condition,
                 repetition=i, seed=base_seed+i-1, original_rows=STANDARD_ROWS,
                 selected_deletions=0 if condition == "E1" else STANDARD_DELETIONS,
                 idle_minutes=idle_minutes, workload=workload,
                 inserts=WORKLOADS[workload][0], updates=WORKLOADS[workload][1])
            for i in range(start_repetition, start_repetition + repetitions)]


def fixtures(config):
    """Deterministic independent streams; values cannot be derived from an ID alone."""
    seed = str(config["seed"])
    def rng(label):
        return random.Random(int.from_bytes(hashlib.sha256(f"{label}:{seed}".encode()).digest(), "big"))
    value_rng, selection_rng, update_rng = rng("values"), rng("deletions"), rng("updates")
    count = config["original_rows"]
    values = set()
    def value(prefix):
        while True:
            v = prefix + f"{value_rng.getrandbits(96):024x}"
            if v not in values:
                values.add(v)
                return v
    dataset = [(i, value("LAB_")) for i in range(1, count + 1)]
    selected = set(selection_rng.sample(range(1, count + 1), config["selected_deletions"]))
    truth = [(i, text) for i, text in dataset if i in selected]
    inserts = [(count + i, value("INS_")) for i in range(1, config["inserts"] + 1)]
    eligible = [i for i in range(1, count + 1) if i not in selected]
    updates = [(i, value("UPD_")) for i in sorted(update_rng.sample(eligible, config["updates"]))]
    return {"dataset": dataset, "ground_truth": truth, "inserts": inserts, "updates": updates}


def write_csv_exclusive(path, columns, rows):
    with path.open("x", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(columns)
        writer.writerows(rows)


def write_json_exclusive(path, value):
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, indent=2, sort_keys=True)
        file.write("\n")


def command(args, *, data=None, binary=False):
    result = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=not binary, check=False, cwd=ROOT)
    if result.returncode:
        error = result.stderr.decode(errors="replace") if binary else result.stderr
        raise RuntimeError(f"command failed ({args[0]}): {error.strip()}")
    return result.stdout


def sql(container, statement):
    return command(["docker", "exec", "-i", container, "psql", "-X", "-qAt",
                    "-v", "ON_ERROR_STOP=1", "-U", "t1", "-d", "carving"], data=statement)



def trial_directory_name(config):
    attempt = config.get("attempt")
    if attempt is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", attempt):
        raise ValueError("attempt must be a short alphanumeric label with optional _ or -")
    return config["trial_id"] + (f"--{attempt}" if attempt else "")


def wait_for_final_server(container, timeout=60):
    """Temporary init server is socket-only; authenticate to final server over loopback TCP."""
    deadline = time.monotonic() + timeout
    last_error = "no connection attempted"
    while time.monotonic() < deadline:
        try:
            probe = subprocess.run(["docker", "exec", container, "pg_isready", "-h", "127.0.0.1",
                                    "-U", "t1", "-d", "carving", "-t", "2"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5)
            if probe.returncode == 0:
                auth = subprocess.run(["docker", "exec", "-e", "PGPASSWORD=t1", container, "psql", "-X",
                                       "-qAt", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-U", "t1",
                                       "-d", "carving", "-c", "SELECT current_database();"],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5)
                if auth.returncode == 0 and auth.stdout.strip() == "carving":
                    return
                last_error = auth.stderr.strip() or "authenticated database probe failed"
            else:
                last_error = probe.stderr.strip() or probe.stdout.strip() or "server not ready"
        except (OSError, subprocess.TimeoutExpired) as exc:
            last_error = str(exc)
        time.sleep(min(1, max(0, deadline - time.monotonic())))
    raise RuntimeError(f"final PostgreSQL server not ready within {timeout}s: {last_error}")


def save_container_logs(container, directory):
    """Capture both streams even for a stopped container, before removing it."""
    result = subprocess.run(["docker", "logs", "--timestamps", container], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, timeout=15, check=False, cwd=ROOT)
    with (directory / "container.log").open("x", encoding="utf-8") as file:
        file.write(result.stdout)
        file.write(result.stderr)
    if result.returncode:
        raise RuntimeError(f"docker logs failed with exit code {result.returncode}")

def hashes():
    files = ["src/parser/heap.py", "src/parser/__main__.py", "experiments/evaluate_recovery.py",
             "experiments/run_j3_trials.py", "predictions/j3_draft.md"]
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in files}


def snapshot(container, directory, name):
    # Catalog lookup and checkpoint do not scan the secrets table.
    info = sql(container, "SELECT pg_relation_filepath('public.secrets'::regclass), "
                          "pg_relation_size('public.secrets'::regclass), "
                          "pg_relation_filenode('public.secrets'::regclass);").strip().split("|")
    if len(info) != 3 or not info[1].isdigit() or int(info[1]) >= 1024**3:
        raise RuntimeError("invalid or segmented relation")
    sql(container, "CHECKPOINT;")
    data = command(["docker", "exec", container, "cat", "/var/lib/postgresql/data/" + info[0]], binary=True)
    if len(data) != int(info[1]) or len(data) % 8192:
        raise RuntimeError("snapshot size differs from catalog or page size")
    with (directory / f"{name}.heap").open("xb") as f:
        f.write(data)
    write_json_exclusive(directory / f"{name}.json", {"time_utc": now(), "source": info[0],
        "relfilenode": int(info[2]), "bytes": len(data), "pages": len(data) // 8192,
        "sha256": hashlib.sha256(data).hexdigest(), "checkpoint_then_copy": True})


def parse_snapshot(directory, name):
    # Output paths belong to a newly created trial directory and must not preexist.
    csv_path = directory / f"{name}_parser.csv"
    if csv_path.exists():
        raise FileExistsError(csv_path)
    output = command([sys.executable, "-m", "src.parser", str(directory / f"{name}.heap"),
                      "--csv", str(csv_path)])
    with (directory / f"{name}_parser.log").open("x", encoding="utf-8") as f:
        f.write(output)
    return read_parser_records(csv_path)


def check_e1(rows, dataset):
    pointer = [r for r in rows if r["method"] == "pointer"]
    decoded = []
    for row in pointer:
        if row["status"] != "live" or row["error"] or not row["secret"]:
            raise RuntimeError("E1 pointer contains non-live, incomplete or erroneous record")
        decoded.append((int(row["id"]), row["secret"]))
    if Counter(decoded) != Counter(dataset):
        raise RuntimeError("E1 parser output differs from dataset")
    return {"expected_rows": len(dataset), "decoded_rows": len(decoded), "exact_match": True}


def record_evaluation(directory, config, rows, truth, filename="evaluation.csv", condition=None):
    result = evaluate_parser(truth, rows)
    result.update(trial=config["trial_id"], condition=condition or config["condition"], mode="parser",
                  total_rows=config["original_rows"])
    write_csv_exclusive(directory / filename, J3_COLUMNS, [[result[c] for c in J3_COLUMNS]])


def execute_trial(config, root, image):
    directory = root / trial_directory_name(config)
    directory.mkdir(parents=False, exist_ok=False)
    started = time.monotonic()
    write_json_exclusive(directory / "config.json", {**config, "image": image, "started_utc": now(),
        "versions_sha256": hashes(), "git_head": command(["git", "rev-parse", "HEAD"]).strip()})
    data = fixtures(config)
    for name, rows in data.items():
        write_csv_exclusive(directory / f"{name}.csv", ["id", "secret"], rows)
    container = None
    events = []
    try:
        container = command(["docker", "run", "-d", "--network", "none", "--tmpfs",
            "/var/lib/postgresql/data:rw,size=128m", "-e", "POSTGRES_USER=t1", "-e",
            "POSTGRES_PASSWORD=t1", "-e", "POSTGRES_DB=carving", image,
            "postgres", "-c", "autovacuum=off"]).strip()
        if not container or any(c not in "0123456789abcdef" for c in container):
            raise RuntimeError("invalid container ID")
        wait_for_final_server(container)
        events.append({"event": "final_server_ready", "time_utc": now(), "probe": "authenticated loopback TCP"})
        settings = sql(container, "SELECT version(); SHOW block_size; SHOW segment_size; SHOW autovacuum; "
                                  "SHOW server_encoding; SHOW data_checksums;").splitlines()
        if len(settings) != 6 or settings[1] != "8192" or settings[3] != "off":
            raise RuntimeError("unexpected database configuration")
        image_id = command(["docker", "inspect", "--format", "{{.Image}}", container]).strip()
        write_json_exclusive(directory / "environment.json", dict(version=settings[0], block_size=settings[1],
            segment_size=settings[2], autovacuum=settings[3], encoding=settings[4], checksums=settings[5],
            image_id=image_id, network="none", data_storage="tmpfs"))
        # All SQL literals below are generated internally from integer IDs and hexadecimal strings.
        values = ",".join(f"({i},'{v}')" for i, v in data["dataset"])
        sql(container, "CREATE TABLE public.secrets (id integer NOT NULL, secret text NOT NULL) "
                       "WITH (autovacuum_enabled=false); INSERT INTO public.secrets VALUES " + values + ";")
        snapshot(container, directory, "before_delete")
        baseline = check_e1(parse_snapshot(directory, "before_delete"), data["dataset"])
        write_json_exclusive(directory / "e1_validation.json", baseline)
        if config["condition"] != "E1":
            ids = ",".join(str(i) for i, _ in data["ground_truth"])
            deleted = sql(container, "WITH deleted AS (DELETE FROM public.secrets WHERE id IN (" + ids + ") "
                          "RETURNING id) SELECT count(*) FROM deleted;").strip()
            if deleted != str(config["selected_deletions"]):
                raise RuntimeError("deletion count mismatch")
            delete_time = time.monotonic()
            events.append({"event": "delete_committed", "time_utc": now(), "count": int(deleted)})
            if config["condition"] == "E4":
                time.sleep(max(0, config["idle_minutes"] * 60 - (time.monotonic() - delete_time)))
            if data["inserts"]:
                values = ",".join(f"({i},'{v}')" for i, v in data["inserts"])
                sql(container, "INSERT INTO public.secrets VALUES " + values + ";")
            if data["updates"]:
                values = ",".join(f"({i},'{v}')" for i, v in data["updates"])
                changed = sql(container, "WITH changes(id, secret) AS (VALUES " + values + "), updated AS "
                    "(UPDATE public.secrets s SET secret = c.secret FROM changes c WHERE s.id = c.id "
                    "RETURNING s.id) SELECT count(*) FROM updated;").strip()
                if changed != str(config["updates"]):
                    raise RuntimeError("update count mismatch")
            events.append({"event": "snapshot_started", "time_utc": now(),
                           "seconds_since_delete_commit": time.monotonic() - delete_time})
            snapshot(container, directory, "after_condition")
            if config.get("paired_vacuum", False):
                vacuum_start = time.monotonic()
                sql(container, "VACUUM public.secrets;")
                events.append({"event": "vacuum_completed", "time_utc": now(),
                               "duration_seconds": time.monotonic() - vacuum_start})
                snapshot(container, directory, "after_vacuum")
            # SQL verification follows all required snapshots. E5 updates intentionally scan the table.
            verification = sql(container, "SELECT count(*), count(*) FILTER (WHERE id IN (" + ids + ")) "
                               "FROM public.secrets;").strip()
            expected_count = config["original_rows"] - config["selected_deletions"] + config["inserts"]
            if verification != f"{expected_count}|0":
                raise RuntimeError("post-snapshot SQL verification failed: " + verification)
            events.append({"event": "verified_after_snapshot", "value": verification, "time_utc": now()})
            record_evaluation(directory, config, parse_snapshot(directory, "after_condition"), data["ground_truth"])
            if config.get("paired_vacuum", False):
                record_evaluation(directory, config, parse_snapshot(directory, "after_vacuum"),
                                  data["ground_truth"], "evaluation_after_vacuum.csv", "after_vacuum")
        events.append({"event": "completed", "time_utc": now()})
    except Exception as exc:
        events.append({"event": "failed", "time_utc": now(), "error": str(exc)})
        raise
    finally:
        if container:
            preserve_container = False
            if any(event["event"] == "failed" for event in events):
                try:
                    save_container_logs(container, directory)
                except Exception as exc:
                    preserve_container = True
                    events.append({"event": "container_logs_failed", "error": str(exc), "container": container,
                                   "action": "container retained for manual log retrieval"})
            if not preserve_container:
                try:
                    command(["docker", "rm", "-f", container])
                except Exception as exc:
                    events.append({"event": "cleanup_failed", "error": str(exc), "container": container})
        write_json_exclusive(directory / "execution.json", {"duration_seconds": time.monotonic() - started,
                                                              "events": events})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--condition", required=True, choices=("E1", "E2", "E4", "E5"))
    p.add_argument("--base-seed", type=int, required=True)
    p.add_argument("--repetitions", type=int, default=5)
    p.add_argument("--start-repetition", type=int, default=1, help="first planned repetition, 1–5")
    p.add_argument("--attempt", help="unique artifact directory suffix for a retry; trial identity stays unchanged")
    p.add_argument("--idle-minutes", type=int, default=0, choices=IDLE_MINUTES)
    p.add_argument("--workload", choices=tuple(WORKLOADS), default="none")
    p.add_argument("--output-root", type=Path, required=True, help="existing directory for new trial directories")
    p.add_argument("--image", default="postgres:16")
    p.add_argument("--paired-vacuum", action="store_true", help="future paired E2 VACUUM snapshot; coordinate with Defender")
    p.add_argument("--execute", action="store_true", help="run the trials; default is dry-run")
    args = p.parse_args(argv)
    try:
        configs = trial_configs(args.condition, args.base_seed, args.repetitions, args.idle_minutes, args.workload, args.start_repetition)
        if args.paired_vacuum and args.condition != "E2":
            raise ValueError("paired VACUUM is only supported with E2")
        for config in configs:
            config["paired_vacuum"] = args.paired_vacuum
            if args.attempt is not None:
                config["attempt"] = args.attempt
            trial_directory_name(config)
        if not args.output_root.is_dir():
            raise ValueError("output root must already exist")
        for config in configs:
            if (args.output_root / trial_directory_name(config)).exists():
                raise FileExistsError(f"trial directory already exists: {trial_directory_name(config)}")
        for config in configs:
            print(json.dumps({**config, "output": str(args.output_root / trial_directory_name(config)),
                              "image": args.image, "mode": "execute" if args.execute else "dry-run"}))
        print("Actions: create trial artifacts; start isolated tmpfs container; load synthetic rows; "
              "snapshot and validate E1; delete if applicable; idle or run workload if applicable; "
              "snapshot before verification; optional paired VACUUM and snapshot; score; remove only the trial container.")
        if args.execute:
            for config in configs:
                execute_trial(config, args.output_root, args.image)
    except (ValueError, OSError, RuntimeError) as exc:
        p.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
