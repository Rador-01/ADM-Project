import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from experiments import run_j3_trials as trials
from experiments.evaluate_recovery import J3_COLUMNS


class TrialTests(unittest.TestCase):
    def test_configs_five_independent_repetitions_and_conditions(self):
        for condition, idle, workload in [("E1", 0, "none"), ("E2", 0, "none"),
                                          ("E4", 10, "none"), ("E5", 0, "update-500")]:
            configs = trials.trial_configs(condition, 42, 5, idle, workload)
            self.assertEqual([c["seed"] for c in configs], [42, 43, 44, 45, 46])
            self.assertEqual(len({c["trial_id"] for c in configs}), 5)
            self.assertTrue(all(c["original_rows"] == 1000 for c in configs))
            self.assertTrue(all(c["selected_deletions"] == (0 if condition == "E1" else 100) for c in configs))
        self.assertEqual(trials.trial_configs("E5", 42, 1, workload="update-500")[0]["updates"], 500)

    def test_invalid_configs_rejected(self):
        for args in [("E3", 0, 1, 0, "none"), ("E2", -1, 1, 0, "none"),
                     ("E2", 1, 6, 0, "none"), ("E2", 1, 1, 1, "none"),
                     ("E4", 1, 1, 2, "none"), ("E5", 1, 1, 0, "none"),
                     ("E2", 1, 1, 0, "insert-100")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                trials.trial_configs(*args)

    def test_reproducible_independent_streams_and_workloads(self):
        e2 = trials.trial_configs("E2", 123, 1)[0]
        e5 = trials.trial_configs("E5", 123, 1, workload="update-500")[0]
        first = trials.fixtures(e2)
        self.assertEqual(first, trials.fixtures(e2))
        self.assertNotEqual(first, trials.fixtures(trials.trial_configs("E2", 124, 1)[0]))
        updated = trials.fixtures(e5)
        self.assertEqual(first["dataset"], updated["dataset"])
        self.assertEqual(first["ground_truth"], updated["ground_truth"])
        self.assertEqual(len(first["dataset"]), 1000)
        self.assertEqual(len(first["ground_truth"]), 100)
        self.assertEqual(len(set(v for _, v in first["dataset"])), 1000)
        self.assertTrue(set(first["ground_truth"]).issubset(first["dataset"]))
        self.assertTrue({i for i, _ in first["ground_truth"]}.isdisjoint(i for i, _ in updated["updates"]))
        inserted = trials.fixtures(trials.trial_configs("E5", 123, 1, workload="insert-100")[0])
        self.assertEqual([i for i, _ in inserted["inserts"]], list(range(1001, 1101)))

    def test_dry_run_does_not_touch_files_or_start_processes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(trials, "command", side_effect=AssertionError), \
             patch.object(trials.subprocess, "run", side_effect=AssertionError), redirect_stdout(io.StringIO()) as out:
            trials.main(["--condition", "E4", "--idle-minutes", "5", "--base-seed", "42", "--output-root", tmp])
            self.assertEqual(list(Path(tmp).iterdir()), [])
            self.assertEqual(out.getvalue().count('"mode": "dry-run"'), 5)
            self.assertIn("snapshot before verification", out.getvalue())

    def test_existing_trial_is_refused_even_in_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "e2-r01-s42"
            existing.mkdir()
            (existing / "evidence").write_text("preserve")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                trials.main(["--condition", "E2", "--base-seed", "42", "--output-root", tmp])
            self.assertEqual((existing / "evidence").read_text(), "preserve")

    def test_result_writing_is_exclusive_and_uses_j3_schema(self):
        cfg = trials.trial_configs("E2", 4, 1)[0]
        row = dict(method="pointer", lp_flags="normal", status="deleted", id="1", secret="synthetic", error="")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            trials.record_evaluation(path, cfg, [row], [(1, "synthetic")])
            target = path / "evaluation.csv"
            contents = target.read_bytes()
            with target.open(newline="") as f:
                reader = csv.DictReader(f)
                self.assertEqual(reader.fieldnames, J3_COLUMNS)
                result = next(reader)
            self.assertEqual((result["combined_recovered"], result["total_rows"]), ("1", "1000"))
            with self.assertRaises(FileExistsError):
                trials.record_evaluation(path, cfg, [row], [(1, "synthetic")])
            self.assertEqual(target.read_bytes(), contents)

    def test_e1_requires_complete_exact_pointer_multiset(self):
        dataset = [(1, "a"), (2, "b")]
        rows = [dict(method="pointer", status="live", error="", id=str(i), secret=s) for i, s in dataset]
        self.assertTrue(trials.check_e1(rows, dataset)["exact_match"])
        with self.assertRaises(RuntimeError):
            trials.check_e1(rows + rows[:1], dataset)
        rows[0]["status"] = "deleted"
        with self.assertRaises(RuntimeError):
            trials.check_e1(rows, dataset)

    def test_mocked_execution_orders_snapshot_before_verification(self):
        for condition, workload, paired in (("E2", "none", False), ("E2", "none", True), ("E5", "update-100", False)):
            cfg = trials.trial_configs(condition, 1, 1, workload=workload)[0]
            cfg["paired_vacuum"] = paired
            calls = []
            def fake_sql(container, statement):
                if statement.startswith("SELECT version"):
                    return "PostgreSQL 16\n8192\n1GB\noff\nUTF8\noff\n"
                if statement.startswith("WITH deleted"):
                    calls.append("delete")
                    return "100\n"
                if statement.startswith("WITH changes"):
                    calls.append("workload")
                    return "100\n"
                if statement.startswith("VACUUM"):
                    calls.append("vacuum")
                    return ""
                if statement.startswith("SELECT count(*)"):
                    calls.append("verify")
                    return "900|0\n"
                return ""
            def fake_command(args, **kwargs):
                if args[:2] == ["docker", "run"]:
                    return "a" * 64
                if args[:2] == ["docker", "inspect"]:
                    return "image-id"
                return "git-or-stopped"
            def fake_snapshot(container, directory, name):
                calls.append(name)
            class Ready:
                returncode = 0
            with self.subTest(condition=condition, paired=paired), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(trials, "command", side_effect=fake_command), \
                 patch.object(trials, "sql", side_effect=fake_sql), \
                 patch.object(trials, "snapshot", side_effect=fake_snapshot), \
                 patch.object(trials, "parse_snapshot", return_value=[]), \
                 patch.object(trials, "wait_for_final_server"), \
                 patch.object(trials, "check_e1", return_value={"exact_match": True}), \
                 patch.object(trials, "record_evaluation"), \
                 patch.object(trials.subprocess, "run", return_value=Ready()):
                trials.execute_trial(cfg, Path(tmp), "postgres:16")
                self.assertEqual(calls, ["before_delete", "delete"] +
                                 (["workload"] if condition == "E5" else []) +
                                 ["after_condition"] + (["vacuum", "after_vacuum"] if paired else []) + ["verify"])
                log = json.loads((Path(tmp) / cfg["trial_id"] / "execution.json").read_text())
                self.assertEqual(log["events"][-1]["event"], "completed")

    def test_final_server_readiness_requires_tcp_and_authenticated_database(self):
        class Reply:
            def __init__(self, code, stdout="", stderr=""):
                self.returncode, self.stdout, self.stderr = code, stdout, stderr
        # A socket-only temporary server fails the TCP probe; a later TCP listener
        # must still pass an authenticated query before the runner continues.
        responses = [Reply(1, "no response"), Reply(0), Reply(1, stderr="shutting down"),
                     Reply(0), Reply(0, "carving\n")]
        with patch.object(trials.subprocess, "run", side_effect=responses) as run, \
             patch.object(trials.time, "sleep"):
            trials.wait_for_final_server("abc", timeout=5)
        self.assertEqual(run.call_count, 5)
        for call in run.call_args_list:
            args = call.args[0]
            self.assertIn("127.0.0.1", args)
        self.assertIn("SELECT current_database();", run.call_args_list[-1].args[0])

    def test_readiness_timeout_never_accepts_temporary_server(self):
        class Reply:
            returncode, stdout, stderr = 1, "no response", ""
        with patch.object(trials.subprocess, "run", return_value=Reply()), \
             patch.object(trials.time, "sleep"), \
             patch.object(trials.time, "monotonic", side_effect=[0, 0, 0, 61]):
            with self.assertRaisesRegex(RuntimeError, "final PostgreSQL server not ready"):
                trials.wait_for_final_server("abc", timeout=60)

    def test_failed_startup_saves_logs_before_removing_own_container(self):
        cfg = trials.trial_configs("E4", 42, 1, idle_minutes=5)[0]
        container = "a" * 64
        calls = []
        def fake_command(args, **kwargs):
            if args[:2] == ["docker", "run"]:
                calls.append("start")
                self.assertNotIn("--rm", args)
                return container
            if args[:2] == ["docker", "rm"]:
                calls.append("remove")
                self.assertEqual(args[-1], container)
            return "git"
        def logs(cid, directory):
            self.assertEqual(cid, container)
            calls.append("logs")
            (directory / "container.log").write_text("startup failure")
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(trials, "command", side_effect=fake_command), \
             patch.object(trials, "wait_for_final_server", side_effect=RuntimeError("not ready")), \
             patch.object(trials, "save_container_logs", side_effect=logs):
            with self.assertRaisesRegex(RuntimeError, "not ready"):
                trials.execute_trial(cfg, Path(tmp), "postgres:16")
            directory = Path(tmp) / cfg["trial_id"]
            self.assertEqual((directory / "container.log").read_text(), "startup failure")
            events = json.loads((directory / "execution.json").read_text())["events"]
            self.assertEqual(events[-1]["event"], "failed")
            self.assertFalse((directory / "evaluation.csv").exists())
            self.assertEqual(calls, ["start", "logs", "remove"])

    def test_log_capture_failure_retains_container_and_original_error(self):
        cfg = trials.trial_configs("E2", 42, 1)[0]
        calls = []
        def fake_command(args, **kwargs):
            if args[:2] == ["docker", "run"]:
                return "a" * 64
            if args[:2] == ["docker", "rm"]:
                calls.append("removed")
            return "git"
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(trials, "command", side_effect=fake_command), \
             patch.object(trials, "wait_for_final_server", side_effect=RuntimeError("startup error")), \
             patch.object(trials, "save_container_logs", side_effect=OSError("log error")):
            with self.assertRaisesRegex(RuntimeError, "startup error"):
                trials.execute_trial(cfg, Path(tmp), "postgres:16")
            events = json.loads((Path(tmp) / cfg["trial_id"] / "execution.json").read_text())["events"]
            self.assertEqual([event["event"] for event in events], ["failed", "container_logs_failed"])
            self.assertEqual(calls, [])
            self.assertEqual(events[-1]["action"], "container retained for manual log retrieval")

    def test_container_logs_save_both_streams_even_if_stopped(self):
        class Reply:
            stdout, stderr, returncode = "stdout\n", "stderr\n", 0
        with tempfile.TemporaryDirectory() as tmp, patch.object(trials.subprocess, "run", return_value=Reply()) as run:
            trials.save_container_logs("abc", Path(tmp))
            self.assertEqual((Path(tmp) / "container.log").read_text(), "stdout\nstderr\n")
            self.assertEqual(run.call_args.args[0], ["docker", "logs", "--timestamps", "abc"])
            with self.assertRaises(FileExistsError):
                trials.save_container_logs("abc", Path(tmp))

    def test_resume_preserves_original_trial_ids_and_seeds(self):
        configs = trials.trial_configs("E4", 42, 3, 5, start_repetition=3)
        self.assertEqual([(c["trial_id"], c["seed"]) for c in configs],
                         [("e4-idle5-r03-s44", 44), ("e4-idle5-r04-s45", 45), ("e4-idle5-r05-s46", 46)])
        configs[0]["attempt"] = "retry-01"
        self.assertEqual(trials.trial_directory_name(configs[0]), "e4-idle5-r03-s44--retry-01")
        self.assertEqual(configs[0]["trial_id"], "e4-idle5-r03-s44")
        with self.assertRaises(ValueError):
            trials.trial_configs("E4", 42, 4, 5, start_repetition=3)
        configs[0]["attempt"] = "../bad"
        with self.assertRaises(ValueError):
            trials.trial_directory_name(configs[0])

    def test_existing_directory_never_starts_container(self):
        cfg = trials.trial_configs("E2", 1, 1)[0]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / cfg["trial_id"]).mkdir()
            with patch.object(trials, "command", side_effect=AssertionError), self.assertRaises(FileExistsError):
                trials.execute_trial(cfg, Path(tmp), "postgres:16")


if __name__ == "__main__":
    unittest.main()
