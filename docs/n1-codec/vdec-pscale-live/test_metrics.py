"""Offline checks. No hardware access."""
from pathlib import Path
import gzip
import hashlib
import json
import unittest
import metrics

BASE = Path(__file__).resolve().parent
DATA = gzip.decompress((BASE / 'live.jsonl.gz').read_bytes())

class Live(unittest.TestCase):
    def setUp(self):
        self.rows = [json.loads(x) for x in DATA.splitlines()]

    def test_archive(self):
        self.assertEqual(hashlib.sha256(DATA).hexdigest(),
                         '1ae576e8fc0ba6834c9621013dcb09e1e3d380486fd55155a1aae91bb211ffc2')
        self.assertEqual(metrics.summarize(self.rows),
                         json.loads((BASE / 'summary.json').read_text()))

    def test_positions(self):
        s = metrics.summarize(self.rows)
        for name, n, nlate in [('baseline',63,26),('candidate',65,24)]:
            a = s[name]['encoding']
            self.assertEqual(a['postIDR']['count'], n)
            self.assertEqual(a['postIDR']['hw_over'], n)
            self.assertEqual(a['ordinary']['above'], nlate)
            self.assertEqual(a['ordinary']['count'] + 2*n + 2, a['all']['count'])
            self.assertEqual(a['all']['above'], 1 + n + nlate)
            self.assertEqual(a['postC']['count']+a['postV']['count'],n)
        self.assertEqual(s['candidate']['encoding']['heavyOrdinary']['hw_over'],0)

    def test_bad_key(self):
        next(x for x in self.rows if x['kind']=='frames')['batch'][60][1]=0
        with self.assertRaisesRegex(ValueError,'GOP'):
            metrics.summarize(self.rows)

    def test_missing_trace(self):
        next(x for x in self.rows if x['kind']=='frames')['batch'][1][11]=None
        with self.assertRaisesRegex(ValueError,'trace'):
            metrics.summarize(self.rows)

    def test_missing_restore(self):
        with self.assertRaisesRegex(ValueError,'restore'):
            metrics.summarize(self.rows[:-1])

if __name__ == '__main__':
    unittest.main()
