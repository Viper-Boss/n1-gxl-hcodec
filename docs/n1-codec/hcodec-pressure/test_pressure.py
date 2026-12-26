import sys
sys.path.insert(0,sys.argv[1])
import hc_trace as h
h.TARGET=80
s,q=h.parse([" x-79 [001] ...1  123.000001: sched_wakeup: comm=kworker/1:0 pid=57 prio=100 target_cpu=001"," x-80 [001] ...1  123.000002: sched_switch: prev_pid=80 prev_state=S ==> next_comm=kworker/1:0 next_pid=57 next_prio=100"])
assert s[57,'sched_wakeup']==[123000001000] and s[57,'sched_switch']==[123000002000] and s['out']==[123000002000]
s,q=h.parse([" x-79 [001] ...1  123.000001: cma_alloc_finish: name=test pfn=0x111 page=0 count=32 align=1 errorno=0"," x-80 [001] ...1  124.000002: cma_release: name=test pfn=0x111 page=0 count=32"])
assert h.ledger(s["ledger"],123000000000,124000000000)["ranges"]==[[32,1,1000002]]
s,_=h.parse([" x-79 [001] ...1  123.000001: sched_waking: comm=a pid=80 prio=115 target_cpu=001"," x-79 [001] ...1  123.000002: sched_wakeup: comm=a pid=80 prio=115 target_cpu=001"," x-79 [001] ...1  123.000003: sched_switch: prev_pid=79 prev_state=S ==> next_pid=80 next_prio=115"," x-80 [001] ...1  123.000004: sched_switch: prev_pid=80 prev_state=R+ ==> next_pid=79 next_prio=120"," x-79 [001] ...1  123.000007: sched_switch: prev_pid=79 prev_state=S ==> next_pid=80 next_prio=115"," x-80 [001] ...1  123.000009: ready: seq=1 at=123000009000"])
assert h.timeline(s,1,[0,0,0,123000000000,123000001900],[0,123000010000])==[1,1900,10000,1000,2000,3000,9000,2,1,1,1,3000,3000,1]
assert h.timeline(s,1,[0,0,123000000000,123000002500,123000002900],[0,123000010000])[3:6]==[-1500,-500,500]
s,_=h.parse([" x-80 [001] ...1  123.000009: busy: r1=4 r2=257 r3=2000 r4=100 r5=200 r6=0"," x-80 [001] ...1  123.000009: load: r1=4 r2=900 r3=100 r4=500 r5=100 r6=100"])
assert s["busy",4][0]==[257,2000,100,200,0] and sum(s["load",4][0])==1700
print("PASS interrupted poll, scheduling and CMA")
