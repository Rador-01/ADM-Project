import tempfile
import unittest
from collections import Counter
from pathlib import Path

from database.generate import make_rows
from src.parser.heap import parse_file

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
TRUTH = dict(make_rows(1000, 42))


class TestParser(unittest.TestCase):
    def test_after_delete(self):
        pages, records = parse_file(SAMPLES / "after_delete.heap")
        deleted = {r["id"] for r in records if r["status"] == "deleted"}
        self.assertEqual(len(records), 1000)
        self.assertEqual(deleted, {i for i in TRUTH if i % 10 == 0})
        for r in records:
            self.assertEqual(r["secret"], TRUTH[r["id"]])

    def test_after_select(self):
        pages, records = parse_file(SAMPLES / "after_select.heap")
        counts = Counter(r["status"] for r in records)
        self.assertEqual(counts["live"], 900)
        self.assertEqual(counts["deleted"] + counts["no data"], 100)

    def test_truncated_file(self):
        with tempfile.NamedTemporaryFile() as f:
            f.write((SAMPLES / "after_delete.heap").read_bytes()[:5000])
            f.flush()
            with self.assertRaises(ValueError):
                parse_file(f.name)


if __name__ == "__main__":
    unittest.main()
