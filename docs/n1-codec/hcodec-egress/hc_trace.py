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
PROBES.append(("p","edge","amvenc_avc:gxl_return_point",
               "".join(f" r{j}=$arg{j}:u64" for j in range(1,7))))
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
        for event in ("sched_wakeup","sched_switch"):
            cleanup.callback((instance/"events"/"sched"/event/"enable").write_text,"0")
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
        if label in ("sched_wakeup","sched_switch"):
            stamps[label].append(ns)
            continue
        if label == "edge":
            data=[int(v,0) for v in re.findall(r"r[1-6]=(0x[0-9a-f]+|[0-9]+)",line)]
            if len(data)!=6:raise ValueError("invalid return marker")
            stamps["edge"].append(data)
            continue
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
