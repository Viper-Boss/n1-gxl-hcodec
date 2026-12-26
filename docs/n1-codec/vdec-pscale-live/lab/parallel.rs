use std::fs::File;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{
    channel, sync_channel, Receiver, Sender, SyncSender, TryRecvError, TrySendError,
};
use std::sync::Arc;
use std::thread::{Builder, JoinHandle};
use std::time::Instant;

use v4l2r::memory::DmaBufHandle;

use crate::mailbox::Mailbox;
use crate::mjpeg_h264_dmabuf::{
    decoder_plane_sizes, DmaH264Encoder, DmaPlanes, EncodeTimings, MAX_CONSECUTIVE_FRAME_ERRORS,
};
use crate::mjpeg_v4l2::{queue_buffer, V4l2MjpegDecoder, CAPTURE};
use crate::protocol::Jpeg;
use crate::software::{open_heap, SoftwareBuffer, YuvDecoder};
use crate::{AppError, EncodedFrame, Metrics, Options, Result};

const BUFFERS_PER_CPU_WORKER: usize = 2;

/// Only the decode worker issues tokens. Other threads can only drop them.
pub(super) struct CaptureWindow {
    owner: Arc<()>,
    capacity: usize,
}

pub(super) struct CaptureToken {
    _owner: Arc<()>,
}

impl CaptureWindow {
    fn held(&self) -> usize {
        Arc::strong_count(&self.owner) - 1
    }

    pub(super) fn new(slots: usize, reserve_one: bool) -> Self {
        Self {
            owner: Arc::new(()),
            capacity: slots.saturating_sub(usize::from(reserve_one)),
        }
    }

    pub(super) fn retain(&mut self) -> Option<CaptureToken> {
        let held = self.held();
        (held < self.capacity).then(|| CaptureToken {
            _owner: self.owner.clone(),
        })
    }
}

struct CaptureLease {
    device: Arc<File>,
    index: u32,
    // Dropped after the capture buffer has been queued back to the driver.
    token: Option<CaptureToken>,
}

impl Drop for CaptureLease {
    fn drop(&mut self) {
        let _ = queue_buffer(&self.device, CAPTURE, self.index, &[0, 0, 0]);
    }
}

struct SoftwareLease {
    storage: Option<(u32, SoftwareBuffer)>,
    pool: SyncSender<(u32, SoftwareBuffer)>,
}

impl Drop for SoftwareLease {
    fn drop(&mut self) {
        if let Some(buffer) = self.storage.take() {
            let _ = self.pool.try_send(buffer);
        }
    }
}

enum FrameStorage {
    Hardware {
        planes: DmaPlanes,
        _lease: CaptureLease,
    },
    Software(SoftwareLease),
}

struct Decoded {
    storage: FrameStorage,
    bytes: [usize; 3],
    pts: i64,
    jpeg_bytes: usize,
    slot: u32,
}

impl Decoded {
    fn planes(&self) -> &[DmaBufHandle<File>] {
        match &self.storage {
            FrameStorage::Hardware { planes, .. } => planes,
            FrameStorage::Software(lease) => &lease.storage.as_ref().unwrap().1.planes,
        }
    }
}

enum Decoder {
    Hardware {
        codec: V4l2MjpegDecoder,
        device: Arc<File>,
        planes: Vec<DmaPlanes>,
    },
    Software {
        yuv: Arc<YuvDecoder>,
        pool: SyncSender<(u32, SoftwareBuffer)>,
        available: Receiver<(u32, SoftwareBuffer)>,
        sizes: [usize; 3],
    },
}

impl Decoder {
    fn decode(&mut self, frame: Jpeg) -> Result<Option<Decoded>> {
        let pts = frame.pts_ms;
        let jpeg_bytes = frame.data.len();
        match self {
            Self::Hardware {
                codec,
                device,
                planes,
            } => {
                let Some(decoded) = codec.decode_frame(&frame.data)? else {
                    return Ok(None);
                };
                let index = decoded.index();
                let lease = CaptureLease {
                    device: device.clone(),
                    index,
                    token: None,
                };
                let dma = planes
                    .get(index as usize)
                    .cloned()
                    .ok_or_else(|| error("invalid VDEC buffer index"))?;
                let bytes = decoder_plane_sizes(&decoded)?;
                Ok(Some(Decoded {
                        jpeg_bytes,
                    storage: FrameStorage::Hardware {
                        planes: dma,
                        _lease: lease,
                    },
                    bytes,
                    pts,
                    slot: index,
                }))
            }
            Self::Software {
                yuv,
                pool,
                available,
                sizes,
            } => {
                let Ok(buffer) = available.try_recv() else {
                    return Ok(None);
                };
                let slot = buffer.0;
                let mut lease = SoftwareLease {
                    storage: Some(buffer),
                    pool: pool.clone(),
                };
                if !lease.storage.as_mut().unwrap().1.decode(yuv, &frame.data)? {
                    return Ok(None);
                }
                Ok(Some(Decoded {
                        jpeg_bytes,
                    storage: FrameStorage::Software(lease),
                    bytes: *sizes,
                    pts,
                    slot,
                }))
            }
        }
    }
}

struct Worker {
    jobs: Option<SyncSender<Jpeg>>,
    busy: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl Worker {
    fn start(
        mut decoder: Decoder,
        id: usize,
        output: Sender<Result<Option<Decoded>>>,
        mailbox: Arc<Mailbox>,
        metrics: Arc<Metrics>,
    ) -> Result<Self> {
        let (jobs, pending) = sync_channel(1);
        let busy = Arc::new(AtomicBool::new(false));
        let worker_busy = busy.clone();
        let hardware = matches!(decoder, Decoder::Hardware { .. });
        let reserve = std::env::var("N1_BENCH_RESERVE").as_deref() == Ok("1");
        let mut window = match &decoder {
            Decoder::Hardware { planes, .. } => Some(CaptureWindow::new(planes.len(), reserve)),
            Decoder::Software { .. } => None,
        };
        let thread = Builder::new()
            .name(if hardware {
                "gxl-vdec".into()
            } else {
                format!("mjpeg-cpu-{id}")
            })
            .spawn(move || {
                let mut rejected = 0;
                while let Ok(frame) = pending.recv() {
                    if let Some(window) = &window {
                        metrics.max_held_at_submit.fetch_max(window.held() as u64, Ordering::Relaxed);
                    }
                    let wall = Instant::now();
                    let cpu = if hardware { 0 } else { thread_cpu_us() };
                    let mut result = decoder.decode(frame);
                    if hardware && matches!(result, Ok(None)) {
                        rejected += 1;
                        if rejected >= MAX_CONSECUTIVE_FRAME_ERRORS {
                            result = Err(error("VDEC rejected three JPEG frames"));
                        }
                    } else {
                        rejected = 0;
                    }
                    if matches!(result, Ok(Some(_))) {
                        if hardware {
                            metrics.decode.record(wall.elapsed());
                        } else {
                            metrics.record_cpu_decode(
                                id,
                                wall.elapsed(),
                                thread_cpu_us().saturating_sub(cpu),
                            );
                        }
                    }
                    // At saturation return only the newly decoded, unsubmitted
                    // frame. Never reclaim a surface already sent to HCODEC.
                    if let (Some(window), Ok(Some(decoded))) = (&mut window, &mut result) {
                        if let FrameStorage::Hardware { _lease, .. } = &mut decoded.storage {
                            _lease.token = window.retain();
                            if _lease.token.is_none() {
                                metrics.reserve_drops.fetch_add(1, Ordering::Relaxed);
                                result = Ok(None);
                            }
                        }
                    }
                    let failed = result.is_err();
                    if output.send(result).is_err() {
                        break;
                    }
                    if !failed {
                        worker_busy.store(false, Ordering::Release);
                    }
                    mailbox.output_ready();
                    if failed {
                        break;
                    }
                }
            })
            .map_err(|cause| error(cause.to_string()))?;
        Ok(Self {
            jobs: Some(jobs),
            busy,
            thread: Some(thread),
        })
    }

    fn dispatch(&self, frame: Jpeg) -> std::result::Result<(), Jpeg> {
        let Some(jobs) = &self.jobs else {
            return Err(frame);
        };
        if self.busy.swap(true, Ordering::AcqRel) {
            return Err(frame);
        }
        match jobs.try_send(frame) {
            Ok(()) => Ok(()),
            Err(TrySendError::Full(frame) | TrySendError::Disconnected(frame)) => {
                self.busy.store(false, Ordering::Release);
                Err(frame)
            }
        }
    }
}

struct EncodeWorker {
    jobs: Option<SyncSender<Decoded>>,
    completed: Receiver<Result<Option<EncodedFrame>>>,
    thread: Option<JoinHandle<()>>,
}

impl EncodeWorker {
    fn start(
        mut encoder: DmaH264Encoder,
        mailbox: Arc<Mailbox>,
        metrics: Arc<Metrics>,
    ) -> Result<Self> {
        let (jobs, pending) = sync_channel::<Decoded>(1);
        let (output, completed) = channel();
        let thread = Builder::new()
            .name("v4l2-h264-encoder".into())
            .spawn(move || {
                let mut want_key = true;
                let mut failures = 0;
                while let Ok(frame) = pending.recv() {
                    let started = Instant::now();
                    let mut timing = EncodeTimings::default();
                    let mut result = encoder.encode_planes(
                        frame.planes(),
                        frame.bytes,
                        frame.pts,
                        want_key,
                        frame.slot,
                        &mut timing,
                    );
                    match result {
                        Ok(Some(ref packet)) => {
                            let elapsed = started.elapsed();
                            metrics.encode.record(elapsed);
                            let origin = match &frame.storage {
                                FrameStorage::Hardware { .. } => "V",
                                FrameStorage::Software(_) => "C",
                            };
                            timing.report(origin, packet.key, packet.data.len(), elapsed);
                            eprintln!("INPUT {} {}", frame.pts, frame.jpeg_bytes);
                            metrics.encode_submit.record(timing.submit);
                            metrics.encode_wait.record(timing.wait);
                            failures = 0;
                            want_key = false;
                        }
                        Ok(None) => {
                            metrics.encode_errors.fetch_add(1, Ordering::Relaxed);
                            failures += 1;
                            want_key = true;
                            if failures >= MAX_CONSECUTIVE_FRAME_ERRORS {
                                result = Err(error("H.264 hardware rejected three frames"));
                            } else if let Err(cause) = encoder.recover_idr() {
                                result = Err(cause);
                            }
                        }
                        Err(_) => {}
                    }
                    let failed = result.is_err();
                    if failed {
                        // Stream off before the current DMA buffer is returned to its producer.
                        drop(encoder);
                        drop(frame);
                        let _ = output.send(result);
                        mailbox.output_ready();
                        return;
                    }
                    drop(frame);
                    if output.send(result).is_err() {
                        return;
                    }
                    mailbox.output_ready();
                }
            })
            .map_err(|cause| error(cause.to_string()))?;
        Ok(Self {
            jobs: Some(jobs),
            completed,
            thread: Some(thread),
        })
    }
}

impl Drop for EncodeWorker {
    fn drop(&mut self) {
        self.jobs.take();
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

pub(super) struct ParallelMjpegH264 {
    encoder: Option<EncodeWorker>,
    workers: Vec<Worker>,
    results: Receiver<Result<Option<Decoded>>>,
    has_hardware: bool,
    next_cpu: usize,
    in_flight: usize,
    encoding: usize,
    ready: Option<Decoded>,
    last_pts: Option<i64>,
    metrics: Arc<Metrics>,
}

impl ParallelMjpegH264 {
    pub(super) fn open(
        options: &Options,
        decoder: Option<&Path>,
        mailbox: Arc<Mailbox>,
        metrics: Arc<Metrics>,
    ) -> Result<Self> {
        let hardware = decoder
            .map(|path| V4l2MjpegDecoder::open_for_dma(path, options.size))
            .transpose()?;
        let encoder = DmaH264Encoder::open(
            hardware.as_ref(),
            &options.encoder,
            options.size,
            options.fps,
            options.kbps,
            options.fps,
            options.full_range,
            options
                .reuse_dma_imports
                .then_some(options.cpu_count() * BUFFERS_PER_CPU_WORKER),
        )?;
        let (send, results) = channel();
        let has_hardware = hardware.is_some();
        let mut pipeline = Self {
            encoder: None,
            workers: Vec::new(),
            results,
            has_hardware,
            next_cpu: 0,
            in_flight: 0,
            encoding: 0,
            ready: None,
            last_pts: None,
            metrics: metrics.clone(),
        };
        if let Some(codec) = hardware {
            let device = Arc::new(codec.release_handle()?);
            let worker = Decoder::Hardware {
                codec,
                device,
                planes: encoder.sources.clone(),
            };
            pipeline.workers.push(Worker::start(
                worker,
                0,
                send.clone(),
                mailbox.clone(),
                metrics.clone(),
            )?);
        }
        if options.cpu_count() != 0 {
            let heap = open_heap(&options.heap)?;
            let yuv = Arc::new(YuvDecoder::open()?);
            for id in 0..options.cpu_count() {
                let (pool, available) = sync_channel(BUFFERS_PER_CPU_WORKER);
                for index in 0..BUFFERS_PER_CPU_WORKER {
                    let buffer = SoftwareBuffer::allocate(
                        &heap,
                        encoder.sizes,
                        encoder.strides,
                        options.size,
                    )?;
                    let slot = encoder.sources.len() + id * BUFFERS_PER_CPU_WORKER + index;
                    pool.send((slot as u32, buffer))
                        .map_err(|_| error("software plane pool closed"))?;
                }
                let worker = Decoder::Software {
                    yuv: yuv.clone(),
                    pool,
                    available,
                    sizes: encoder.sizes,
                };
                pipeline.workers.push(Worker::start(
                    worker,
                    id,
                    send.clone(),
                    mailbox.clone(),
                    metrics.clone(),
                )?);
            }
        }
        pipeline.encoder = Some(EncodeWorker::start(encoder, mailbox, metrics)?);
        Ok(pipeline)
    }

    pub(super) fn submit(&mut self, mut frame: Jpeg) {
        let first_cpu = usize::from(self.has_hardware);
        if self.has_hardware && self.workers.len() == 1 {
            // Keep one compressed frame pending to absorb small UVC timing
            // variations. Encoder completions can now drain while VDEC runs.
            let jobs = self.workers[0].jobs.as_ref().unwrap();
            if jobs.try_send(frame).is_ok() {
                self.in_flight += 1;
            } else {
                self.metrics.scheduler_drops.fetch_add(1, Ordering::Relaxed);
            }
            return;
        }
        if self.has_hardware {
            match self.workers[0].dispatch(frame) {
                Ok(()) => {
                    self.in_flight += 1;
                    return;
                }
                Err(unsent) => frame = unsent,
            }
        }
        let cpus = &self.workers[first_cpu..];
        for offset in 0..cpus.len() {
            let index = (self.next_cpu + offset) % cpus.len();
            match cpus[index].dispatch(frame) {
                Ok(()) => {
                    self.next_cpu = (index + 1) % cpus.len();
                    self.in_flight += 1;
                    return;
                }
                Err(unsent) => frame = unsent,
            }
        }
        self.metrics.scheduler_drops.fetch_add(1, Ordering::Relaxed);
    }

    pub(super) fn has_pending(&self) -> bool {
        self.in_flight != 0 || self.encoding != 0 || self.ready.is_some()
    }

    pub(super) fn drain(&mut self) -> Result<Vec<EncodedFrame>> {
        let encoder = self.encoder.as_ref().unwrap();
        let mut encoded = Vec::new();
        loop {
            match encoder.completed.try_recv() {
                Ok(result) => {
                    self.encoding -= 1;
                    encoded.extend(result?);
                }
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => return Err(error("H.264 worker stopped")),
            }
        }
        while let Ok(result) = self.results.try_recv() {
            self.in_flight -= 1;
            let Some(frame) = result? else {
                self.metrics.decode_drops.fetch_add(1, Ordering::Relaxed);
                continue;
            };
            let previous_pts = self.ready.as_ref().map(|value| value.pts).or(self.last_pts);
            if previous_pts.is_some_and(|pts| frame.pts <= pts) {
                self.metrics.ready_drops.fetch_add(1, Ordering::Relaxed);
                continue;
            }
            if self.ready.replace(frame).is_some() {
                self.metrics.ready_drops.fetch_add(1, Ordering::Relaxed);
            }
        }
        if let Some(frame) = self.ready.take() {
            let pts = frame.pts;
            match encoder.jobs.as_ref().unwrap().try_send(frame) {
                Ok(()) => {
                    self.last_pts = Some(pts);
                    self.encoding += 1;
                    self.metrics.submitted.fetch_add(1, Ordering::Relaxed);
                }
                Err(TrySendError::Full(frame)) => self.ready = Some(frame),
                Err(TrySendError::Disconnected(_)) => return Err(error("H.264 worker stopped")),
            }
        }
        Ok(encoded)
    }
}

impl Drop for ParallelMjpegH264 {
    fn drop(&mut self) {
        self.encoder.take();
        self.ready.take();
        for worker in &mut self.workers {
            worker.jobs.take();
        }
        for worker in &mut self.workers {
            if let Some(thread) = worker.thread.take() {
                let _ = thread.join();
            }
        }
        loop {
            match self.results.try_recv() {
                Ok(result) => drop(result),
                Err(TryRecvError::Empty | TryRecvError::Disconnected) => break,
            }
        }
    }
}

pub(super) fn thread_cpu_us() -> u64 {
    let mut time = libc::timespec {
        tv_sec: 0,
        tv_nsec: 0,
    };
    if unsafe { libc::clock_gettime(libc::CLOCK_THREAD_CPUTIME_ID, &mut time) } != 0 {
        return 0;
    }
    time.tv_sec as u64 * 1_000_000 + time.tv_nsec as u64 / 1_000
}

fn error(message: impl Into<String>) -> AppError {
    AppError::VideoError(message.into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reserve_reopens_only_when_a_capture_lease_is_released() {
        let mut window = CaptureWindow::new(4, true);
        let mut held: Vec<_> = (0..3).map(|_| window.retain().unwrap()).collect();
        assert!(window.retain().is_none());
        drop(held.pop());
        held.push(window.retain().unwrap());
        assert!(window.retain().is_none());
        let mut control = CaptureWindow::new(4, false);
        let all: Vec<_> = (0..4).map(|_| control.retain().unwrap()).collect();
        assert!(control.retain().is_none());
        drop(all);
    }

    #[test]
    fn hardware_only_allows_one_pending_frame_and_never_uses_cpu() {
        let (jobs, input) = sync_channel(1);
        let worker = Worker {
            jobs: Some(jobs),
            busy: Arc::new(AtomicBool::new(true)),
            thread: None,
        };
        let (_send, results) = channel();
        let mut pipeline = ParallelMjpegH264 {
            encoder: None,
            workers: vec![worker],
            results,
            has_hardware: true,
            next_cpu: 0,
            in_flight: 1,
            encoding: 0,
            ready: None,
            last_pts: None,
            metrics: Arc::new(Metrics::default()),
        };
        for pts_ms in 1..=2 {
            pipeline.submit(Jpeg {
                pts_ms,
                data: vec![],
            });
        }
        assert_eq!(input.try_recv().unwrap().pts_ms, 1);
        assert_eq!(pipeline.in_flight, 2);
        assert_eq!(pipeline.metrics.scheduler_drops.load(Ordering::Relaxed), 1);
        assert_eq!(pipeline.workers.len() - 1, 0);
    }

    #[test]
    fn hardware_is_preferred_and_busy_frames_spread_across_cpu_workers() {
        let mut receivers = Vec::new();
        let workers = (0..3)
            .map(|_| {
                let (jobs, input) = sync_channel(1);
                receivers.push(input);
                Worker {
                    jobs: Some(jobs),
                    busy: Arc::new(AtomicBool::new(false)),
                    thread: None,
                }
            })
            .collect();
        let (_send, results) = channel();
        let mut pipeline = ParallelMjpegH264 {
            encoder: None,
            workers,
            results,
            has_hardware: true,
            next_cpu: 0,
            in_flight: 0,
            encoding: 0,
            ready: None,
            last_pts: None,
            metrics: Arc::new(Metrics::default()),
        };
        for pts_ms in 1..=4 {
            pipeline.submit(Jpeg {
                pts_ms,
                data: vec![],
            });
        }
        for (index, input) in receivers.iter().enumerate() {
            assert_eq!(input.try_recv().unwrap().pts_ms, index as i64 + 1);
        }
        assert_eq!(pipeline.in_flight, 3);
        assert_eq!(pipeline.metrics.scheduler_drops.load(Ordering::Relaxed), 1);
        pipeline.workers[0].busy.store(false, Ordering::Release);
        pipeline.submit(Jpeg {
            pts_ms: 5,
            data: vec![],
        });
        assert_eq!(receivers[0].try_recv().unwrap().pts_ms, 5);
    }
}
