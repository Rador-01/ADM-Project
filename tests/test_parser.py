import tempfile
import unittest
from collections import Counter
from pathlib import Path

from database.generate import make_rows
from src.parser.heap import PAGE_SIZE, parse_file, parse_page

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
TRUTH = dict(make_rows(1000, 42))
DELETED = {i for i in TRUTH if i % 10 == 0}


def by_method(records, method):
    return [r for r in records if r["method"] == method]


class TestParser(unittest.TestCase):
    def test_after_delete(self):
        pages, records = parse_file(SAMPLES / "after_delete.heap")
        records = by_method(records, "pointer")
        deleted = {r["id"] for r in records if r["status"] == "deleted"}
        self.assertEqual(len(records), 1000)
        self.assertEqual(deleted, DELETED)
        for r in records:
            self.assertEqual(r["secret"], TRUTH[r["id"]])

    def test_after_select(self):
        pages, records = parse_file(SAMPLES / "after_select.heap")
        counts = Counter(r["status"] for r in by_method(records, "pointer"))
        self.assertEqual(counts["live"], 900)
        self.assertEqual(counts["deleted"] + counts["no data"], 100)

    def test_truncated_file(self):
        with tempfile.NamedTemporaryFile() as f:
            f.write((SAMPLES / "after_delete.heap").read_bytes()[:5000])
            f.flush()
            with self.assertRaises(ValueError):
                parse_file(f.name)

    def test_residual_after_select(self):
        pages, records = parse_file(SAMPLES / "after_select.heap")
        pointer_ids = {r["id"] for r in by_method(records, "pointer") if r["secret"] is not None}
        residual = [r for r in by_method(records, "residual") if r["status"] == "deleted"]
        self.assertTrue(residual)
        for r in residual:
            self.assertIn(r["id"], DELETED)
            self.assertEqual(r["secret"], TRUTH[r["id"]])
            self.assertNotIn(r["id"], pointer_ids)

    def test_after_vacuum(self):
        pages, records = parse_file(SAMPLES / "after_vacuum.heap")
        counts = Counter(r["status"] for r in by_method(records, "pointer"))
        self.assertEqual(counts["live"], 900)
        self.assertEqual(counts["deleted"], 0)
        self.assertGreater(counts["no data"], 0)
        for r in by_method(records, "residual"):
            if r["secret"] is not None:
                self.assertEqual(r["secret"], TRUTH[r["id"]])

    def test_no_duplicate_recovery(self):
        pages, records = parse_file(SAMPLES / "after_select.heap")
        found = [(r["id"], r["secret"]) for r in records if r["status"] in ("live", "deleted", "unknown")]
        self.assertEqual(len(found), len(set(found)))
        self.assertTrue(any(r["status"] == "duplicate" for r in records))

    def test_malformed_candidate(self):
        pages, records = parse_file(SAMPLES / "after_select.heap")
        target = by_method(records, "residual")[0]
        data = (SAMPLES / "after_select.heap").read_bytes()
        page = bytearray(data[target["page"] * PAGE_SIZE:(target["page"] + 1) * PAGE_SIZE])
        page[target["lp_off"] + 28] = 0xFF
        header, recs = parse_page(bytes(page), target["page"])
        rec = [r for r in recs if r["method"] == "residual" and r["lp_off"] == target["lp_off"]][0]
        self.assertEqual(rec["status"], "partial")
        self.assertIsNone(rec["secret"])
        self.assertTrue(rec["error"])


if __name__ == "__main__":
    unittest.main()
