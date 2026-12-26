"""Exercise matching, invalid traces and anonymity without loading modules."""
import sys
sys.path.insert(0,sys.argv[1])
import hc_trace as h
def line(name,us,pfn=1511,err=0):
    return f' x-11 [001] ...1  100.{us:06}: cma_{name}: name=anon pfn={pfn:#x} page=0 count=512 align=0 errorno={err}'
def parse(rows):
    return h.ledger(h.parse(rows)[0]["ledger"],100000000000,100000010000)
a=line('alloc_finish',2)
b=line('release',12)
assert parse([a,line("alloc_busy_retry",3),b,line("alloc_finish",13)])==dict(
    ranges=[[512,2,12],[512,13,None]],stop_us=10,busy=1)
assert parse([b])["ranges"]==[[512,None,12]]
for seq in [[a,a],[line('alloc_finish',1,err=-12)],["entries-in-buffer/entries-written: 1/4"]]:
    try:parse(seq)
    except ValueError:continue
    raise AssertionError("invalid input accepted")
print("PASS relative timestamps, reuse, unmatched releases, retries, errors and trace loss")
