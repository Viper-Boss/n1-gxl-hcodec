# N1 dual priority · CMA lifetime and P-frame deadlines

[All-P traces, completion wakeups, epoll and scheduler slices](HCODEC-NOTIFY.md)

[中文](HCODEC-CMA.zh-CN.md) · [Kernel patch](hcodec-cma/kernel.patch) · [Harness patch](hcodec-cma/lab.patch) · [Verification and CSV](hcodec-cma/README.md) · [Summary](hcodec-cma/summary.json)

**Combining the changes saved 3 MiB at peak and released the last allocation about 479 ms sooner. Stable 60 fps remains open.** The combined arm reached 17.835 ms on first P pictures and 19.491 ms on later P pictures. All four average H.264 rates stayed below 3 Mbps. The combined offline text score passed 85%, while the live sample fell short. Experimental only.

![Peak CMA, time to last release, late calls and Chrome presentation](hcodec-cma/cma.svg)

## Design

Phicomm N1, S905D/GXL, 6.18.65-ophub. Fixed [D](HCODEC-WAKE.md) high-priority workqueue, encoder nice −5, all four CPUs allowed. Identical 12-frame 1080p60 4:2:2 MJPEG synthetic loop, mode 3 VDEC with two CPU workers, no luma adjustment. Both ME thresholds 320, P QP ceiling 50, three shared slots, vmalloc CAPTURE, eight-frame RTP queue, P1 ramp on, lookahead off. One run per arm, about 64 seconds each. D baseline then M compact only, followed by F early close only then MF combined. Stock driver restored after each pair, camera still at MJPEG 1080p30. OneKVM 0.2.9 remained running and unchanged. No HDMI content was accessed. Capture-card throughput and long-term stability remain untested in this round.

## The previous 100 KiB minimum

The [earlier D trace](hcodec-wake/run3.jsonl.gz) started at 52,312 KiB free, reached 100 KiB at 1.996 s after all 26 successful allocations and ended at 48,152 KiB with no failure increment. Using the new D peak of 50,088 KiB as an estimate leaves just 2,224 KiB of initial margin and 2,124 KiB unexplained at the trough. **The old trace has no per-range history to attribute that difference.** This run did not reproduce 100 KiB. D started with fewer free pages than the eventual peak request and still succeeded. Changes in global free pages cannot measure an individual driver's footprint.

| Arm | Start free KiB | 4 Hz minimum KiB | Traced peak KiB | Workspace free ms | Last free ms | End free KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| D | 41888 | 13800 | 50088 | 73.8 | 578.8 | 60332 |
| M | 60332 | 16328 | 47016 | 78.3 | 524.6 | 57900 |
| F | 64500 | 14488 | 50088 | 75.4 | 126.5 | 60772 |
| MF | 63004 | 17632 | 47016 | 67.3 | 100.0 | 60088 |

- This kernel lacks CMA debugfs and sysfs. An isolated tracefs instance pairs page base and count on-device, calculates the maximum sum of live ranges and exports sizes and relative times. All 104 ranges matched, 26 per arm, zero failures or busy retries. No outstanding allocations from these runs. The trace covers system CMA events in this window and cannot identify owners of pre-existing pages.
- Sizes and order match two 1,024 KiB input buffers, four 4,080 KiB VDEC sets, three 3,064 KiB CPU sets and one additional 2,048 KiB range. Together these account for 29,608 KiB. A transient 16 KiB request ended before the workspace allocation. Adding the 20 or 17 MiB workspace reproduces both peaks.
- M ports the [compact layout](HCODEC-WORKSPACE.md) to the current branch. Eligible GXL three-plane direct input skips unused scaler scratch and moves the macroblock dump and rate table. References and bitstream limits remain intact. Scaling is rejected. F closes the parent's duplicate descriptors once the child has inherited them. Previously the parent retained the devices through HTTP shutdown. In D and M, 23 ranges totaling 27,560 KiB remained after 400 ms. In F and MF none remained then. Times are relative to the stop request. Earlier release improves teardown only.

## Every first and late P picture

Use actual key flags and applied force requests. Scheduled requests D 3510 and F 2610 were suppressed, so their successors count as ordinary P pictures. F also had an extra IDR at 1561. Core times and return markers cover every P. Detailed records cover every P1 and every later P over 16.67 ms. Fractions are late calls / observed calls. A missed frame budget is separate from an encoder error.

| Arm | Startup | Periodic | Receiver | Scheduled | All P1 | Later P | All P |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| D | 1/1 | 0/2 | 1/4 | 2/32 | 4/39 | 35/3722 | 39/3761 |
| M | 0/1 | 1/3 | 0/1 | 1/33 | 2/38 | 30/3802 | 32/3840 |
| F | 0/1 | 0/3 | 0/4 | 1/32 | 1/40 | 36/3856 | 37/3896 |
| MF | 0/1 | 0/3 | 0/1 | 4/33 | 4/38 | 46/3792 | 50/3830 |

| Arm | P1 P95 ms | P1 peak | Later P P95 | Later P peak | Hardware alone late | Late at 1000/60 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| D | 17.012 | 17.612 | 16.249 | 19.526 | 0 | 39 |
| M | 17.578 | 18.300 | 16.266 | 22.063 | 0 | 32 |
| F | 16.473 | 17.071 | 16.259 | 20.426 | 0 | 37 |
| MF | 17.429 | 17.835 | 16.305 | 19.491 | 0 | 50 |

158 of 15,327 P pictures missed the budget, including 11 of 155 first pictures. No command-to-IRQ interval alone exceeded it. The largest non-hardware interval ran from starting CAPTURE completion to poll return in 114 cases, and from IRQ to core return in 21. In the first group, 96 encoder wake-to-run delays exceeded 0.5 ms and 103 exceeded the entire overrun. These waits overlap the stage totals. They identify where to investigate, without proving the time can be removed. Separate runnable delay from preemption after first resumption in the next test.

| Arm | Ready | IRQ return | Other | Slowest P index | Largest extra | Stage ms | User wake to run ms |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| D | 26 | 6 | 7 | 2398 | ready | 3.671 | 3.633 |
| M | 25 | 5 | 2 | 954 | ready | 6.244 | 6.211 |
| F | 25 | 6 | 6 | 3024 | ready | 4.393 | 4.362 |
| MF | 38 | 4 | 8 | 1523 | ready | 3.554 | 3.523 |

## Browser, quality and stability

| Arm | Encode fps | Receive | Decode | Present | Path P95 ms | Chrome drops | Freezes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| D | 59.75 | 59.76 | 58.56 | 57.08 | 171.1 | 42 | 3 |
| M | 59.97 | 59.96 | 59.94 | 59.33 | 120.3 | 0 | 0 |
| F | 59.91 | 59.91 | 58.59 | 56.05 | 155.9 | 50 | 8 |
| MF | 59.80 | 59.78 | 59.76 | 59.05 | 132.5 | 2 | 1 |

| Arm | H.264 mean Mbps | Rolling 1 s peak | Offline text | Live text | PSNR dB | SSIM | Bright stripe / encoded |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| D | 2.775 | 4.520 | 85.842% | 84.600% | 28.393 | 0.95511 | 0/3800 |
| M | 2.761 | 4.462 | 84.848% | 83.964% | 28.229 | 0.95207 | 0/3878 |
| F | 2.800 | 5.298 | 85.488% | 84.293% | 28.316 | 0.95469 | 0/3936 |
| MF | 2.760 | 4.436 | 85.257% | 84.287% | 28.302 | 0.95307 | 0/3868 |

Both Chrome decoder preferences were checked offline on indices 720–2159. P1–P60 relative to actual IDRs contributed 960, 960, 988 and 960 samples. Text measures retained signed luma contrast over 6,302 reference edge pairs. It does not measure OCR accuracy. PSNR and SSIM use the same pictures. Separate live samples (31, 32, 30 and 31) all fell below 85%. The existing top-row brightness check catches a specific stripe symptom. Rates exclude transport overhead. Presentation uses Chrome presented-frame deltas. Path timing estimates expected display time using clock alignment and excludes physical panel response.

| Arm | Input | Encoded | Scheduler loss | Decode loss | Ready loss | RTP queue loss | Errors | Retries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| D | 3817 | 3800 | 9 | 2 | 6 | 0 | 0 | 0 |
| M | 3881 | 3878 | 2 | 0 | 1 | 0 | 0 | 0 |
| F | 3943 | 3936 | 2 | 1 | 4 | 0 | 0 | 0 |
| MF | 3882 | 3868 | 7 | 0 | 7 | 0 | 0 | 0 |

| Arm | Process CPU % | Peak RSS MiB | Max °C | Jitter buffer ms | Browser decode ms | Freeze total ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| D | 126.1 | 61.3 | 53.0 | 24.59 | 2.60 | 1067 |
| M | 125.4 | 62.1 | 54.0 | 19.37 | 1.03 | 0 |
| F | 125.1 | 61.2 | 55.0 | 20.82 | 4.25 | 2226 |
| MF | 125.7 | 61.7 | 57.0 | 19.63 | 1.39 | 211 |

One CPU equals 100%. No receiver reported packet loss. Fixed order, varying temperature, initial free pages, refresh requests and browser load limit causal interpretation. The allocation ledger verifies the footprint change. Browser differences remain observations from these four runs.
