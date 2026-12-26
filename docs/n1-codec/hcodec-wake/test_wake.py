"""Offline checks for identity filtering, event order and loss handling."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import hc_trace as hc

hc.TARGET=80
def probe(tid,label,us):
    return f' worker-{tid} [001] ...1  123.{us:06d}: {label}: qp=38'

def wake(pid,us):
    return probe(3,'sched_wakeup',us)+f' comm=kworker/1:0 pid={pid} prio=100 target_cpu=001'

def switch(pid,us,prev=88):
    return probe(prev,'sched_switch',us)+f' prev_pid={prev} ==> next_comm=kworker/1:0 next_pid={pid} next_prio=100'

def parse(lines):
    s,q=hc.parse(lines)
    assert len(q)==1
    r=hc.chain(s,123000000000,123000200000,123000250000,123000210000)
    return s,r

events=[probe(51,'core',2),probe(52,'cmd',9),probe(1,'irq',100),
        probe(1,'tasklet',102),wake(52,105),switch(52,111),wake(51,120),
        wake(26,125),switch(26,130,80),switch(51,145),probe(51,'done',171),
        wake(80,217),switch(80,240)]
s,r=parse(events)
assert r==dict(valid=1,irq_cpu=1,tasklet=2000,monitor=[5000,11000,1,100],
               worker=[20000,45000,1,100],user=[117000,140000,1,100],
               done=71000,poll=150000)
assert s['out']==[123000130000] and s['cpu']==[1]
assert not parse(events[:9]+events[10:])[1]['worker']
assert not parse(events+[probe(1,'irq',132)])[1]['valid']
assert not parse(events[:10]+[probe(26,'done',170)]+events[11:])[1]['valid']
try:hc.parse(['# entries-in-buffer/entries-written: 10/11'])
except ValueError:pass
else:raise AssertionError('trace loss must fail')
print('PASS resume pairing, unrelated workers, missing events, extra IRQ and loss')
