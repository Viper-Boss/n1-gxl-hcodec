# SPDX-License-Identifier: GPL-2.0-only
import unittest
from workspace_trace import verify

A = "kworker-12 [003] .... 1.0: cma_alloc_finish: name=linux,cma pfn=0x1000 page=0x0 count=4352 align=8 errorno=0"
R = "kworker-30 [002] .... 1.1: cma_release: name=linux,cma pfn=0x1000 page=0x0 count=4352"


def trace(*rows):
    return [f"# entries-in-buffer/entries-written: {len(rows)}/{len(rows)}", *rows]


class TestTrace(unittest.TestCase):
    def test_good(self):
        for size in (17, 20):
            a, r = (x.replace("4352", str(size * 256)) for x in (A, R))
            for n in (1, 2):
                with self.subTest(size=size, count=n):
                    data = trace(A.replace("linux,cma", "other"), *([a, r] * n),
                                 R.replace("linux,cma", "other"))
                    self.assertEqual(verify(data, size, count=n),
                                     {"workspace_sized_bytes": size << 20, "pairs": n})

    def test_bad(self):
        for case in [
            [], [A, R], trace(A), trace(R), trace(A, R, R), trace(R, A),
            trace(A, A, R), trace(A, R, A, R), trace(A, R.replace("1000", "2000")),
            trace(A, R.replace("4352", "5120")), trace(A, R.replace("4352", "1"), R),
            trace(A, R.replace("linux,cma", "other")), trace(A, R, R.replace("4352", "5120")),
            trace(A.replace("errorno=0", "errorno=-12"), R), trace(A.split(" errorno")[0], R),
            trace(A, A.replace("4352", "8").replace("1000", "2000"), R),
            trace(A, R, "unexpected"), trace(A, R, "# CPU:0 LOST 1 EVENTS"),
            ["# entries-in-buffer/entries-written: 2/3", A, R],
            ["# entries-in-buffer/entries-written: 3/3", A, R], trace(A, R) + trace(),
        ]:
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    verify(case, 17)


if __name__ == "__main__":
    unittest.main()
