use std::fs::File;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{
    channel, sync_channel, Receiver, Sender, SyncSender, TryRecvError, TrySendError,
};
use std::sync::{Arc, Mutex};
use std::thread::{Builder, JoinHandle};
use std::time::Instant;

use v4l2r::memory::DmaBufHandle;

use crate::assist::Tickets;
use crate::latest::Latest;
use crate::mailbox::Mailbox;
use crate::mjpeg_h264_dmabuf::{
    decoder_plane_sizes, DmaH264Encoder, DmaPlanes, MAX_CONSECUTIVE_FRAME_ERRORS,
};
use crate::mjpeg_v4l2::{queue_buffer, V4l2MjpegDecoder, CAPTURE, COMPACT_JPEG};
use crate::protocol::Jpeg;
use crate::software::{open_heap, SoftwareBuffer, YuvDecoder};
use crate::{AppError, EncodedFrame, Metrics, Options, Result};

const BUFFERS_PER_CPU_WORKER: usize = 2;

struct CaptureLease {
    notify: Option<Arc<Mailbox>>,
    device: Arc<File>,
    index: u32,
}

impl Drop for CaptureLease {
    fn drop(&mut self) {
        if let Err(err) = queue_buffer(&self.device, CAPTURE, self.index, &[0, 0, 0]) {
            if let Some(mailbox) = &self.notify {
                let cause = format!("VDEC return failed for slot {}: {err}", self.index);
                crate::fault::note("vdec_return", &cause);
                mailbox.finish(Some(std::io::Error::other(cause)));
            }
        }
    }
}

type PlaneSlot = (u32, SoftwareBuffer);

// Keep three CPU surfaces in circulation, including the planes retained by
// HCODEC. A worker may be idle before its last buffer has left the encoder.
// The dispatcher is the only borrower in enhanced mode. Releases happen on
// any thread. The mutex never covers JPEG decoding or a V4L2 operation.
type SharedSlots<T> = Arc<Mutex<std::collections::VecDeque<T>>>;
type SoftwareLease = SlotLease<PlaneSlot>;
type DecodeJob = (Jpeg, Option<SoftwareLease>);

struct SlotLease<T> {
    storage: Option<T>,
    pool: SharedSlots<T>,
}

impl<T> SlotLease<T> {
    fn checkout(pool: &SharedSlots<T>) -> Option<Self> {
        let value = pool.lock().unwrap().pop_front()?;
        Some(Self {
            storage: Some(value),
            pool: Arc::clone(pool),
        })
    }
}

impl<T> Drop for SlotLease<T> {
    fn drop(&mut self) {
        if let Some(slot) = self.storage.take() {
            self.pool.lock().unwrap().push_back(slot);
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
    jpeg_size: usize,
    received: Option<Instant>,
    storage: FrameStorage,
    bytes: [usize; 3],
    pts: i64,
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
        pool: SharedSlots<PlaneSlot>,
        sizes: [usize; 3],
    },
}

impl Decoder {
    fn capture(
        &mut self,
        camera: &mut crate::direct::Camera,
        metrics: &Metrics,
    ) -> Result<Option<Decoded>> {
        let Self::Hardware {
            codec,
            device,
            planes,
        } = self
        else {
            return Err(error("direct input requires VDEC"));
        };
        // The decoder owns one Arc. Each outstanding YUV lease owns one more.
        // Only this worker can create new leases during the following call.
        let held = Arc::strong_count(device).saturating_sub(1);
        let Some((pts, decoded)) = camera.decode(codec, metrics, held)? else {
            return Ok(None);
        };
        Self::wrap(device, planes, pts, decoded)
    }

    fn wrap(
        device: &Arc<File>,
        planes: &[DmaPlanes],
        pts: i64,
        decoded: v4l2r::ioctl::V4l2Buffer,
    ) -> Result<Option<Decoded>> {
        let index = decoded.index();
        let lease = CaptureLease {
            notify: None,
            device: device.clone(),
            index,
        };
        let dma = planes
            .get(index as usize)
            .cloned()
            .ok_or_else(|| error("invalid VDEC buffer index"))?;
        let bytes = decoder_plane_sizes(&decoded)?;
        Ok(Some(Decoded {
            jpeg_size: 0,
            received: None,
            storage: FrameStorage::Hardware {
                planes: dma,
                _lease: lease,
            },
            bytes,
            pts,
        }))
    }

    fn decode(&mut self, frame: Jpeg, reserved: Option<SoftwareLease>) -> Result<Option<Decoded>> {
        let pts = frame.pts_ms;
        match self {
            Self::Hardware {
                codec,
                device,
                planes,
            } => {
                let Some(decoded) = codec.decode_frame(&frame.data)? else {
                    return Ok(None);
                };
                let mut picture = Self::wrap(device, planes, pts, decoded)?;
                if let Some(picture) = &mut picture {
                    picture.jpeg_size = frame.data.len();
                }
                Ok(picture)
            }
            Self::Software { yuv, pool, sizes } => {
                let Some(mut lease) = reserved.or_else(|| SlotLease::checkout(pool)) else {
                    return Ok(None);
                };
                if !lease.storage.as_mut().unwrap().1.decode(yuv, &frame.data)? {
                    return Ok(None);
                }
                Ok(Some(Decoded {
                    jpeg_size: frame.data.len(),
                    received: None,
                    storage: FrameStorage::Software(lease),
                    bytes: *sizes,
                    pts,
                }))
            }
        }
    }
}

struct Worker {
    jobs: Option<SyncSender<DecodeJob>>,
    busy: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl Worker {
    fn camera_input(
        mut camera: crate::direct::Camera,
        mailbox: Arc<Mailbox>,
        metrics: Arc<Metrics>,
    ) -> Result<Self> {
        let (jobs, stop) = sync_channel(1);
        let thread = Builder::new()
            .name("uvc-input".into())
            .spawn(move || {
                camera.cleanup_notice = Some(mailbox.clone());
                let mut run = || -> Result<()> {
                    while matches!(stop.try_recv(), Err(TryRecvError::Empty)) {
                        if camera.stop_requested().map_err(|e| error(e.to_string()))? {
                            break;
                        }
                        if let Some(frame) = camera.assisted_frame(&metrics)? {
                            mailbox.push(frame);
                        }
                    }
                    Ok(())
                };
                if let Err(err) = run() {
                    crate::fault::note("direct_input", &err);
                    mailbox.finish_after_drain(std::io::Error::other(err.to_string()));
                }
                drop(camera);
                mailbox.finish(None);
            })
            .map_err(|cause| error(cause.to_string()))?;
        Ok(Self {
            jobs: Some(jobs),
            busy: Arc::new(AtomicBool::new(false)),
            thread: Some(thread),
        })
    }

    fn capture(
        mut camera: crate::direct::Camera,
        latest: Option<Arc<Latest<Decoded>>>,
        mut decoder: Decoder,
        output: Sender<DecodeResult>,
        mailbox: Arc<Mailbox>,
        metrics: Arc<Metrics>,
    ) -> Result<Self> {
        // No JPEG jobs in this mode. Closing the channel requests shutdown.
        let (jobs, stop) = sync_channel(1);
        let thread = Builder::new()
            .name("uvc-vdec".into())
            .spawn(move || {
                camera.cleanup_notice = Some(mailbox.clone());
                let mut rejected = 0;
                while !camera.finished() && matches!(stop.try_recv(), Err(TryRecvError::Empty)) {
                    match camera.stop_requested() {
                        Ok(true) => break,
                        Ok(false) => {}
                        Err(err) => {
                            mailbox.finish_after_drain(err);
                            break;
                        }
                    }
                    let mut result = decoder.capture(&mut camera, &metrics);
                    if camera.stop_on_eof {
                        if let Ok(Some(frame)) = &mut result {
                            if let FrameStorage::Hardware { _lease, .. } = &mut frame.storage {
                                _lease.notify = Some(mailbox.clone());
                            }
                        }
                    }
                    if matches!(result, Ok(None)) {
                        rejected += 1;
                        if rejected >= MAX_CONSECUTIVE_FRAME_ERRORS {
                            result = Err(error("three consecutive invalid direct frames"));
                        }
                    } else {
                        rejected = 0;
                    }
                    if let Some(slot) = &latest {
                        match result {
                            Ok(Some(mut frame)) => {
                                if let FrameStorage::Hardware { _lease, .. } = &mut frame.storage {
                                    _lease.notify = Some(mailbox.clone());
                                }
                                match slot.offer(frame) {
                                    Ok(Some(old)) => {
                                        drop(old);
                                        metrics.ready_drops.fetch_add(1, Ordering::Relaxed);
                                    }
                                    Ok(None) => {}
                                    Err(_) => break,
                                }
                                continue;
                            }
                            Ok(None) => {
                                metrics.decode_drops.fetch_add(1, Ordering::Relaxed);
                                continue;
                            }
                            Err(_) => {
                                // Notify the main loop before closing the input. Otherwise
                                // encoder EOF can beat the decoder error to the mailbox.
                                let _ = output.send((true, result));
                                mailbox.output_ready();
                                slot.abort();
                                break;
                            }
                        }
                    }
                    let fatal = result.is_err();
                    if let Err(cause) = &result {
                        crate::fault::note("direct_input", cause);
                    }
                    if output.send((true, result)).is_err() {
                        return;
                    }
                    mailbox.output_ready();
                    if fatal {
                        break;
                    }
                }
                drop(camera);
                // With direct handoff the encoder owns EOF and drains the last slot.
                if let Some(slot) = latest {
                    slot.finish();
                } else {
                    mailbox.finish(None);
                }
                // VDEC must outlive every encoder lease, including the last one.
                let _ = stop.recv();
            })
            .map_err(|cause| error(cause.to_string()))?;
        Ok(Self {
            jobs: Some(jobs),
            busy: Arc::new(AtomicBool::new(false)),
            thread: Some(thread),
        })
    }

    fn start(
        mut decoder: Decoder,
        id: usize,
        output: Sender<DecodeResult>,
        mailbox: Arc<Mailbox>,
        metrics: Arc<Metrics>,
    ) -> Result<Self> {
        let (jobs, pending) = sync_channel::<DecodeJob>(1);
        let busy = Arc::new(AtomicBool::new(false));
        let worker_busy = busy.clone();
        let hardware = matches!(decoder, Decoder::Hardware { .. });
        let thread = Builder::new()
            .name(if hardware {
                "gxl-vdec".into()
            } else {
                format!("mjpeg-cpu-{id}")
            })
            .spawn(move || {
                if !hardware && metrics.tuned {
                    if let Err(err) = crate::scheduling::software() {
                        crate::fault::note("scheduling", &err);
                        mailbox.finish(Some(err));
                        return;
                    }
                }
                let mut rejected = 0;
                while let Ok((frame, slot)) = pending.recv() {
                    let wall = Instant::now();
                    let cpu = if hardware { 0 } else { thread_cpu_us() };
                    let received = frame.received;
                    let mut result = decoder.decode(frame, slot);
                    if let Ok(Some(decoded)) = &mut result {
                        decoded.received = Some(received);
                    }
                    if hardware && matches!(result, Ok(None)) {
                        rejected += 1;
                        if rejected >= MAX_CONSECUTIVE_FRAME_ERRORS {
                            result = Err(crate::fault::mark(
                                "vdec_rejected",
                                error("VDEC rejected three JPEG frames"),
                            ));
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
                    let failed = result.is_err();
                    if let Err(cause) = &result {
                        crate::fault::note("decoder", cause);
                    }
                    if output.send((hardware, result)).is_err() {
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

    fn dispatch(
        &self,
        frame: Jpeg,
        reserve: Option<&SharedSlots<PlaneSlot>>,
    ) -> std::result::Result<(), Jpeg> {
        let Some(jobs) = &self.jobs else {
            return Err(frame);
        };
        if self.busy.swap(true, Ordering::AcqRel) {
            return Err(frame);
        }
        let slot = reserve.and_then(SlotLease::checkout);
        if reserve.is_some() && slot.is_none() {
            self.busy.store(false, Ordering::Release);
            return Err(frame);
        }
        match jobs.try_send((frame, slot)) {
            Ok(()) => Ok(()),
            Err(TrySendError::Full((frame, _)) | TrySendError::Disconnected((frame, _))) => {
                self.busy.store(false, Ordering::Release);
                Err(frame)
            }
        }
    }
}

type Outcome = Result<Option<EncodedFrame>>;
enum CompletionSender {
    Normal(Sender<Outcome>),
    Bounded(SyncSender<Outcome>),
}
impl CompletionSender {
    fn send(
        &self,
        result: Outcome,
    ) -> std::result::Result<(), std::sync::mpsc::SendError<Outcome>> {
        match self {
            Self::Normal(tx) => tx.send(result),
            Self::Bounded(tx) => tx.send(result),
        }
    }
}

struct EncodeWorker {
    latest: Option<Arc<Latest<Decoded>>>,
    jobs: Option<SyncSender<Decoded>>,
    completed: Option<Receiver<Outcome>>,
    thread: Option<JoinHandle<()>>,
}

impl EncodeWorker {
    fn start(
        mut encoder: DmaH264Encoder,
        latest: Option<Arc<Latest<Decoded>>>,
        mailbox: Arc<Mailbox>,
        metrics: Arc<Metrics>,
    ) -> Result<Self> {
        let (jobs, pending) = sync_channel::<Decoded>(1);
        let (output, completed) = if latest.is_some() {
            // A stalled consumer must not grow an unbounded H.264 queue.
            let (tx, rx) = sync_channel(1);
            (CompletionSender::Bounded(tx), rx)
        } else {
            let (tx, rx) = channel();
            (CompletionSender::Normal(tx), rx)
        };
        let input = latest.clone();
        let thread = Builder::new()
            .name("v4l2-h264-encoder".into())
            .spawn(move || {
                let mut want_key = true;
                let mut last_request = crate::refresh::Gate::default();
                if metrics.tuned {
                    if let Err(err) = crate::scheduling::encoder() {
                        crate::fault::note("scheduling", &err);
                        mailbox.finish(Some(err));
                        return;
                    }
                    last_request.enable_budget(metrics.fps);
                }
                let mut failures = 0;
                let recv = || match &input {
                    None => pending.recv().ok(),
                    Some(slot) => slot.take(),
                };
                while let Some(frame) = recv() {
                    if input.is_some() {
                        metrics.submitted.fetch_add(1, Ordering::Relaxed);
                    }
                    let started = Instant::now();
                    let refresh = !want_key
                        && metrics
                            .refresh
                            .as_ref()
                            .is_some_and(|g| g.take(&mut last_request, started));
                    let mut parts = crate::timing::Parts::default();
                    let hint = encoder.set_jpeg_size(frame.jpeg_size);
                    let mut result = hint.and_then(|()| encoder.encode_planes(
                        match &frame.storage {
                            FrameStorage::Hardware { _lease, .. } => Some(_lease.index),
                            FrameStorage::Software(lease) if metrics.tuned => {
                                Some(lease.storage.as_ref().unwrap().0)
                            }
                            FrameStorage::Software(_) => None,
                        },
                        frame.planes(),
                        frame.bytes,
                        frame.pts,
                        want_key || refresh,
                        &mut parts,
                    ));
                    if refresh && matches!(&result, Ok(Some(f)) if f.key == 0) {
                        result = Err(error("HCODEC ignored requested keyframe"));
                    }
                    match result {
                        Ok(Some(ref packet)) => {
                            let elapsed = started.elapsed();
                            metrics.encode.record(elapsed);
                            parts.ingest_us =
                                frame.received.map(|t| crate::timing::us(t.elapsed()));
                            if metrics.tuned {
                                last_request.observe(packet.key != 0, packet.data.len());
                            }
                            metrics.timings.lock().unwrap().add(
                                metrics.fps,
                                packet.key != 0,
                                matches!(&frame.storage, FrameStorage::Software(_)),
                                packet.data.len(),
                                elapsed,
                                parts,
                            );
                            failures = 0;
                            want_key = false;
                        }
                        Ok(None) => {
                            metrics.encode_errors.fetch_add(1, Ordering::Relaxed);
                            failures += 1;
                            want_key = true;
                            if failures >= MAX_CONSECUTIVE_FRAME_ERRORS {
                                result = Err(crate::fault::mark(
                                    "hcodec_rejected",
                                    error("H.264 hardware rejected three frames"),
                                ));
                            } else if let Err(cause) = encoder.recover_idr() {
                                result = Err(cause);
                            }
                        }
                        Err(_) => {}
                    }
                    let failed = result.is_err();
                    if let Err(cause) = &result {
                        crate::fault::note("encoder", cause);
                    }
                    if failed {
                        // Stream off before the current DMA buffer is returned to its producer.
                        drop(encoder);
                        drop(frame);
                        if let Some(slot) = &input {
                            slot.abort();
                        }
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
                if input.is_some() {
                    mailbox.finish(None);
                }
            })
            .map_err(|cause| error(cause.to_string()))?;
        Ok(Self {
            latest,
            jobs: Some(jobs),
            completed: Some(completed),
            thread: Some(thread),
        })
    }
}

impl Drop for EncodeWorker {
    fn drop(&mut self) {
        if let Some(slot) = &self.latest {
            slot.abort();
        }
        // Disconnect before joining. A bounded sender may be waiting for room.
        self.completed.take();
        self.jobs.take();
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

/// Which decoder produced it, then the picture.
type DecodeResult = (bool, Result<Option<Decoded>>);

pub(super) struct ParallelMjpegH264 {
    encoder: Option<EncodeWorker>,
    workers: Vec<Worker>,
    results: Receiver<DecodeResult>,
    assist: Option<Tickets<Decoded>>,
    /// Ends the thread that waits to allocate the assist surface.
    surface: Option<(Sender<()>, JoinHandle<()>)>,
    has_hardware: bool,
    next_cpu: usize,
    shared_pool: Option<SharedSlots<PlaneSlot>>,
    camera_input: Option<Worker>,
    direct: bool,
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
        let latest = options.latest.then(|| Arc::new(Latest::new()));
        let shared = crate::shared_input::Layout::probe(options)?;
        let hardware = decoder
            .map(|path| V4l2MjpegDecoder::open_for_dma(path, options.size, shared, options.assist))
            .transpose()?;
        let encoder = DmaH264Encoder::open(
            hardware.as_ref(),
            &options.encoder,
            options.size,
            options.fps,
            options.kbps,
            options.fps * metrics.refresh.as_ref().map_or(1, |g| g.seconds),
            options.full_range,
            options.fixed_imports,
            options.tuned,
            options.assist,
            options.stop_on_eof.then(|| mailbox.clone()),
        )?;
        let (send, results) = channel();
        let has_hardware = hardware.is_some();
        let mut pipeline = Self {
            encoder: None,
            workers: Vec::new(),
            results,
            assist: options.assist.then(Tickets::new),
            surface: None,
            has_hardware,
            next_cpu: 0,
            shared_pool: None,
            camera_input: None,
            direct: options.camera.is_some() && !options.assist,
            in_flight: 0,
            encoding: 0,
            ready: None,
            last_pts: None,
            metrics: metrics.clone(),
        };
        if let Some(codec) = hardware {
            let device = Arc::new(codec.release_handle()?);
            let camera = options
                .camera
                .as_deref()
                .map(|path| crate::direct::Camera::open(path, options, &codec, shared))
                .transpose()?;
            let worker = Decoder::Hardware {
                codec,
                device,
                planes: encoder.sources.clone(),
            };
            let hw = if options.assist && camera.is_some() {
                pipeline.camera_input = Some(Worker::camera_input(
                    camera.unwrap(), mailbox.clone(), metrics.clone(),
                )?);
                Worker::start(worker, 0, send.clone(), mailbox.clone(), metrics.clone())?
            } else if let Some(camera) = camera {
                Worker::capture(
                    camera,
                    latest.clone(),
                    worker,
                    send.clone(),
                    mailbox.clone(),
                    metrics.clone(),
                )?
            } else {
                Worker::start(worker, 0, send.clone(), mailbox.clone(), metrics.clone())?
            };
            pipeline.workers.push(hw);
        }
        if options.assist {
            let yuv = Arc::new(YuvDecoder::open()?);
            let pool = SharedSlots::default();
            pipeline.shared_pool = Some(pool.clone());
            let index = encoder.sources.len() as u32;
            pipeline.surface = Some(surface_when_encoding(
                open_heap(&options.heap)?,
                (encoder.sizes, encoder.strides, options.size, index),
                pool.clone(),
                metrics.clone(),
            )?);
            let worker = Decoder::Software { yuv, pool, sizes: encoder.sizes };
            pipeline.workers.push(Worker::start(
                worker,
                0,
                send.clone(),
                mailbox.clone(),
                metrics.clone(),
            )?);
        } else if options.cpu_count() != 0 {
            let heap = open_heap(&options.heap)?;
            let yuv = Arc::new(YuvDecoder::open()?);
            // A slot travels with its buffer through decode, QBUF and dequeue.
            // Only pool checkout is locked. The two CPU decoders run in parallel.
            let (groups, count) = if options.tuned {
                (1, 3)
            } else {
                (options.cpu_count(), BUFFERS_PER_CPU_WORKER)
            };
            let mut pools = Vec::with_capacity(groups);
            for group in 0..groups {
                let mut slots = std::collections::VecDeque::with_capacity(count);
                for i in 0..count {
                    let buffer = SoftwareBuffer::allocate(
                        &heap,
                        encoder.sizes,
                        encoder.strides,
                        options.size,
                    )?;
                    let slot = (encoder.sources.len() + group * count + i) as u32;
                    slots.push_back((slot, buffer));
                }
                pools.push(Arc::new(Mutex::new(slots)));
            }
            if options.tuned {
                pipeline.shared_pool = Some(pools[0].clone());
            }
            for id in 0..options.cpu_count() {
                let pool = pools[if options.tuned { 0 } else { id }].clone();
                let worker = Decoder::Software {
                    yuv: yuv.clone(),
                    pool,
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
        pipeline.encoder = Some(EncodeWorker::start(encoder, latest, mailbox, metrics)?);
        Ok(pipeline)
    }

    fn submit_assisted(&mut self, frame: Jpeg) {
        let drops = &self.metrics.scheduler_drops;
        let tickets = self.assist.as_mut().unwrap();
        if self.last_pts.is_some_and(|pts| frame.pts_ms <= pts) {
            self.metrics.out_of_order.fetch_add(1, Ordering::Relaxed);
            drops.fetch_add(1, Ordering::Relaxed);
            return;
        }
        // VDEC would reject such a JPEG, and three in a row end the engine.
        let oversize = frame.data.len() > COMPACT_JPEG;
        if oversize {
            self.metrics.oversize.fetch_add(1, Ordering::Relaxed);
        }
        let route = if oversize {
            tickets.cpu_free().then_some(false)
        } else {
            tickets.route()
        };
        let slot = match route {
            Some(true) => None,
            Some(false) => self.shared_pool.as_ref().and_then(SlotLease::checkout),
            None => None,
        };
        let hardware = route == Some(true);
        if !hardware && slot.is_none() {
            drops.fetch_add(1, Ordering::Relaxed);
            return;
        }
        let wait_us = crate::timing::us(frame.received.elapsed());
        let pts = frame.pts_ms;
        // The tickets, not the workers' racy busy flags, grant a worker.
        let jobs = self.workers[usize::from(!hardware)].jobs.as_ref().unwrap();
        if jobs.try_send((frame, slot)).is_ok() {
            self.last_pts = Some(pts);
            tickets.submitted(hardware, wait_us);
            self.in_flight += 1;
        } else {
            drops.fetch_add(1, Ordering::Relaxed);
        }
    }

    pub(super) fn submit(&mut self, mut frame: Jpeg) {
        if self.assist.is_some() {
            return self.submit_assisted(frame);
        }
        let first_cpu = usize::from(self.has_hardware);
        if self.has_hardware && self.workers.len() == 1 {
            // Keep one compressed frame pending to absorb small UVC timing
            // variations. Encoder completions can now drain while VDEC runs.
            let jobs = self.workers[0].jobs.as_ref().unwrap();
            if jobs.try_send((frame, None)).is_ok() {
                self.in_flight += 1;
            } else {
                self.metrics.scheduler_drops.fetch_add(1, Ordering::Relaxed);
            }
            return;
        }
        if self.has_hardware {
            match self.workers[0].dispatch(frame, None) {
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
            match cpus[index].dispatch(frame, self.shared_pool.as_ref()) {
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

    pub(super) fn accepts_input(&self) -> bool {
        if let Some(tickets) = &self.assist {
            // Never hold another DMA lease while waiting for a completion.
            return match tickets.route() {
                Some(true) => true,
                Some(false) => self
                    .shared_pool
                    .as_ref()
                    .is_some_and(|p| !p.lock().unwrap().is_empty()),
                None => false,
            };
        }
        // Limit the event-driven defer to managed 1080p60. Keep the normal
        // hardware, software and direct-capture behaviors intact.
        !self.metrics.tuned
            || self.metrics.fps != 60
            || !self.has_hardware
            || self.workers.len() != 3
            || !self.workers[0].busy.load(Ordering::Acquire)
            || (self.workers[1..]
                .iter()
                .any(|w| !w.busy.load(Ordering::Acquire))
                && self
                    .shared_pool
                    .as_ref()
                    .is_none_or(|p| !p.lock().unwrap().is_empty()))
    }

    pub(super) fn has_pending(&self) -> bool {
        self.in_flight != 0
            || self.encoding != 0
            || self.ready.is_some()
            || self.assist.as_ref().is_some_and(|t| !t.is_empty())
    }

    pub(super) fn drain(&mut self) -> Result<Vec<EncodedFrame>> {
        let encoder = self.encoder.as_ref().unwrap();
        let mut encoded = Vec::new();
        loop {
            match encoder.completed.as_ref().unwrap().try_recv() {
                Ok(result) => {
                    if encoder.latest.is_none() {
                        self.encoding -= 1;
                    }
                    encoded.extend(result?);
                    // Do not move a bounded completion queue into an unbounded batch.
                    if encoder.latest.is_some() {
                        break;
                    }
                }
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) if encoder.latest.is_some() => break,
                Err(TryRecvError::Disconnected) => return Err(error("H.264 worker stopped")),
            }
        }
        if let Some(tickets) = &mut self.assist {
            while let Ok((hardware, result)) = self.results.try_recv() {
                self.in_flight -= 1;
                let picture = result?;
                if picture.is_none() {
                    self.metrics.decode_drops.fetch_add(1, Ordering::Relaxed);
                }
                tickets
                    .complete(hardware, picture)
                    .map_err(|_| error("unexpected decoder completion"))?;
            }
            let sent = tickets
                .send_ready(encoder.jobs.as_ref().unwrap())
                .map_err(|_| error("H.264 worker stopped"))?;
            self.encoding += sent;
            self.metrics.submitted.fetch_add(sent as u64, Ordering::Relaxed);
            return Ok(encoded);
        }
        while let Ok((_, result)) = self.results.try_recv() {
            if !self.direct {
                self.in_flight -= 1;
            }
            let Some(frame) = result? else {
                self.metrics.decode_drops.fetch_add(1, Ordering::Relaxed);
                continue;
            };
            let previous_pts = self.ready.as_ref().map(|value| value.pts).or(self.last_pts);
            if previous_pts.is_some_and(|pts| frame.pts <= pts) {
                self.metrics.out_of_order.fetch_add(1, Ordering::Relaxed);
                self.metrics.ready_drops.fetch_add(1, Ordering::Relaxed);
                continue;
            }
            if self.ready.replace(frame).is_some() {
                self.metrics.replaced.fetch_add(1, Ordering::Relaxed);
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
        if let Some(mut reader) = self.camera_input.take() {
            reader.jobs.take();
            if let Some(thread) = reader.thread.take() {
                let _ = thread.join();
            }
        }
        self.encoder.take();
        self.ready.take();
        self.assist.take();
        if let Some((stop, thread)) = self.surface.take() {
            drop(stop);
            let _ = thread.join();
        }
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

/// Allocate the one software surface after HCODEC has produced a picture.
///
/// The encoder module allocates its workspace (about 17 MiB of CMA) on the
/// first frame. Taking CMA before that could make the encoder itself fail, so
/// the optional surface comes last. Without it the pool stays empty and the
/// profile keeps running on VDEC alone.
fn surface_when_encoding(
    heap: File,
    (sizes, strides, size, index): ([usize; 3], [usize; 3], crate::Resolution, u32),
    pool: SharedSlots<PlaneSlot>,
    metrics: Arc<Metrics>,
) -> Result<(Sender<()>, JoinHandle<()>)> {
    let (stop, stopped) = channel();
    metrics.assist.store(1, Ordering::Relaxed);
    let thread = Builder::new()
        .name("assist-surface".into())
        .spawn(move || loop {
            let wait = std::time::Duration::from_millis(100);
            if stopped.recv_timeout(wait) != Err(std::sync::mpsc::RecvTimeoutError::Timeout) {
                return;
            }
            if metrics.encode.count() == 0 {
                continue;
            }
            let state = match SoftwareBuffer::allocate(&heap, sizes, strides, size) {
                Ok(buffer) => {
                    pool.lock().unwrap().push_back((index, buffer));
                    2
                }
                Err(_) => 3,
            };
            metrics.assist.store(state, Ordering::Relaxed);
            return;
        })
        .map_err(|cause| error(cause.to_string()))?;
    Ok((stop, thread))
}

fn thread_cpu_us() -> u64 {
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
            assist: None,
            surface: None,
            has_hardware: true,
            next_cpu: 0,
            shared_pool: None,
            camera_input: None,
            direct: false,
            in_flight: 1,
            encoding: 0,
            ready: None,
            last_pts: None,
            metrics: Arc::new(Metrics::default()),
        };
        for pts_ms in 1..=2 {
            pipeline.submit(Jpeg {
                received: Instant::now(),
                pts_ms,
                data: vec![],
            });
        }
        assert_eq!(input.try_recv().unwrap().0.pts_ms, 1);
        assert_eq!(pipeline.in_flight, 2);
        assert_eq!(pipeline.metrics.scheduler_drops.load(Ordering::Relaxed), 1);
        assert_eq!(pipeline.workers.len() - 1, 0);
    }

    #[test]
    fn assist_routes_by_backlog_and_size_and_survives_a_missing_surface() {
        let mut inputs = Vec::new();
        let workers = (0..2)
            .map(|_| {
                let (jobs, input) = sync_channel(1);
                inputs.push(input);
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
            assist: Some(Tickets::new()),
            surface: None,
            has_hardware: true,
            next_cpu: 0,
            shared_pool: Some(SharedSlots::default()),
            camera_input: None,
            direct: false,
            in_flight: 0,
            encoding: 0,
            ready: None,
            last_pts: None,
            metrics: Arc::new(Metrics::default()),
        };
        let late = Instant::now() - std::time::Duration::from_millis(20);
        let jpeg = |pts_ms, size| Jpeg { received: late, pts_ms, data: vec![0; size] };
        let drops = |p: &ParallelMjpegH264| p.metrics.scheduler_drops.load(Ordering::Relaxed);
        // Without a surface an oversize JPEG is dropped, never sent to VDEC.
        for pts in 1..=5 {
            pipeline.submit(jpeg(pts, COMPACT_JPEG + 1));
        }
        assert_eq!((drops(&pipeline), pipeline.in_flight), (5, 0));
        assert_eq!(pipeline.metrics.oversize.load(Ordering::Relaxed), 5);
        assert!(pipeline.accepts_input());
        pipeline.submit(jpeg(6, COMPACT_JPEG));
        assert_eq!(inputs[0].try_recv().unwrap().0.pts_ms, 6);
        // The backlog arms the assist, but the newest JPEG waits in the mailbox.
        assert_eq!(pipeline.assist.as_ref().unwrap().route(), Some(false));
        assert!(!pipeline.accepts_input());
        // A stale timestamp cannot overtake its predecessor.
        pipeline.submit(jpeg(6, 100));
        assert_eq!((drops(&pipeline), pipeline.in_flight), (6, 1));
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
            assist: None,
            surface: None,
            has_hardware: true,
            next_cpu: 0,
            shared_pool: None,
            camera_input: None,
            direct: false,
            in_flight: 0,
            encoding: 0,
            ready: None,
            last_pts: None,
            metrics: Arc::new(Metrics::default()),
        };
        for pts_ms in 1..=4 {
            pipeline.submit(Jpeg {
                received: Instant::now(),
                pts_ms,
                data: vec![],
            });
        }
        for (index, input) in receivers.iter().enumerate() {
            assert_eq!(input.try_recv().unwrap().0.pts_ms, index as i64 + 1);
        }
        assert_eq!(pipeline.in_flight, 3);
        assert!(pipeline.accepts_input());
        let metrics = Arc::get_mut(&mut pipeline.metrics).unwrap();
        metrics.fps = 60;
        metrics.tuned = true;
        assert!(!pipeline.accepts_input());
        pipeline.shared_pool = Some(Arc::new(Mutex::new(std::collections::VecDeque::new())));
        pipeline.workers[1].busy.store(false, Ordering::Release);
        assert!(
            !pipeline.accepts_input(),
            "a worker without a free surface cannot decode"
        );
        assert_eq!(pipeline.metrics.scheduler_drops.load(Ordering::Relaxed), 1);
        pipeline.workers[0].busy.store(false, Ordering::Release);
        assert!(pipeline.accepts_input());
        pipeline.submit(Jpeg {
            received: Instant::now(),
            pts_ms: 5,
            data: vec![],
        });
        assert_eq!(receivers[0].try_recv().unwrap().0.pts_ms, 5);
    }
}

#[cfg(test)]
#[test]
fn shared_slots_return_once_even_on_worker_failure() {
    let pool = Arc::new(Mutex::new(std::collections::VecDeque::from([4, 5, 6])));
    let first = SlotLease::checkout(&pool).unwrap();
    let second = SlotLease::checkout(&pool).unwrap();
    let third = SlotLease::checkout(&pool).unwrap();
    assert!(SlotLease::checkout(&pool).is_none());
    std::thread::spawn(move || drop(second)).join().unwrap();
    let again = SlotLease::checkout(&pool).unwrap();
    assert_eq!(again.storage, Some(5));
    assert!(SlotLease::checkout(&pool).is_none());
    drop((first, third, again));
    assert_eq!(
        *pool.lock().unwrap(),
        std::collections::VecDeque::from([4, 6, 5])
    );
}
