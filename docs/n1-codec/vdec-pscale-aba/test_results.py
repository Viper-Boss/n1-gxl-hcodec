"""Offline integrity tests. No device files or network access."""
import hashlib
import json
from pathlib import Path
import unittest

from summarize import summarize

ROOT = Path(__file__).resolve().parent


class Results(unittest.TestCase):
    def setUp(self):
        self.rows = [json.loads(line) for line in (ROOT / "result.jsonl").read_bytes().splitlines()]

    def test_reproduce(self):
        self.assertEqual(hashlib.sha256((ROOT / "result.jsonl").read_bytes()).hexdigest(),
                         "94c2dba57f7e2b36b3096863b62f97aba2ccad04067608d4ec2e07a5deb17fcc")
        self.assertEqual(summarize(self.rows), json.loads((ROOT / "summary.json").read_bytes()))
        runs = [row for row in self.rows if row["kind"] == "encode"]
        self.assertEqual(sum(len(r["total"]) for r in runs), 1728)
        self.assertEqual(sum(x is not None for r in runs for x in r["cmd_irq"]), 1725)
        main = [r for r in runs if r["pattern"] == "VC" and not r["match"]]
        self.assertEqual(sum(x is not None for r in main for x in r["cmd_irq"]), 576)

    def test_detect_bad_records(self):
        for index, key, wrong in [(15, "mode", 0), (30, "planes", self.rows[15]["planes"]),
                                  (2, "total", []), (3, "cmd_irq", [None]*48),
                                  (-1, "stock", False), (-1, "onekvm_unchanged", False),
                                  (-1, "warnings", 1), (-1, "seconds", 181)]:
            with self.subTest(index=index, field=key):
                rows = self.rows.copy()
                rows[index] = {**rows[index], key: wrong}
                with self.assertRaises(ValueError):
                    summarize(rows)


if __name__ == "__main__":
    unittest.main()
