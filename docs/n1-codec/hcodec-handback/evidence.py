"""Reproduce aggregate first-wake results directly from the numeric traces."""
from collections import Counter
from pathlib import Path
from timings import rows

def report():
    calls = list(rows(Path(__file__).resolve().parent, False))
    late = [v for v in calls if v['late']]
    paired = [v for v in late if v['paired']]
    peak = max(paired, key=lambda v: v['first_run'] - v['runnable'])
    print("P, late, paired", len(calls), len(late), len(paired))
    print("Late by arm", Counter(v['arm'] for v in late))
    for key in ('local_os','local_network','local_media_runtime','local_service',
                'local_unmatched','cpu_decode'):
        print(key, sum(v[key] > 0 for v in paired), round(sum(v[key] for v in paired), 6))
    print('Slowest paired wake', {k:peak[k] for k in (
        'arm','frame','group','call','command_irq','runnable','first_run',
        'poll_entry','poll_checked','probe_end','poll_return','local_service')})
    # Clip the wake wait to the CAPTURE window and leave unmatched calls intact.
    def overlap(v):
        return max(0, v['first_run'] - max(0, v['runnable'])) if v['paired'] else 0
    print("Misses remaining after subtraction", sum(v['call']-overlap(v)>16.67 for v in late))

if __name__=='__main__':
    report()
