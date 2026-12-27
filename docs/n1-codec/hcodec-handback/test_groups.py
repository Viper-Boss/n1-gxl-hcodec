"""Compile the actual ring and switch logic under deterministic scheduler stubs."""
import subprocess,sys,tempfile
from pathlib import Path
src=(Path(sys.argv[1])/'venc-h264/venc_v4l2.c').read_text()
s=src[src.index("enum busy_class"):src.index("static struct {\n\tconst char *name;",src.index("enum busy_class"))]
assert src.index('{ "irq_handler_exit", busy_out }')<src.index('{ "irq_handler_entry", busy_in }')
assert src.index('{ "softirq_exit", busy_soft_out }')<src.index('{ "softirq_entry", busy_soft_in }')
stub=r"""
#include <stdbool.h>
#include <stdint.h>
#include <assert.h>
#include <string.h>
typedef uint8_t u8;
typedef uint64_t u64;
typedef uint32_t u32;
static unsigned long long unit_map[128];
static unsigned int unit_count;
static u64 test_unit;
#define rcu_read_lock() ((void)0)
#define rcu_read_unlock() ((void)0)
#define cgroup_id(t) test_unit
static u64 now; static int bench_tgid;
struct pid { unsigned int level; };
static struct pid scope;
static int missing;
#define task_pid(t) (missing ? NULL : &scope)
struct task_struct { int pid, tgid, flags; char comm[16]; };
struct irqaction {int x;};
static struct task_struct k = {10,10,1}, enc = {20,20,0}, *current=&k;
#define ktime_get_ns() now
#define DEFINE_PER_CPU(t,x) t x
#define this_cpu_ptr(p) (p)
#define READ_ONCE(v) (v)
#define WRITE_ONCE(k,v) ((k)=(v))
#define smp_store_release(p,v) (*(p)=(v))
#define smp_load_acquire(p) (*(p))
#define raw_smp_processor_id() 1
#define task_cpu(p) 1
#define unlikely(x) (x)
#define in_serving_softirq() 0
#define max(a,b) ((a)>(b)?(a):(b))
#define NET_RX_SOFTIRQ 3
#define NET_TX_SOFTIRQ 2
#define PF_WQ_WORKER 1
#define PF_KTHREAD 2
#define local_irq_save(v) ((v)=0)
#define local_irq_restore(v) ((void)(v))
"""
test=r"""
int main(void) {
    busy_pid=20; busy_group=20;
    struct task_struct p={21,20,0,"mjpeg-cpu-0"};
    assert(busy_kind(&busy_cpus,&p)==JPEG_CPU);
    strcpy(p.comm,"gxl-vdec");
    assert(busy_kind(&busy_cpus,&p)==VDEC_TASK);
    p.tgid=bench_tgid=30;
    assert(busy_kind(&busy_cpus,&p)==CONTROLLER);
    p.tgid=31;
    strcpy(p.comm,"python3");
    assert(busy_kind(&busy_cpus,&p)==PYTHON_TASK);
    strcpy(p.comm,"sshd-session");
    assert(busy_kind(&busy_cpus,&p)==SSH_TASK);
    strcpy(p.comm,"containerd"); assert(busy_kind(&busy_cpus,&p)==RUNTIME);
    strcpy(p.comm,"systemd"); assert(busy_kind(&busy_cpus,&p)==SERVICES);
    strcpy(p.comm,"htop"); assert(busy_kind(&busy_cpus,&p)==HEALTH);
    strcpy(p.comm,"tailscaled"); assert(busy_kind(&busy_cpus,&p)==NETWORK);
    strcpy(p.comm,"smbd"); assert(busy_kind(&busy_cpus,&p)==STORAGE);
    strcpy(p.comm,"unknown");
    assert(busy_kind(&busy_cpus,&p)==HOST_THREAD);
    scope.level=1; assert(busy_kind(&busy_cpus,&p)==NS_THREAD);
    p.tgid=p.pid; assert(busy_kind(&busy_cpus,&p)==NS_MAIN);
    scope.level=0; assert(busy_kind(&busy_cpus,&p)==HOST_MAIN);
    unit_count=3; unit_map[0]=8+1; unit_map[1]=80+3; unit_map[2]=88+7;
    test_unit=1; assert(busy_kind(&busy_cpus,&p)==MAIN_OS);
    test_unit=11; assert(busy_kind(&busy_cpus,&p)==HOST_MAIN);
    test_unit=10; p.tgid=31; assert(busy_kind(&busy_cpus,&p)==THREAD_MEDIA);
    test_unit=2; assert(busy_kind(&busy_cpus,&p)==HOST_THREAD);
    missing=1; assert(busy_kind(&busy_cpus,&p)==USER_TASK);
    now=1; busy_step(&busy_cpus,current);
    now=10; busy_wake(0,&enc);
    now=20; busy_soft_in(0,3);
    now=25; busy_in(0,1,0);
    now=30; busy_out(0,1,0,0);
    now=40; busy_soft_out(0,3);
    now=50; busy_switch(0,0,&k,&enc,0);
    assert(busy_result.state==257 && busy_result.elapsed==40);
    assert(busy_result.sum[HARD]==5 && busy_result.sum[NET]==15 && busy_result.sum[WORK]==20);
    memset(&busy_result,0,sizeof busy_result);
    now=60; busy_wake(0,&enc);
    now=62; busy_in(0,1,0);
    now=70; busy_switch(0,0,&k,&enc,0);
    assert(busy_result.state==3 && !busy_cpus.hard);
    memset(&busy_result,0,sizeof busy_result);
    now=80; busy_wake(0,&enc);
    now=90; busy_switch(0,0,&k,&enc,0);
    assert(busy_result.state==257 && busy_result.sum[WORK]==10 && !busy_result.sum[HARD]);
    memset(&busy_result,0,sizeof busy_result);
    now=100; busy_wake(0,&enc);
    for (int i=0;i<160;i++) { now++; busy_step(&busy_cpus,current); }
    now++; busy_switch(0,0,&k,&enc,0);
    assert(busy_result.state==3);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as d:
    subprocess.run(['cc','-fsanitize=undefined','-fno-sanitize-recover=all','-x','c','-','-o','ring'],input=stub+s+test,text=True,cwd=d,check=True)
    subprocess.run(['./ring'],cwd=d,check=True)
print('PASS roles, nested IRQ time, gap, recovery, overflow and hook order')
