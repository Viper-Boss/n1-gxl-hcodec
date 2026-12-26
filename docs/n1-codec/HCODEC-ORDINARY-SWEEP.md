# N1 ordinary P search thresholds and the bright top edge

[Bright top edge and QP 50 guard](HCODEC-EDGE16.md) · ME 320 throughout, with frame-by-frame reconstruction checks.

[中文](HCODEC-ORDINARY-SWEEP.zh-CN.md) · [Previous test](HCODEC-ALLP320.md) · [Candidate](hcodec-ordinary-sweep/ordinary.patch) · [Reproduction](hcodec-ordinary-sweep/README.md) · [Statistics](hcodec-ordinary-sweep/summary.json)

**None of the five settings sustained 60 fps while eliminating the bright edge and reducing bitrate.** Chrome presented 59.89 and 59.82 fps at 320. About 5.1% of ordinary P calls still missed their deadline. At 288, text contrast, latency, low scores and bandwidth showed no advantage. At 192 the measured window was clean, but presentation fell to 52.34 fps. Keep 320 as a speed reference. All changes remain experimental and off by default.

![Ordinary P timing, Chrome presentation and low scores across P1 to P60](hcodec-ordinary-sweep/sweep.svg)

## Controlled comparison

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub. The [same 12 synthetic desktop frames](hcodec-tail320/scene.bin.gz) contain small text, a dark static top margin and moving bars. Replay was 1920×1080 MJPEG 4:2:2 at 60 fps, using physical VDEC, HCODEC and Windows Chrome 159 WebRTC for about 64 seconds per arm. No capture stream was opened. Order was 320 A → 192, 256 → 224, 288 → 320 B. Only 320 was repeated. Input drops and decoder scheduling can change the exact sequence reaching the encoder.

- P1 is the first predicted frame after a keyframe. It kept `p1_step2_sad=320`. The same module changed only the low 12 bits of the step-2 SAD field for ordinary three-plane YUV420 P pictures through `ordinary_step2_sad`. Zero disables the override. Readback and counts confirmed 21,773 ordinary writes. IDR and P1-specific macroblock, skip and QP controls stayed unchanged.
- VDEC PSCALE mode 3, two CPU workers, original luma, DMA-BUF input, vmalloc CAPTURE, eight-frame RTP queue, 1150-byte payload limit and normal scheduling. Target 3 Mbps, GOP 240, startup protection 38, periodic cap 34, forced cap 32 with guard floor 40, one retry at 44 for the known stall, no P1 QP transition. Scheduled keys every 90 encoded pictures from 720 through 3600.
- All six runs copied synthetic output to temporary RAM storage before transmission, bounded at 64 MiB per arm. This adds measurement cost. Compare within this sweep. Latency excludes USB capture, display scanout and control input.

## Encoding and playback

Indices 720–2075 include 1,324 ordinary P pictures per arm. Hardware time spans command entry to IRQ entry. Full call time includes submission, wait, copy and requeue. Times in ms. Deadlines use the unrounded 1/60 second.

| ME | HW mean | Call mean | P95 | P99 | Late / 1324 | QP |
|---|---|---|---|---|---|---|
| 192 | 18.571 | 19.091 | 19.525 | 21.154 | 1324 | 50.995 |
| 224 | 17.645 | 18.155 | 18.530 | 20.001 | 1324 | 51.000 |
| 256 | 16.704 | 17.215 | 17.669 | 19.312 | 1317 | 50.995 |
| 288 | 16.008 | 16.507 | 16.888 | 18.399 | 189 | 50.987 |
| 320 A | 15.676 | 16.235 | 16.669 | 18.517 | 68 | 50.998 |
| 320 B | 15.653 | 16.204 | 16.675 | 18.653 | 68 | 50.995 |

Chrome fps uses the actual presentation counter. P50 and P95 estimate milliseconds from replay timestamp to expected browser display, with clock alignment. Rates are whole-run encoded H.264 and received Chrome Mbps. Input loss counts replay frames that never reached encoded output.

| ME | Encoded fps | Chrome fps | P50 / P95 | H.264 / RX | Input loss |
|---|---|---|---|---|---|
| 192 | 53.13 | 52.34 | 117.6 / 126.6 | 3.825 / 3.815 | 11.48% |
| 224 | 55.50 | 54.99 | 118.2 / 123.0 | 4.026 / 4.015 | 7.52% |
| 256 | 58.08 | 57.85 | 109.8 / 117.4 | 4.265 / 4.293 | 3.22% |
| 288 | 59.77 | 59.69 | 93.4 / 106.1 | 4.412 / 4.431 | 0.41% |
| 320 A | 59.92 | 59.89 | 90.3 / 97.5 | 4.409 / 4.450 | 0.16% |
| 320 B | 59.88 | 59.82 | 93.4 / 102.1 | 4.382 / 4.406 | 0.23% |

QP reached 51 on 7,921 of 7,944 ordinary P pictures. The lower bitrate at 192 came with lower throughput. Every setting exceeded the target. Variation between 320 runs limits conclusions from small differences.

## Continuous P1 through P60 quality

Indices 720–2159 cover 16 complete refresh cycles per run. Each cycle includes IDR and P1 through P89, giving 960 P1–P60 pictures per run. Matching used timestamps, packet sizes and unique JPEG lengths. Chrome WebCodecs replayed the pre-transmission stream. Both acceleration preferences produced identical measured values, though preferences cannot establish the actual physical backend. Across 190 matched live samples, the largest PSNR discrepancy was below 0.063 dB.

We used 8×8 luma tiles at 32-pixel spacing, 130,560 pixels per frame. PSNR columns show pooled error, median and minimum in dB. Text contrast is the signed retention of 6,302 fixed horizontal luma gradients in the outer static text columns, a proxy for sharpness with no direct legibility guarantee. SSIM uses the same grid with FFmpeg CPU optimizations disabled. Low means PSNR below 20 dB. Bright means peak luma above 200 on the dark first row. These counts can differ.

| ME | PSNR pooled / median / min | SSIM | Text | Low / 960 | Bright / 960 |
|---|---|---|---|---|---|
| 192 | 25.59 / 25.58 / 25.06 | 0.9468 | 77.25% | 0 | 0 |
| 224 | 24.00 / 25.54 / 16.45 | 0.9441 | 77.22% | 63 | 130 |
| 256 | 23.40 / 25.49 / 16.32 | 0.9437 | 77.15% | 98 | 107 |
| 288 | 22.27 / 25.49 / 16.39 | 0.9417 | 77.19% | 152 | 194 |
| 320 A | 24.50 / 25.60 / 16.56 | 0.9452 | 77.50% | 51 | 92 |
| 320 B | 23.09 / 25.52 / 16.41 | 0.9424 | 77.39% | 120 | 128 |

## Where low scores begin

1. **Earlier sampling favored P30.** Among 8,640 pictures, 925 scored below 20 dB. The bright edge began at various positions from P1 to P80 in 20 of 96 cycles, then persisted through P89. Every subsequent observed IDR cleared it. P30 can fall inside an existing episode. Previous runs lack continuous streams for retrospective attribution.
2. **The top edge dominates.** At least 78.4% of sampled squared error in every low frame came from the first eight rows. Excluding only those tiles for diagnosis raised the worst score to 24.29 dB. All primary scores include them. In 320 A at frame 1379, P29, a bright region appeared near x=208. First-row peak luma jumped from 32 to 255. The score fell below 20 dB at P32.
3. **Onset blocks were intra-coded.** All 20 onsets came from CPU-decoded pictures at QP 51. Sixteen followed VDEC, four followed CPU. Grouping row zero into 16-pixel cells with mean luma above 80 at onset gave 485 bright cells. FFmpeg labeled all corresponding macroblocks intra, zero skip. PyAV exported no motion vectors for them. The first affected column was 12–14, zero based. One episode started at P1 itself. Ordinary ME alone cannot account for every onset.
4. **Decoder implementation matters.** The pre-transmission stream reproduces the edge, ruling out a purely network or browser timing issue. At 288, default FFmpeg 7.1 flagged 189 low frames versus Chrome's 281. With `-cpuflags 0`, low-score classification agreed with Chrome across all six runs and maximum PSNR difference stayed below 0.033 dB. PyAV independently matched Chrome's peak first-row luma and top tile error.
5. **The first divergent stage remains open.** The data cannot distinguish CPU output surfaces, DMA synchronization, intra prediction and residuals, or reference reconstruction. Hold 320 and the synthetic sequence fixed next. Compare top-edge checksums after CPU writes, before HCODEC submission and after local reconstruction against decoded blocks before changing another threshold.

## Stability and recovery

22,215 frames encoded. No encoding errors, retries, kernel warnings, CMA allocation failures, RTP queue drops, reported packet loss or freezes. Peak temperature 57 °C. Sampled free CMA reached about 0.56 MiB, a concern for longer tests. Each pair restored stock meson_vdec and removed the candidate encoder. Temporary probes and N1 files were cleaned. Capture remained MJPEG 1080p30. OneKVM 0.2.9 passed its health check with unchanged start time and zero restarts. No service, kernel, DTB or boot configuration changed. These short synthetic runs do not establish long-term live capture stability.
