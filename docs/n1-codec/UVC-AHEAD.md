# Submitting one MJPEG frame ahead on GXL VDEC

[中文](UVC-AHEAD.zh-CN.md) · [Patch](uvc-ahead.patch) · [Offline tests and model](uvc-ahead-tests.tar.gz) · [Model output](uvc-ahead-model.json) · [Test log](uvc-ahead-offline.txt)

**[Pixel order and WebRTC replay](UVC-PIXEL-ORDER.md)** · Six software controls and five injected faults, with an emulated device backend.

**Off by default. No N1 run yet.** This engine experiment can submit the next JPEG to ESParser before the previous picture leaves VDEC. The original MMAP copy and [shared input](UVC-SHARED.md) can be tested separately. The kernel, firmware, OneKVM and console are unchanged. See the previous [1080p30 direct capture results](UVC-DIRECT.md) for hardware evidence.

## Motivation and limits

The previous worker prepared the next JPEG after parser completion but waited for the decoded picture before submitting it. The N1 driver releases compressed input when parsing finishes. A later MJPEG interrupt identifies the completed picture by firmware slot. The diagram shows a possible sequence of queue operations. Actual firmware concurrency remains unknown.

```mermaid
sequenceDiagram
    participant U as UVC
    participant P as ESParser
    participant D as VDEC
    participant H as HCODEC
    U->>P: JPEG A
    P->>D: A
    P-->>U: DQBUF OUTPUT A
    U->>P: JPEG B
    D-->>H: DQBUF CAPTURE A
    P->>D: B
    P-->>U: DQBUF OUTPUT B
    D-->>H: DQBUF CAPTURE B
```

[Two earlier 60 Hz direct runs](uvc-direct-v2.jsonl.gz) received 960 frames. Hardware decoded and encoded 599, with 361 superseded. VDEC took 16,017,836 µs in total, averaging 26.741 ms. Reaching 60 fps requires cutting or hiding about **10.07 ms** per frame. A separate [synthetic 4:2:2 desktop test](vdec-segments-1080p.jsonl) measured median parser entry to return at 0.834 ms and parser return to VDEC interrupt at 26.267 ms. Inputs differed. Early parser submission alone offers no evidence for 60 fps.

### Queueing model

These are **offline scenarios**. Assume 1,200 arrivals at exactly 60 Hz and a constant 26.741 ms service time. A short prefix may overlap the previous picture. Remaining work stays serial. Each submission selects the latest available frame. P95 spans modeled arrival to decoded picture, excluding HCODEC, network and browser. USB jitter, CMA pressure, timer precision and firmware stalls are absent.

| Assumed overlap | Policy | Modeled fps | Modeled P95 |
|---|---|---:|---:|
| 0 ms | Disabled | 37.396 | 42.546 ms |
| 0 ms | Immediate | 37.396 | 69.287 ms |
| 0.75 ms | Immediate | 38.473 | 67.827 ms |
| 0.75 ms | From 25 ms | 38.473 | 42.825 ms |
| 1.50 ms | Immediate | 39.615 | 66.340 ms |
| 1.50 ms | From 24 ms | 39.413 | 42.407 ms |

Without overlap, immediate submission just holds older pictures longer. Compare disabled and 25 ms first, then evaluate 24 ms and immediate. These scenarios establish no hardware gains in CPU, memory, quality, bandwidth or frame rate.

## Scheduling and guards

- Opt in with `--uvc-ahead-ms=N`, from 0 through 32. Zero selects immediate submission. Start timing at submission for the first job, or at the previous picture's completion for a job queued early. Finish the current picture first if ready. Without a valid pending JPEG no extra timer is armed. Polling uses milliseconds and is subject to scheduling jitter.
- Require hardware mode, 1920×1080 at 60 Hz, an inherited nonblocking camera descriptor and a limit of 1 to 1,200 frames. Allow up to two pictures in flight and one unreturned parser input. Match the input slot before reuse. The next parser completion may be collected after delivering the older picture. Drain the final ticket at the capture limit.
- Keep existing pools. Suppress early submission if two or more output leases are held downstream or two JPEGs together exceed 1.5 MiB. This leaves one of four output slots spare and 512 KiB of nominal headroom in the 2 MiB FIFO. Actual firmware free space is unknown.
- Check both input paths for JPEG start, baseline 4:2:2 sampling, scan header and end marker. Reject truncated samples before submission. Each picture has its own 250 ms deadline. Abort the ahead experiment on slot, timestamp or output errors. The driver assigns timestamps in FIFO order, so actual image order needs independent verification.
- `AHEAD` reports the gate in ms, early submissions, cumulative µs from early submission to previous picture dequeue, guard suppressions, successful pictures and a remaining-ticket flag. Overlap time does not measure saved time. Require a clean exit, balanced `INPUT` submissions and returns, consistent `UVC` gaps and drop counts, no remaining ticket and `DETACH 1` for shared input. Use completion counts and wall time for throughput because per-frame durations overlap.

## Offline validation

Run from this directory in Linux or WSL with the [cross-build environment](ARCHITECTURE.md). Use the [service source](n1-codec-source.tar.gz), [direct patch](uvc-direct.patch), [shared patch](uvc-shared-input.patch) and this patch in order. Only the four synthetic images from the [older diagnostic](vdec-queue-diagnostic-source.tar.gz) are needed. Its device scripts are never invoked. Service and test code retain AGPL-3.0-only.

```sh
mkdir engine-test ahead-test
tar xzf n1-codec-source.tar.gz -C engine-test
tar xzf uvc-ahead-tests.tar.gz -C ahead-test
python3 ahead-test/model.py uvc-direct-v2.jsonl.gz > reproduced.json
cmp reproduced.json uvc-ahead-model.json
cd engine-test
export GIT_CEILING_DIRECTORIES="$(dirname "$PWD")"
for patch in uvc-direct.patch uvc-shared-input.patch uvc-ahead.patch; do
    git apply --check --whitespace=error-all "../$patch" || exit 1
    git apply --whitespace=error-all "../$patch" || exit 1
done
N1_CODEC_TEST_WEBRTC=1 bash build-engine.sh
bash ../ahead-test/check.sh ../vdec-queue-diagnostic-source.tar.gz
```

The tests exercise descriptors, lifetimes and timestamps through mock V4L2 calls and memory files. Four synthetic 1080p JPEGs and truncated variants check header handling. Queue tests use 38-byte marker samples without hardware decoding. In the normal immediate case, each 120-input run rejected one invalid sample and returned all 119 submissions, including 118 submitted early. With two held leases the early count was zero. Tests also cover simultaneous readiness, timed triggering, disabled mode, timestamp reordering, incorrect input completion and output errors.

Once device testing is authorized, first verify image order with distinguishable synthetic frames. Then compare live runs within the same input path. Use exclusive access, verified modules, an external timeout and restoration checks. Stop on failure and restore the original modules and 1080p30. Compare MMAP runs first and evaluate shared input separately to isolate the scheduling effect.
