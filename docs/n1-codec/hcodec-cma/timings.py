"""Export per-frame timings in ms. Missing wakeup pairs stay empty."""
import argparse
import csv
import json
import sys
from pathlib import Path

def rows(summary,late_only):
    for pair in summary.values():
        for arm in pair['arms']:
            name=('D','M','F','MF')[arm['variant']]
            for d in arm['budget']['details']:
                if d['group']=='ordinary' and d['call']<=16.67:continue
                if late_only and d['call']<=16.67:continue
                yield dict(arm=name,frame=d['index'],group=d['group'],late=int(d['call']>16.67),
                           total=d['call'],largest_extra=d['largest'],**d['stages'],
                           dq_inside=d['dq_inside'],resume_valid=d['valid'],
                           **{k+'_schedule':d['delays'].get(k) for k in ('monitor','worker','user')})

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--late-only',action='store_true',help='only calls over 16.67 ms')
    args=parser.parse_args()
    path=Path(__file__).with_name('summary.json')
    data=list(rows(json.loads(path.read_text()),args.late_only))
    writer=csv.DictWriter(sys.stdout,fieldnames=list(data[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(data)
