"""Correlate encoder-thread DMA callbacks and command/IRQ pairs. No payload reads."""
from bisect import bisect_left
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from decimal import Decimal
import os
from pathlib import Path
import re
from uuid import uuid4

TRACE = Path("/sys/kernel/tracing")
DMA = ("attach_dmabuf", "map_dmabuf", "unmap_dmabuf", "detach_dmabuf", "prepare", "finish")
PROBES = [
    ("p", "core", "amvenc_avc:avc_k_frame", " qp=$arg7:u32"),
    ("r8", "done", "amvenc_avc:avc_k_frame", ""),
    ("p", "cmd", "amvenc_avc:amvenc_avc_start_cmd", ""),
    ("p", "irq", "amvenc_avc:enc_isr", ""),
]
PROBES.append(("p","mb","amvenc_avc:gxl_mb_point",
               "".join(f" r{j}=$arg{j}:u32" for j in range(1,9))))
for callback in ():
    function = "videobuf2_dma_contig:vb2_dc_" + callback
    PROBES.extend([("p", callback, function, ""), ("r16", callback + "_end", function, "")])
EVENT = re.compile(r"-(\d+)\s+\[\d+\].*?\s(\d+\.\d+):\s+(?:hcsrc_[0-9a-f]+:)?(\w+):")
RING = re.compile(r"entries-in-buffer/entries-written:\s*(\d+)/(\d+)")

def append(path, text):
    # Tracefs command files reject seek. O_TRUNC would clear definitions.
    fd = os.open(path, os.O_WRONLY | os.O_CLOEXEC)
    try:
        line = (text + "\n").encode("ascii")
        if os.write(fd, line) != len(line):
            raise OSError("incomplete tracefs command")
    finally:
        os.close(fd)


@contextmanager
def capture():
    group = f"hcsrc_{os.getpid():x}{uuid4().hex[:8]}"
    instance = TRACE / "instances" / group
    definitions = TRACE / "kprobe_events"
    with ExitStack() as cleanup:
        instance.mkdir()
        cleanup.callback(instance.rmdir)
        state = instance / "tracing_on"
        state.write_text("0\n", encoding="ascii")
        (instance / "trace_clock").write_text("mono\n", encoding="ascii")
        (instance / "buffer_size_kb").write_text("2048\n", encoding="ascii")
        for kind, label, function, arg in PROBES:
            name = f"{group}/{label}"
            append(definitions, f"{kind}:{name} {function}{arg}")
            cleanup.callback(append, definitions, f"-:{name}")
            event = instance / "events" / name / "enable"
            event.write_text("1\n", encoding="ascii")
            cleanup.callback(event.write_text, "0\n", encoding="ascii")
        state.write_text("1\n", encoding="ascii")
        cleanup.callback(state.write_text, "0\n", encoding="ascii")
        yield instance


def start(instance):
    (instance / "tracing_on").write_text("0\n")
    (instance / "trace").write_text("\n")
    (instance / "tracing_on").write_text("1\n")


def interval(values, a, b):
    return values[bisect_left(values, a):bisect_left(values, b)]


def parse(lines):
    stamps = defaultdict(list)
    qp = {}
    raw=0
    for line in lines:
        if 'gxl_mb_point' in line:raw+=1
        counts = RING.search(line)
        if counts and counts[1] != counts[2]:
            raise ValueError("lost probe events")
        match = EVENT.search(line)
        if not match:
            continue
        tid, ts, label = match.groups()
        ns = int(Decimal(ts) * 1_000_000_000)
        if label == "mb":
            point=[int(v,0) for v in re.findall(r"r[1-8]=(0x[0-9a-f]+|[0-9]+)",line)]
            if len(point)!=8:raise ValueError("invalid progress marker")
            stamps["mb"].append(ns)
            stamps["values"].append(point)
            continue
        if label == "core":
            qp[ns] = int(re.search(r"qp=(0x[0-9a-f]+|\d+)", line)[1], 0)
        key = label if label in ("core", "done", "cmd", "irq") else (int(tid), label)
        stamps[key].append(ns)
    stamps["nraw"]=raw
    return stamps, qp


def collect(instance, report, warmup):
    (instance / "tracing_on").write_text("0\n")
    with (instance / "trace").open() as trace:
        stamps, qp = parse(trace)
    frames, syncs, differences = [], [], []
    costs=[]
    previous = "-"
    for line in report.decode().splitlines():
        if line.startswith("DIFF "):
            import json
            _, plane, count, sums = line.split(" ", 3)
            differences.append([int(plane), int(count), json.loads(sums)])
        if line.startswith("LUMA "):
            costs.append([int(t) for t in line.split()[1:]])
        if line.startswith("SYNC "):
            syncs.append([int(t) for t in line.split()[1:]])
        if not line.startswith("ENC "):
            continue
        _, thread, origin, *numbers = line.split()
        tid = int(thread)
        key, size, begin, queued, submit, wait, total = map(int, numbers)
        stop = begin + total
        row = dict(source=origin, previous=previous, key=key, size=size, total=total,
                   submit=submit, qbuf=queued-begin, wait=wait, tail=total-submit-wait)
        previous = origin
        events = [interval(stamps[name], begin, stop) for name in ("core", "done", "cmd", "irq")]
        if all(len(items) == 1 for items in events):
            core, done, cmd, irq = (items[0] for items in events)
            if core <= cmd <= irq <= done:
                row.update(qp=qp[core], core=done-core, cmd_irq=irq-cmd)
        for name in DMA:
            limit = stop if name == "finish" else queued
            enters = interval(stamps[tid, name], begin, limit)
            exits = interval(stamps[tid, name + "_end"], begin, limit)
            if len(enters) == len(exits) and all(a <= b for a, b in zip(enters, exits)):
                row[name] = sum(exits) - sum(enters)
                row[name + "_n"] = len(enters)
        frames.append(row)
    if not frames or not frames[0]["key"] or any(row["tail"] < 0 for row in frames):
        raise ValueError("invalid frame boundaries")
    measured = frames[warmup:]
    if not measured or sum("core" in row for row in measured) < len(measured) * .95:
        raise ValueError(f"incomplete command pairing {len(measured)} frames, "
                         f"event counts {[len(stamps[n]) for n in ('core','done','cmd','irq')]}")
    return dict(frames=measured, luma_ns_us=costs, sync_ns=syncs, warmup=warmup, differences=differences)



def progress(emit,stamps,i,begin,end):
    indices=stamps['mb']
    pos=bisect_left(indices,begin)
    points=stamps["values"][pos:bisect_left(indices,end)]
    if not points:return
    core,cmd,irq,done=(interval(stamps[k],begin,end) for k in ("core","cmd","irq","done"))
    # A retry can contain extra SPS/PPS commands. Use the final successful core call.
    if not core or not cmd or not irq or not done:raise ValueError(f"missing timing {i} {len(core)} {len(cmd)} {len(irq)} {len(done)}")
    start=bisect_left(indices,core[-1])
    points=stamps["values"][start:bisect_left(indices,end)]
    if len(points)<2 or points[0][0]!=0 or points[-1][0]!=2:raise ValueError("missing endpoints")
    if points[0][4]!=len(points)-2:raise ValueError("sample count")
    emit(kind='inside',index=i,hw=irq[-1]-cmd[-1],setup=points[0][1:4],swap=points[-1][1],
         samples=[p[1:] for p in points[1:-1]])
