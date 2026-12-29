//! Opt-in direct MJPEG capture, sharing decoded planes with HCODEC.
//! Only an already-open, nonblocking UVC fd is accepted. Never set format or FPS.
use std::fs::File;
use std::os::fd::{AsFd, AsRawFd};
use std::path::Path;
use std::sync::atomic::Ordering::Relaxed;
use std::time::{Duration, Instant};

use nix::poll::{poll, PollFd, PollFlags, PollTimeout};
use v4l2r::bindings::v4l2_streamparm;
use v4l2r::ioctl::{
    self, BufferFlags, Capability, DqBufIoctlError, IoctlConvertError, MemoryConsistency,
    PlaneMapping, V4l2Buffer,
};
use v4l2r::memory::MemoryType;
use v4l2r::{Format, QueueType};

use crate::mjpeg_v4l2::DECODE_TIMEOUT;
use crate::mjpeg_v4l2::{dequeue_with_memory, map_buffer, queue_buffer, V4l2MjpegDecoder};
use crate::shared_input::{Layout, Pool};
use crate::{AppError, Metrics, Options, Result};

const UVC: QueueType = QueueType::VideoCapture;

fn error(e: impl std::fmt::Display) -> AppError {
    AppError::VideoError(format!("direct UVC: {e}"))
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(super) enum MmapTest {
    Copy3,
    Defer2,
    Defer3,
}

impl MmapTest {
    pub(super) fn parse(name: &str) -> Result<Self> {
        match name {
            "copy3" => Ok(Self::Copy3),
            "defer2" => Ok(Self::Defer2),
            "defer3" => Ok(Self::Defer3),
            _ => Err(error("unknown MMAP test")),
        }
    }

    fn slots(self) -> u32 {
        if self == Self::Defer2 {
            2
        } else {
            3
        }
    }
}

struct Job {
    pts: i64,
    slot: u32,
    bytes: usize,
    stamp: u64,
    submitted: Instant,
    // Use the preceding picture's completion as the reference for a job
    // submitted early. Its own submission may have been a full frame ago.
    anchor: Instant,
}

fn allow_pair(first: usize, second: usize, held: usize) -> bool {
    // Four output slots. Leave one spare while two pictures are outstanding.
    // Keep at least 512 KiB of the 2 MiB FIFO for padding, holes and slack.
    held <= 1 && first.saturating_add(second) <= 1536 * 1024
}

pub(super) struct Camera {
    ahead_ms: Option<u32>,
    next: Option<Job>,
    early: u64,
    early_us: u64,
    guard_skips: u64,
    sampler: crate::refresh::Sampler,
    pictures: u64,

    file: File,
    maps: Vec<PlaneMapping>,
    count: u64,
    limit: u64,
    last_sequence: Option<u32>,
    gaps: u64,
    last_ms: i64,
    first_ms: i64,
    invalid: u64,
    skipped: u64,
    pending: Option<(i64, usize, u32)>,
    shared: Option<Pool>,
    pub(super) stop_on_eof: bool,
    mmap_test: Option<MmapTest>,
    pub(super) cleanup_notice: Option<std::sync::Arc<crate::mailbox::Mailbox>>,
    deferred: bool,
    replaced_bytes: u64,
    copied_bytes: u64,
    submitted_bytes: u64,
    submitted: u64,
    returned: u64,
}

impl Camera {
    pub(super) fn open(
        path: &Path,
        options: &Options,
        codec: &V4l2MjpegDecoder,
        layout: Option<Layout>,
    ) -> Result<Self> {
        if !path.to_string_lossy().starts_with("fd:")
            || options.cpu_count() != 0
            || (options.size.width, options.size.height) != (1920, 1080)
            || !matches!(options.fps, 30 | 60)
        {
            return Err(error("expected inherited fd, hardware mode and 1080p30/60"));
        }
        let file = crate::linux::open_device(path, true).map_err(error)?;
        // F_GETFL only reads status. Do not modify a broker's file description.
        let flags = unsafe { libc::fcntl(file.as_raw_fd(), libc::F_GETFL) };
        if flags < 0 || flags & libc::O_NONBLOCK == 0 {
            return Err(error("expected a nonblocking camera"));
        }
        let cap = ioctl::querycap::<Capability>(&file).map_err(error)?;
        if cap.driver != "uvcvideo" {
            return Err(error("expected uvcvideo"));
        }
        let fmt = ioctl::g_fmt::<Format>(&file, UVC).map_err(error)?;
        let parm = ioctl::g_parm::<v4l2_streamparm>(&file, UVC).map_err(error)?;
        // The single-plane capture queue selects the capture union member.
        let iv = unsafe { parm.parm.capture.timeperframe };
        if (fmt.width, fmt.height) != (1920, 1080)
            || fmt.pixelformat != b"MJPG".into()
            || iv.numerator == 0
            || iv.numerator.checked_mul(options.fps) != Some(iv.denominator)
        {
            return Err(error("unexpected UVC format or cadence"));
        }
        if options.mmap_test.is_some() && layout.is_some() {
            return Err(error("MMAP test cannot use shared slots"));
        }
        // Drop mappings before releasing the request if setup fails.
        let mut cleanup = MmapCleanup(None);
        let mut maps = Vec::new();
        let shared = if let Some(layout) = layout {
            if fmt.plane_fmt.len() != 1 || fmt.plane_fmt[0].sizeimage != layout.uvc_bytes {
                return Err(error("camera size changed during setup"));
            }
            let mut pool = Pool::export(codec.capture_file(), layout)?;
            let n = ioctl::reqbufs::<usize>(
                &file,
                UVC,
                MemoryType::DmaBuf,
                layout.count,
                MemoryConsistency::empty(),
            )
            .map_err(error)?;
            let mut guard = ImportGuard(Some(&file));
            if n != layout.count as usize {
                return Err(error("UVC DMA-BUF queue size mismatch"));
            }
            for i in 0..layout.count {
                pool.queue(&file, i)?;
            }
            eprintln!(
                "SHARED {} {} {}",
                layout.count,
                layout.uvc_bytes,
                pool.bytes()
            );
            ioctl::streamon(&file, UVC).map_err(error)?;
            guard.0 = None;
            Some(pool)
        } else {
            let requested = options.mmap_test.map_or(2, MmapTest::slots);
            let n = ioctl::reqbufs::<usize>(
                &file,
                UVC,
                MemoryType::Mmap,
                requested,
                MemoryConsistency::empty(),
            )
            .map_err(error)?;
            if options.mmap_test.is_some() || options.stop_on_eof {
                cleanup.0 = Some(&file);
            }
            if options.mmap_test.is_some() {
                if n != requested as usize {
                    return Err(error("MMAP test buffer count mismatch"));
                }
            }
            if !(2..=4).contains(&n) {
                return Err(error("unexpected UVC buffer count"));
            }
            for i in 0..n {
                maps.push(map_buffer(&file, UVC, i, 1)?.remove(0));
                queue_buffer(&file, UVC, i as u32, &[0])?;
            }
            ioctl::streamon(&file, UVC).map_err(error)?;
            None
        };
        cleanup.0 = None;
        drop(cleanup);
        Ok(Self {
            stop_on_eof: options.stop_on_eof,
            mmap_test: options.mmap_test,
            cleanup_notice: None,
            deferred: matches!(options.mmap_test, Some(MmapTest::Defer2 | MmapTest::Defer3)),
            replaced_bytes: 0,
            ahead_ms: options.ahead_ms,
            next: None,
            early: 0,
            early_us: 0,
            guard_skips: 0,
            sampler: Default::default(),
            pictures: 0,
            file,
            maps,
            count: 0,
            limit: options.capture_limit,
            last_sequence: None,
            gaps: 0,
            last_ms: 0,
            first_ms: 0,
            invalid: 0,
            skipped: 0,
            pending: None,
            shared,
            copied_bytes: 0,
            submitted_bytes: 0,
            submitted: 0,
            returned: 0,
        })
    }

    pub(super) fn finished(&self) -> bool {
        self.full() && self.pending.is_none() && self.next.is_none()
    }

    fn account(&mut self, b: &V4l2Buffer, m: &Metrics) -> Result<usize> {
        let n = *b
            .planes_iter()
            .next()
            .ok_or_else(|| error("no plane"))?
            .bytesused as usize;
        if !b.flags().contains(BufferFlags::TIMESTAMP_MONOTONIC)
            || b.queue() != UVC
            || b.memory() != self.memory()
        {
            return Err(error("invalid capture queue or clock"));
        }
        if let Some(pool) = &mut self.shared {
            pool.receive(b, n)?;
        } else if self
            .maps
            .get(b.index() as usize)
            .is_none_or(|mapping| n > mapping.size())
        {
            return Err(error("invalid capture bounds"));
        }
        if let Some(prev) = self.last_sequence {
            self.gaps += missing(prev, b.sequence())?;
        }
        self.last_sequence = Some(b.sequence());
        let ts = b.timestamp();
        let ms = ts.tv_sec as i64 * 1000 + ts.tv_usec as i64 / 1000;
        if ms <= self.last_ms {
            return Err(error("non-increasing capture time"));
        }
        if self.count == 0 {
            self.first_ms = ms
        }
        self.last_ms = ms;
        self.count += 1;
        m.received.fetch_add(1, Relaxed);
        m.received_bytes.fetch_add(n as u64, Relaxed);
        Ok(n)
    }

    fn full(&self) -> bool {
        self.limit != 0 && self.count >= self.limit
    }

    // The controller never writes data. Only a clean hangup requests a drain.
    pub(super) fn stop_requested(&self) -> std::io::Result<bool> {
        if !self.stop_on_eof {
            return Ok(false);
        }
        let mut pipe = libc::pollfd {
            fd: libc::STDIN_FILENO,
            events: libc::POLLIN,
            revents: 0,
        };
        loop {
            // SAFETY: one initialized descriptor lives for the whole poll call.
            match unsafe { libc::poll(&mut pipe, 1, 0) } {
                0 => return Ok(false),
                1 if pipe.revents == libc::POLLHUP => return Ok(true),
                -1 => {
                    let err = std::io::Error::last_os_error();
                    if err.kind() != std::io::ErrorKind::Interrupted {
                        return Err(err);
                    }
                }
                _ => return Err(std::io::Error::other("invalid stop pipe event")),
            }
        }
    }

    fn report_input(&self) {
        if self.stop_on_eof {
            eprintln!(
                r#"{{"jpeg_shared":{},"jpeg_copied":{},"jpeg_submitted":{},"jpeg_returns":{},"jpeg_gaps":{}}}"#,
                self.shared.is_some(),
                self.copied_bytes,
                self.submitted_bytes,
                self.returned,
                self.gaps
            );
        }
    }

    fn memory(&self) -> MemoryType {
        if self.shared.is_some() {
            MemoryType::DmaBuf
        } else {
            MemoryType::Mmap
        }
    }

    // Called only after the decoder returned this exact compressed input.
    pub(super) fn input_done(&mut self, index: u32) -> Result<()> {
        if let Some(pool) = &mut self.shared {
            pool.release(index)?;
            pool.queue(&self.file, index)?;
        }
        self.returned += 1;
        if self.returned == 1 || self.returned % 30 == 0 {
            self.report_input();
        }
        Ok(())
    }

    // Only for the managed, assisted profile. A ticket may go to either
    // decoder, so return the UVC lease before publishing an owned JPEG.
    pub(super) fn assisted_frame(&mut self, m: &Metrics) -> Result<Option<crate::protocol::Jpeg>> {
        let b = dequeue_with_memory(
            &self.file,
            UVC,
            PollFlags::POLLIN,
            Instant::now() + Duration::from_millis(800),
            MemoryType::Mmap,
        )?;
        let received = Instant::now();
        let len = self.account(&b, m)?;
        let jpeg = &self.maps[b.index() as usize][..len];
        let valid = !b.flags().contains(BufferFlags::ERROR) && baseline422(jpeg);
        let frame = valid.then(|| crate::protocol::Jpeg {
            received,
            pts_ms: self.last_ms,
            data: jpeg.to_vec(),
        });
        queue_buffer(&self.file, UVC, b.index(), &[0])?;
        if valid {
            self.copied_bytes += len as u64;
        } else {
            m.decode_drops.fetch_add(1, Relaxed);
            self.invalid += 1;
            if self.invalid >= 4 {
                return Err(error("too many invalid UVC buffers"));
            }
        }
        Ok(frame)
    }

    fn stage(&mut self, codec: &mut V4l2MjpegDecoder, m: &Metrics, b: V4l2Buffer) -> Result<()> {
        let len = self.account(&b, m)?;
        let good = !b.flags().contains(BufferFlags::ERROR);
        let index = b.index();
        let last = self.full();
        let demand = m.refresh.as_ref().and_then(|g| g.demand.as_ref());
        let mut omit = || demand.is_some_and(|d| {
            self.sampler.omit(d, self.count, self.last_ms, last, len)
        });
        let (valid, input) = if let Some(pool) = &mut self.shared {
            let valid = good && pool.jpeg_ok(index, len)?;
            if valid && omit() {
                return pool.queue(&self.file, index);
            }
            if !valid {
                pool.queue(&self.file, index)?;
            }
            (valid, index)
        } else {
            if self.deferred && self.pending.is_some_and(|(_, _, old)| index == old) {
                return Err(error("camera returned a held MMAP slot"));
            }
            let jpeg = &self.maps[index as usize][..len];
            let valid = good && baseline422(jpeg);
            if valid && omit() {
                return queue_buffer(&self.file, UVC, index, &[0]);
            }
            let valid = valid && (self.deferred || codec.stage_jpeg(jpeg)?);
            if valid && self.deferred {
                // Keep the DQBUF lease, never a reference into a requeued map.
                (true, index)
            } else {
                if valid {
                    self.copied_bytes += len as u64;
                }
                queue_buffer(&self.file, UVC, index, &[0])?;
                (valid, 0)
            }
        };
        if !valid {
            m.decode_drops.fetch_add(1, Relaxed);
            self.invalid += 1;
            if self.invalid >= 4 {
                return Err(error("too many invalid UVC buffers"));
            }
        } else if let Some((_, prev_bytes, old)) = self.pending.replace((self.last_ms, len, input))
        {
            // Only a frame still owned by the application can be superseded.
            if let Some(pool) = &mut self.shared {
                pool.queue(&self.file, old)?;
            } else if self.deferred {
                queue_buffer(&self.file, UVC, old, &[0])?;
            }
            self.replaced_bytes += prev_bytes as u64;
            self.skipped += 1;
            m.scheduler_drops.fetch_add(1, Relaxed);
        }
        Ok(())
    }

    fn submit(&mut self, codec: &mut V4l2MjpegDecoder) -> Result<Job> {
        let (pts, bytes, slot) = self
            .pending
            .take()
            .ok_or_else(|| error("missing pending JPEG"))?;
        // The camera index and the only decoder MMAP input index differ.
        // Complete the copy and release the camera before submitting to VDEC.
        let slot = if self.deferred {
            let jpeg = &self.maps[slot as usize][..bytes];
            if !codec.stage_jpeg(jpeg)? {
                return Err(error("deferred JPEG rejected"));
            }
            self.copied_bytes += bytes as u64;
            queue_buffer(&self.file, UVC, slot, &[0])?;
            0
        } else {
            if let Some(pool) = &mut self.shared {
                pool.submit(slot)?;
            }
            slot
        };
        let submitted = Instant::now();
        let stamp = codec.submit_jpeg(slot, bytes)?;
        self.submitted_bytes += bytes as u64;
        self.submitted += 1;
        Ok(Job {
            pts,
            slot,
            bytes,
            stamp,
            submitted,
            anchor: submitted,
        })
    }

    fn wait_for_decode(
        &mut self,
        codec: &mut V4l2MjpegDecoder,
        m: &Metrics,
        current: &Job,
        held: usize,
    ) -> Result<()> {
        let deadline = current.submitted + DECODE_TIMEOUT;
        let gate = self
            .ahead_ms
            .map(|ms| current.anchor + Duration::from_millis(ms.into()));
        let mut suppressed = false;
        while !self.full() {
            let now = Instant::now();
            if now >= deadline {
                return Err(error("decoder timeout"));
            }
            // Avoid a timer wakeup unless a valid JPEG can actually be submitted.
            let mut wake = deadline;
            if let (Some(at), Some((_, bytes, _))) = (gate, self.pending) {
                if !suppressed && allow_pair(current.bytes, bytes, held) {
                    wake = at.min(deadline);
                } else if !suppressed {
                    self.guard_skips += 1;
                    suppressed = true;
                }
            }
            // Round up rather than issuing a second poll for a partial millisecond.
            let wait_ms = wake
                .saturating_duration_since(now)
                .as_nanos()
                .div_ceil(1_000_000);
            let timeout = PollTimeout::try_from(wait_ms).map_err(error)?;
            let mut fds = [
                PollFd::new(codec.capture_file().as_fd(), PollFlags::POLLIN),
                PollFd::new(self.file.as_fd(), PollFlags::POLLIN),
            ];
            match poll(&mut fds, timeout) {
                Ok(0) if wake == deadline => return Err(error("decoder timeout")),
                Err(nix::errno::Errno::EINTR) => continue,
                Err(e) => return Err(error(e)),
                Ok(_) => {}
            }
            let bad = PollFlags::POLLHUP | PollFlags::POLLNVAL | PollFlags::POLLERR;
            if fds
                .iter()
                .any(|f| f.revents().unwrap_or(PollFlags::empty()).intersects(bad))
            {
                return Err(error("camera or decoder poll error"));
            }
            let ready = fds[0]
                .revents()
                .unwrap_or(PollFlags::empty())
                .contains(PollFlags::POLLIN);
            let available = fds[1]
                .revents()
                .unwrap_or(PollFlags::empty())
                .contains(PollFlags::POLLIN);
            if available {
                match ioctl::dqbuf::<V4l2Buffer>(&self.file, UVC, self.memory()) {
                    Ok(b) => self.stage(codec, m, b)?,
                    Err(IoctlConvertError::IoctlError(DqBufIoctlError::NotReady)) => {}
                    Err(e) => return Err(error(e)),
                }
            }
            if ready {
                break;
            }
            if !suppressed && gate.is_some_and(|at| Instant::now() >= at) {
                if let Some((_, bytes, _)) = self.pending {
                    if !allow_pair(current.bytes, bytes, held) {
                        self.guard_skips += 1;
                        suppressed = true;
                        continue;
                    }
                    if Instant::now() >= deadline {
                        return Err(error("decoder timeout"));
                    }
                    // One outstanding parser input at most. Never wait for its
                    // completion before delivering the older decoded picture.
                    self.next = Some(self.submit(codec)?);
                    self.early += 1;
                    break;
                }
            }
        }
        Ok(())
    }

    pub(super) fn decode(
        &mut self,
        codec: &mut V4l2MjpegDecoder,
        m: &Metrics,
        held: usize,
    ) -> Result<Option<(i64, V4l2Buffer)>> {
        let current = if let Some(queued) = self.next.take() {
            queued
        } else {
            while self.pending.is_none() {
                if self.full() {
                    return Err(error("last UVC frame invalid"));
                }
                let b = dequeue_with_memory(
                    &self.file,
                    UVC,
                    PollFlags::POLLIN,
                    Instant::now() + Duration::from_millis(800),
                    self.memory(),
                )?;
                self.stage(codec, m, b)?;
            }
            self.submit(codec)?
        };
        let deadline = current.submitted + DECODE_TIMEOUT;
        if Instant::now() >= deadline {
            return Err(error("expired parser ticket"));
        }
        codec.parser_done(current.slot, deadline)?;
        self.input_done(current.slot)?;
        self.wait_for_decode(codec, m, &current, held)?;
        let decoded = codec.picture(current.stamp, deadline)?;
        let done = Instant::now();
        if done > deadline {
            return Err(error("late picture"));
        }
        if let Some(next) = self.next.as_mut() {
            self.early_us += done.duration_since(next.submitted).as_micros() as u64;
            next.anchor = done;
        }
        if decoded.is_some() {
            self.pictures += 1;
            m.decode.record(done.duration_since(current.submitted));
        } else if self.ahead_ms.is_some() {
            return Err(error("invalid picture during ahead test"));
        }
        Ok(decoded.map(|frame| (current.pts, frame)))
    }
}

// The broker or parent may still hold the original camera descriptor.
// Explicitly detach the imported DMA-BUFs even on partial setup failure.
struct ImportGuard<'a>(Option<&'a File>);
impl Drop for ImportGuard<'_> {
    fn drop(&mut self) {
        if let Some(file) = self.0 {
            detach_imports(file);
        }
    }
}

fn detach_imports(file: &File) -> bool {
    let detached = matches!(
        ioctl::reqbufs::<usize>(file, UVC, MemoryType::DmaBuf, 0, MemoryConsistency::empty()),
        Ok(0)
    );
    eprintln!("DETACH {}", u8::from(detached));
    detached
}

struct MmapCleanup<'a>(Option<&'a File>);
impl Drop for MmapCleanup<'_> {
    fn drop(&mut self) {
        if let Some(file) = self.0 {
            release_maps(file);
        }
    }
}

fn release_maps(file: &File) -> bool {
    let ok = matches!(
        ioctl::reqbufs::<usize>(file, UVC, MemoryType::Mmap, 0, MemoryConsistency::empty()),
        Ok(0)
    );
    eprintln!("MMAP_RELEASE {}", u8::from(ok));
    ok
}

impl Drop for Camera {
    fn drop(&mut self) {
        if let Some(ms) = self.ahead_ms {
            eprintln!(
                "AHEAD {} {} {} {} {} {}",
                ms,
                self.early,
                self.early_us,
                self.guard_skips,
                self.pictures,
                u8::from(self.next.is_some())
            );
        }
        let stopped = ioctl::streamoff(&self.file, UVC).is_ok();
        if self.mmap_test.is_some() {
            let mapped: usize = self.maps.iter().map(|m| m.size()).sum();
            eprintln!(
                "MMAP_TEST {} {} {} {}",
                self.maps.len(),
                mapped,
                u8::from(self.deferred),
                self.replaced_bytes
            );
        }
        // An imported queue must be detached while the exported slots are alive.
        // Never issue an MMAP release against a DMA-BUF queue.
        let released = if self.shared.is_some() {
            detach_imports(&self.file)
        } else if self.mmap_test.is_some() || self.stop_on_eof {
            self.maps.clear();
            release_maps(&self.file)
        } else {
            true
        };
        if (self.stop_on_eof || self.mmap_test.is_some())
            && (!stopped || !released || (self.stop_on_eof && self.submitted != self.returned))
        {
            if let Some(mailbox) = &self.cleanup_notice {
                let err = std::io::Error::other("UVC queue cleanup failed");
                if self.stop_on_eof {
                    mailbox.finish_after_drain(err);
                } else {
                    mailbox.finish(Some(err));
                }
            }
        }
        self.report_input();
        eprintln!(
            "INPUT {} {} {} {} {} {}",
            u8::from(self.shared.is_some()),
            self.copied_bytes,
            self.submitted_bytes,
            self.submitted,
            self.returned,
            u8::from(stopped)
        );
        eprintln!(
            "UVC {} {} {} {} {}",
            self.count,
            self.gaps,
            self.skipped,
            self.invalid,
            self.last_ms - self.first_ms
        );
    }
}

fn missing(previous: u32, next: u32) -> Result<u64> {
    let d = next.wrapping_sub(previous);
    if d == 0 || d > 0x7fff_ffff {
        return Err(error("invalid UVC sequence"));
    }
    Ok((d - 1) as u64)
}

pub(super) fn baseline422(p: &[u8]) -> bool {
    if !p.starts_with(&[255, 216]) || !p.ends_with(&[255, 217]) || p.len() > 1048576 - 1543 {
        return false;
    }
    let mut i = 2;
    let mut frame = false;
    while i + 4 <= p.len() && i < 65536 {
        if p[i] != 255 {
            return false;
        }
        while i < p.len() && p[i] == 255 {
            i += 1
        }
        if i + 3 > p.len() {
            return false;
        }
        let marker = p[i];
        i += 1;
        let n = u16::from_be_bytes([p[i], p[i + 1]]) as usize;
        if n < 2 || n > p.len() - i {
            return false;
        }
        if marker == 0xc0 {
            if frame {
                return false;
            }
            frame = n == 17
                && p[i + 2..i + 8] == [8, 4, 56, 7, 128, 3]
                && p[i + 9] == 0x21
                && p[i + 12] == 0x11
                && p[i + 15] == 0x11;
            if !frame {
                return false;
            }
        } else if marker == 0xda {
            return frame && n == 12 && p[i + 2] == 3 && i + n < p.len() - 2;
        } else if !matches!(marker, 0xc4 | 0xdb | 0xdd | 0xe0..=0xef | 0xfe) {
            return false;
        }
        i += n;
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bounded_422_header_and_sequence_wrap() {
        let mut b = [
            255, 216, 255, 192, 0, 17, 8, 4, 56, 7, 128, 3, 1, 33, 0, 2, 17, 1, 3, 17, 1, 255, 218,
            0, 12, 3, 1, 0, 2, 17, 3, 17, 0, 63, 0, 0, 255, 217,
        ];
        assert!(baseline422(&b));
        for i in 0..b.len() {
            assert!(!baseline422(&b[..i]));
        }
        let mut duplicate = b[..21].to_vec();
        duplicate.extend_from_slice(&b[2..]);
        assert!(!baseline422(&duplicate));
        for pos in [22, 24, 25, 37] {
            let mut invalid = b;
            invalid[pos] = 0;
            assert!(!baseline422(&invalid));
        }
        b[13] = 34;
        assert!(!baseline422(&b));
        b[3] = 194;
        assert!(!baseline422(&b));
        assert_eq!(missing(u32::MAX, 0).unwrap(), 0);
        assert_eq!(missing(42, 45).unwrap(), 2);
        assert!(missing(12, 11).is_err());
        assert!(missing(12, 12).is_err());
    }
}

#[test]
fn ahead_budget_protects_fifo_and_output_leases() {
    assert!(allow_pair(768 * 1024, 768 * 1024, 1));
    assert!(!allow_pair(768 * 1024, 768 * 1024 + 1, 0));
    assert!(!allow_pair(1, 1, 2));
    assert!(!allow_pair(usize::MAX, 10, 0));
}

#[test]
fn mmap_test_is_explicit_and_bounded() {
    assert_eq!(MmapTest::parse("defer2").unwrap().slots(), 2);
    assert_eq!(MmapTest::parse("copy3").unwrap().slots(), 3);
    assert_eq!(MmapTest::parse("defer3").unwrap().slots(), 3);
    for bad in ["", "defer1", "defer4", "auto", "DEFER2"] {
        assert!(MmapTest::parse(bad).is_err());
    }
}
