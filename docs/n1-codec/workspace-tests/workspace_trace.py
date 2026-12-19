#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read one isolated 4 KiB-page N1 ftrace snapshot. Never print page identities."""
import argparse
import json
import re
from pathlib import Path

EVENT = re.compile(
    r"\bcma_(alloc_finish|release):\s+name=(\S+)\s+pfn=(0x[0-9a-fA-F]+)"
    r"\s+page=\S+\s+count=(\d+)(?:\s+align=\d+\s+errorno=(-?\d+))?\s*$")
HEADER = re.compile(r"entries-in-buffer/entries-written:\s*(\d+)/(\d+)")
PAGE = 4096


def verify(lines, mib, pool="linux,cma", count=1):
    if mib not in (17, 20) or count < 1 or not pool:
        raise ValueError("invalid expectations")
    expected = mib * 256
    entries = None
    seen = pairs = 0
    active = None
    for line in lines:
        if "LOST " in line or "EVENTS DROPPED" in line:
            raise ValueError("lost events")
        if head := HEADER.search(line):
            if entries is not None or head[1] != head[2]:
                raise ValueError("multiple snapshots or overwritten events")
            entries = int(head[1])
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = EVENT.search(line)
        if not item:
            raise ValueError("expected only CMA finish and release records")
        seen += 1
        event, name, pfn, pages, error = item.groups()
        if (event == "alloc_finish") != (error is not None):
            raise ValueError("malformed event")
        if name != pool:
            continue
        if error not in (None, "0"):
            raise ValueError("allocation failure in selected pool")
        start, pages = int(pfn, 16), int(pages)
        if not pages:
            raise ValueError("empty event")
        if pages not in (17 * 256, 20 * 256):
            if active is not None and start < active + expected and start + pages > active:
                raise ValueError("partial release or overlapping allocation")
            continue
        if pages != expected:
            raise ValueError("other workspace size detected")
        if event == "alloc_finish":
            if active is not None:
                raise ValueError("concurrent workspace allocations")
            active = start
        else:
            if start != active:
                raise ValueError("unpaired release")
            active = None
            pairs += 1
    if entries != seen or active is not None or pairs != count:
        raise ValueError("incomplete snapshot or unexpected pair count")
    return {"workspace_sized_bytes": expected * PAGE, "pairs": pairs}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("snapshot", type=Path)
    cli.add_argument("--pool", default="linux,cma")
    cli.add_argument("--mib", type=int, choices=(17, 20), required=True)
    cli.add_argument("--count", type=int, default=1)
    args = cli.parse_args()
    try:
        with args.snapshot.open(encoding="utf-8") as stream:
            print(json.dumps(verify(stream, args.mib, args.pool, args.count)))
    except ValueError as e:
        cli.error(str(e))
