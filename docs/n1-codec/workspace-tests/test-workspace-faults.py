#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check that each injected defect trips a C assertion in the offline harness."""
import argparse
from pathlib import Path
import resource
import runpy
import signal
import subprocess
import tempfile

FAULTS = {
    "gate": ("compact_v4l2_cma && direct_planar &&", "compact_v4l2_cma &&"),
    "overlap": ("PLANAR_CBR_START 0x10b0000", "PLANAR_CBR_START 0x1090000"),
    "dump-short": ("PLANAR_DUMP_SIZE 0xa0000", "PLANAR_DUMP_SIZE 0x9f000"),
    "scale-unguarded": ("if (wq->request.scale_enable &&", "if (false &&"),
    "free-size": ("dma_free_pages(&venc_hw.pdev->dev, venc_allocs[i].size,",
                  "dma_free_pages(&venc_hw.pdev->dev, 20*MIB,"),
    "wrong-pages": ("alloc_size >> PAGE_SHIFT, 0,", "(alloc_size >> PAGE_SHIFT)-1, 0,"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path)
    args = parser.parse_args()
    runner = runpy.run_path(str(Path(__file__).with_name("verify-workspace.py")))
    code = runner["render"](runner["inputs"](args.driver))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as td:
        test, binary = Path(td) / "test.c", Path(td) / "test"
        for case, (old, new) in FAULTS.items():
            if code.count(old) != 1:
                raise ValueError("source drift: " + case)
            test.write_text(code.replace(old, new), encoding="utf-8")
            subprocess.run(["gcc", "-std=gnu11", "-O2", str(test), "-o", str(binary)], check=True)
            result = subprocess.run([str(binary)], capture_output=True, timeout=20, env={"LC_ALL": "C"})
            if result.returncode != -signal.SIGABRT or b"Assertion" not in result.stderr:
                raise RuntimeError("expected assertion: " + case)
            print(case, "rejected")


if __name__ == "__main__":
    main()
