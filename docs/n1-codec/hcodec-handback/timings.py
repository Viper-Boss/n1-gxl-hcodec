"""One row per P picture, times in ms relative to CAPTURE completion entry."""
import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

def rows(root,late_only):
    arms=['R','N','SN','NE','V','VN']
    count=0
    for name in sorted(root.glob('run*.jsonl.gz')):
        with gzip.open(name) as records:
            for data in records:
                r=json.loads(data)
                if r['kind']=='phase':
                    fs=[]
                    timeline=[]
                    forced={}
                    occupancy={}
                    segments={}
                    previous={}
                    outputs={}
                    submissions={}
                    handbacks={}
                elif r['kind']=='force' and r['applied']:
                    forced[r['index']]='planned' if r['scheduled'] else 'optional'
                elif r['kind']=='occupancy':occupancy.update({x[0]:x[1:] for x in r['batch']})
                elif r['kind']=='adjacent':previous.update(r['batch'])
                elif r['kind']=='handbacks':handbacks.update({x[0]:x[1:] for x in r['batch']})
                elif r['kind']=='submissions':submissions.update({x[0]:x[1:] for x in r['batch']})
                elif r['kind']=='outputs':outputs.update({x[0]:x[1:] for x in r['batch']})
                elif r['kind']=='segments':segments.update({x[0]:x[1:] for x in r['batch']})
                elif r['kind']=='frames':fs.extend(r['batch'])
                elif r['kind']=='flow':timeline.extend(r['batch'])
                elif r['kind']=='complete':
                    if [v[0] for v in timeline]!=[i for i,f in enumerate(fs) if not f[1]]:
                        raise ValueError('incomplete P timeline')
                    for i,complete,total,waking,wake,on,ready,n,off,run,preempt,rtime,otime,hits in timeline:
                        f=fs[i]
                        if late_only and f[5]<=16670000:continue
                        group='ordinary'
                        if fs[i-1][1]:
                            group='startup' if i==1 else forced.get(i-1,'periodic')
                        def ms(t):return t/1e6 if t is not None else None
                        state,wait,*durations=occupancy[i]
                        valid=state&255==1 and wake is not None and on is not None and abs(on-wake-wait)<=25000
                        fields=['irq','network_softirq','other_softirq','workqueue','kernel','engine','other_user','idle']
                        times=dict(zip(fields,[ms(t) if valid else None for t in durations]))
                        data=segments[i]
                        for k,t in zip(('cpu_decode','vdec','controller','python','ssh'),data[:5]):
                            times[k]=ms(t) if valid else None
                        for k,t in zip(('tasklet','monitor_wake','monitor_run','worker_wake','worker_run',
                                        'worker_done','dq_enter','dq_inner','dq_exit','dq_input','dq_off_count','dq_off'),data[5:]):
                            times[k]=t if k=='dq_off_count' else ms(t)
                        out=outputs[i]
                        for k,t in zip(('output_enter','output_inner','output_exit','output_delay',
                                        'output_inner_switches','output_switches','output_off','output_inner_off',
                                        'output_runnable_off'),out[:9]):
                            times[k]=t if k.endswith('switches') else ms(t)
                        for k,t in zip(('runtime','services','monitoring','network_service','storage'),out[9:]):
                            times[k]=ms(t) if valid else None
                        q=submissions[i]
                        for k,t in zip(('q_entry','q_vb2','q_ready','m2m','dispatch','q_tail','q_exit','worker_after_ioctl'),q):
                            times[k]=ms(t)
                        times['worker_to_core']=ms(f[9]-sum(q[:5])) if f[9] is not None else None
                        for k,t in zip(('nested_main','nested_thread','host_main','host_thread','unknown'),q[8:]):
                            times[k]=ms(t) if valid else None
                        source,entry,checked,marked,*services=handbacks[i]
                        times['output_begin']=ms(source)
                        times['poll_entry']=ms(entry)
                        times['poll_checked']=ms(checked)
                        times['probe_end']=ms(marked)
                        for k,t in zip(('local_os','local_network','local_media_runtime','local_service','local_unmatched'),services):
                            times[k]=ms(t) if valid else None
                        yield dict(arm=arms[count],frame=i,previous_class=previous.get(i),group=group,source=f[0],qp=f[13],
                                   call=ms(f[5]),late=int(f[5]>16670000),core_entry=ms(f[9]),
                                   prep=ms(f[10]),command_irq=ms(f[11]),irq_return=ms(f[12]),
                                   complete=ms(complete),poll_return=ms(total),waking=ms(waking),
                                   runnable=ms(wake),first_run=ms(on),last_ready=ms(ready),
                                   switches=n,switch_out=off,runnable_out=run,preempt=preempt,
                                   runnable_off=ms(rtime),off=ms(otime),ready_hits=hits,status=state&255,paired=int(valid),cpu=state>>8 if valid else None,**times)
                    count+=1
    if count!=len(arms):raise ValueError('missing arm')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--late-only',action='store_true')
    args=parser.parse_args()
    writer=None
    for row in rows(Path(__file__).resolve().parent,args.late_only):
        if writer is None:
            writer=csv.DictWriter(sys.stdout,fieldnames=list(row),lineterminator='\n')
            writer.writeheader()
        writer.writerow(row)
