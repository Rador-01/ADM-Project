import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from experiments.evaluate_recovery import J3_COLUMNS, evaluate, evaluate_parser, read_parser_records

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ["id", "secret", "status", "lp_flags", "error", "method"]


def row(identifier, secret, status, method="pointer", error="", flag=None):
    return dict(id=str(identifier), secret=secret, status=status, method=method,
                lp_flags=flag or ("normal" if method == "pointer" else "none"), error=error)


class EvaluatorTests(unittest.TestCase):
    def test_methods_claims_and_unknowns_are_unique(self):
        truth = [(1, "one"), (2, "two"), (3, "three"), (4, "four")]
        rows = [row(1, "one", "deleted"), row(1, "one", "deleted"),
                row(1, "one", "deleted", "residual"),
                row(2, "two", "deleted", "residual"), row(2, "wrong", "deleted"),
                row(2, "wrong", "deleted", "residual"), row(9, "wrong", "deleted", "residual"),
                row(3, "three", "unknown", "residual"), row(3, "three", "unknown", "residual"),
                row(1, "one", "unknown", "residual"), row(9, "other", "unknown", "residual"),
                row(4, "four", "live")]
        result = evaluate_parser(truth, rows)
        self.assertEqual((result["pointer_recovered"], result["residual_additional_recovered"],
                          result["combined_recovered"]), (1, 1, 2))
        self.assertEqual((result["pointer_recovery_rate"], result["combined_recovery_rate"]), (25, 50))
        self.assertEqual((result["false_positives"], result["pointer_false_positives"],
                          result["residual_false_positives"]), (2, 1, 2))
        self.assertEqual((result["unknown_candidates"], result["unknown_exact_matches"],
                          result["unknown_additional_exact_matches"]), (3, 2, 1))
        self.assertEqual(result["live_entries"], 1)

    def test_diagnostics_exclude_partial_duplicates_and_incomplete(self):
        rows = [row(1, "", "partial", "residual", "bad text"),
                row(1, "one", "duplicate", "residual"),
                row(1, "", "deleted"), row("bad", "one", "deleted", "residual"),
                row("", "", "no data", flag="dead"),
                row("", "", "", error="invalid pointer"),
                row(1, "one", "unexpected", "residual")]
        result = evaluate_parser([(1, "one")], rows)
        self.assertEqual(result["combined_recovered"], 0)
        self.assertEqual([result[k] for k in ("partial_entries", "duplicate_entries", "incomplete_entries",
                                               "metadata_entries", "unsupported_entries")], [1, 1, 3, 1, 1])

    def test_invalid_ground_truth_and_legacy_modes(self):
        for truth in ([], [(1, "one"), (1, "other")], [(1, "one"), (1, "one")]):
            with self.subTest(truth=truth), self.assertRaises(ValueError):
                evaluate_parser(truth, [])
        self.assertIsNone(evaluate([(1, "one")], [(2, "two")], "all")["false_positives"])
        self.assertEqual(evaluate([(1, "one")], [(2, "two"), (2, "two")], "claimed-deleted")["false_positives"], 1)

    def test_old_parser_csv_without_method(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.csv"
            path.write_text("id,secret,status,lp_flags,error\n1,one,deleted,normal,\n", encoding="utf-8")
            result = evaluate_parser([(1, "one")], read_parser_records(path))
            self.assertEqual(result["pointer_recovered"], 1)

    def test_malformed_parser_csv_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.csv"
            for contents in ("id,secret\n1,one\n", ",".join(FIELDS) + "\n1,one,deleted,normal,,pointer,extra\n",
                             ",".join(FIELDS) + "\n1,one,deleted\n",
                             "id,id,secret,status,lp_flags,error\n"):
                path.write_text(contents, encoding="utf-8")
                with self.subTest(contents=contents), self.assertRaises(ValueError):
                    read_parser_records(path)

    def test_cli_writes_separate_j3_format_and_variable_sizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            truth, candidates, output = tmp / "truth.csv", tmp / "parser.csv", tmp / "j3.csv"
            truth.write_text("id,secret\n1,one\n2,two\n", encoding="utf-8")
            with candidates.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=FIELDS)
                writer.writeheader()
                writer.writerows([row(1, "one", "deleted"), row(2, "two", "deleted", "residual")])
            base = [sys.executable, str(ROOT / "experiments/evaluate_recovery.py"), str(candidates),
                    "--ground-truth", str(truth), "--mode", "parser", "--results", str(output),
                    "--trial", "t", "--condition", "synthetic"]
            subprocess.run(base + ["--total-rows", "7"], check=True, capture_output=True, text=True)
            with output.open(newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                self.assertEqual(reader.fieldnames, J3_COLUMNS)
                result = next(reader)
            self.assertEqual((result["total_rows"], result["deleted_rows"], result["combined_recovered"]), ("7", "2", "2"))
            self.assertNotEqual(subprocess.run(base + ["--total-rows", "1"], capture_output=True).returncode, 0)
            self.assertEqual(len(output.read_text().splitlines()), 2)
            historical = tmp / "old-results.csv"
            historical.write_text("trial,condition,mode,total_rows,deleted_rows,recovered_rows,false_positives,recovery_rate\n", encoding="utf-8")
            before = historical.read_bytes()
            bad = base.copy()
            bad[bad.index(str(output))] = str(historical)
            self.assertNotEqual(subprocess.run(bad, capture_output=True).returncode, 0)
            self.assertEqual(historical.read_bytes(), before)

    def test_existing_heap_sample_through_parser_csv(self):
        from database.generate import make_rows
        from src.parser.__main__ import FIELDS as parser_fields
        from src.parser.heap import parse_file

        truth = [(i, value) for i, value in make_rows(1000, 42) if i % 10 == 0]
        _, records = parse_file(ROOT / "samples/after_select.heap")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "parser.csv"
            with path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=parser_fields)
                writer.writeheader()
                writer.writerows(records)
            result = evaluate_parser(truth, read_parser_records(path))
        expected = set(truth)
        pointer = {(r["id"], r["secret"]) for r in records
                   if r["method"] == "pointer" and r["status"] == "deleted" and not r["error"]}
        residual = {(r["id"], r["secret"]) for r in records
                    if r["method"] == "residual" and r["status"] == "deleted" and not r["error"]}
        self.assertTrue(residual)
        self.assertEqual(result["pointer_recovered"], len(pointer & expected))
        self.assertEqual(result["residual_additional_recovered"], len((residual & expected) - pointer))
        self.assertEqual(result["combined_recovered"], len((pointer | residual) & expected))
        self.assertEqual(result["false_positives"], len((pointer | residual) - expected))

    def test_cli_rejects_malformed_ground_truth(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            truth, candidates = tmp / "truth.csv", tmp / "candidate.csv"
            truth.write_text("id,secret\nnot-an-id,one\n", encoding="utf-8")
            candidates.write_text("id,secret\n1,one\n", encoding="utf-8")
            cmd = [sys.executable, str(ROOT / "experiments/evaluate_recovery.py"), str(candidates),
                   "--ground-truth", str(truth), "--mode", "all"]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("invalid record", result.stderr)


if __name__ == "__main__":
    unittest.main()
