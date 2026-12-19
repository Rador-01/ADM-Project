import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from experiments.evaluate_recovery import evaluate_parser
from src.defense.summarize import reduction, score, summarize_trial
from unittest.mock import patch


class DefenseSummaryTests(unittest.TestCase):
    def test_relative_reduction(self):
        self.assertEqual(reduction(100, 12), 88)
        self.assertEqual(reduction(50, 60), -20)
        self.assertIsNone(reduction(0, 0))

    def test_score_checks_saved_metrics_and_heap_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            truth = [(1, "synthetic")]
            record = dict(method="pointer", status="deleted", lp_flags="normal",
                          id="1", secret="synthetic", error="")
            with (directory / "before_parser.csv").open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(record))
                writer.writeheader()
                writer.writerow(record)
            metrics = evaluate_parser(truth, [record])
            with (directory / "evaluation.csv").open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(metrics))
                writer.writeheader()
                writer.writerow(metrics)
            heap = bytes(8192)
            (directory / "before.heap").write_bytes(heap)
            (directory / "before.json").write_text(json.dumps(
                dict(bytes=len(heap), pages=1, sha256=hashlib.sha256(heap).hexdigest())))
            result, _ = score(directory, "before", "evaluation.csv", truth)
            self.assertEqual(result["combined_recovered"], 1)
            (directory / "before.heap").write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "snapshot mismatch"):
                score(directory, "before", "evaluation.csv", truth)

    def test_reject_unpaired_trial(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "config.json").write_text(json.dumps(dict(condition="E2", paired_vacuum=False)))
            with self.assertRaisesRegex(ValueError, "not a planned paired"):
                summarize_trial(directory)

    def test_valid_paired_metrics_and_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            config = dict(condition="E2", paired_vacuum=True, selected_deletions=100,
                          original_rows=1000, trial_id="test", seed=42, git_head="test")
            (d / "config.json").write_text(json.dumps(config))
            (d / "environment.json").write_text(json.dumps(dict(block_size="8192",
                autovacuum="off", image_id="test", version="test")))
            events = [dict(event="delete_committed", count=100), dict(event="snapshot_started"),
                      dict(event="vacuum_completed", duration_seconds=.025),
                      dict(event="verified_after_snapshot", value="900|0"), dict(event="completed")]
            (d / "execution.json").write_text(json.dumps(dict(events=events)))
            from src.defense.summarize import METRICS
            before = dict.fromkeys(METRICS, 0)
            before.update(pointer_recovered=100, combined_recovered=100,
                          pointer_recovery_rate=100, combined_recovery_rate=100)
            after = dict.fromkeys(METRICS, 0)
            after.update(residual_additional_recovered=12, combined_recovered=12,
                         residual_additional_recovery_rate=12, combined_recovery_rate=12)
            metadata = dict(bytes=8192, pages=1, relfilenode=123)
            with patch("src.defense.summarize.read_records", return_value=[(i, str(i)) for i in range(100)]), \
                 patch("src.defense.summarize.score", side_effect=[(before, metadata), (after, metadata)]):
                row = summarize_trial(d)
            self.assertEqual(row["combined_relative_reduction_pct"], 88)
            self.assertEqual(row["vacuum_wall_ms"], 25)
            self.assertEqual(row["heap_delta_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
