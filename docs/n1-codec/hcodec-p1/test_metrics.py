"""Arithmetic, identity, grouping and recovery tests. Offline only."""
import json,gzip,unittest
from pathlib import Path
import metrics
base=Path(__file__).resolve().parent

class Results(unittest.TestCase):
    def setUp(self):
        self.rows=list(map(json.loads,gzip.open(base/'live.jsonl.gz')))

    def test_totals(self):
        s=metrics.summarize(self.rows)
        self.assertEqual(s,json.loads((base/'summary.json').read_text()))
        self.assertEqual(s['restore']['warnings'],s['restore']['accepted'])
        for k in ('baseline','candidate'):
            c=s[k]['capture']
            e=s[k]['encoding']
            self.assertEqual(e['all']['count'],c['encoded'])
            self.assertEqual(c['adjusted_gops'],[] if k=='baseline' else list(range(1,58)))
            self.assertEqual(e['steady']['count'],e['periodicIDR']['count']+
                sum(e['P'+str(j)]['count'] for j in range(1,6))+e['later']['count'])
            self.assertEqual(sum(x['count'] for x in s[k]['quality'].values() if x),
                             s[k]['browser']['quality_samples'])

    def test_wrong_qp(self):
        next(x for x in self.rows if x['kind']=='frames')['batch'][61][13]+=1
        with self.assertRaisesRegex(ValueError,'QP mismatch'):
            metrics.summarize(self.rows)

    def test_sample_alignment(self):
        next(x for x in self.rows if x.get('q') and x['skew']<=1)['index']=60
        with self.assertRaisesRegex(ValueError,'alignment'):
            metrics.summarize(self.rows)

    def test_missing_restore(self):
        with self.assertRaisesRegex(ValueError,'restore'):
            metrics.summarize(self.rows[:-1])

if __name__=='__main__':
    unittest.main()
