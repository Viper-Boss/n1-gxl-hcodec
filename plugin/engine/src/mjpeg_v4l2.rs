//! Opt-in MJPEG decode through the experimental GXL V4L2 M2M driver.

use std::fs::File;
use std::os::fd::AsFd;
use std::path::Path;
use std::time::{Duration, Instant};

use nix::errno::Errno;
use nix::poll::{poll, PollFd, PollFlags, PollTimeout};
use v4l2r::ioctl::{
    self, BufferFlags, Capabilities, Capability, DqBufIoctlError, IoctlConvertError,
    MemoryConsistency, PlaneMapping, QBufPlane, QBuffer, QueryBuffer, V4l2Buffer,
};
use v4l2r::memory::{DmaBufHandle, MemoryType, MmapHandle};
use v4l2r::{Format, PlaneLayout, QueueType};

use crate::{shared_input::Layout, AppError, Resolution, Result};

pub(super) const INPUT: QueueType = QueueType::VideoOutputMplane;
pub(super) const CAPTURE: QueueType = QueueType::VideoCaptureMplane;
const CAPTURE_BUFFERS: u32 = 4;
pub(super) const DECODE_TIMEOUT: Duration = Duration::from_millis(250);
const PARSER_MIN_BUFFER: usize = 4096 + 512;
const PARSER_MAX_OVERHEAD: usize = 1024 + 7 + 512;
/// Compressed slot of the CPU assist profile. Larger JPEGs go to the CPU.
const COMPACT_INPUT: u32 = 768 * 1024;
pub(super) const COMPACT_JPEG: usize = COMPACT_INPUT as usize - PARSER_MAX_OVERHEAD;

pub(super) struct V4l2MjpegDecoder {
    device: File,
    input: Option<PlaneMapping>,
    shared: Option<Layout>,
    capture: Vec<Vec<PlaneMapping>>,
    stride: [usize; 3],
    width: usize,
    height: usize,
    output_streaming: bool,
    next_timestamp_us: u64,
    poll_first: bool,
}

impl V4l2MjpegDecoder {
    pub(super) fn open(path: &Path, resolution: Resolution) -> Result<Self> {
        Self::open_with_mapping(path, resolution, true, None, false)
    }

    pub(super) fn open_for_dma(
        path: &Path,
        resolution: Resolution,
        shared: Option<Layout>,
        assist: bool,
    ) -> Result<Self> {
        Self::open_with_mapping(path, resolution, false, shared, assist)
    }

    fn open_with_mapping(
        path: &Path,
        resolution: Resolution,
        map_capture: bool,
        shared: Option<Layout>,
        assist: bool,
    ) -> Result<Self> {
        let (width, height) = (resolution.width, resolution.height);
        if !(256..=1920).contains(&width)
            || !(144..=1080).contains(&height)
            || width % 2 != 0
            || height % 2 != 0
        {
            return Err(video_error("unsupported MJPEG resolution"));
        }

        let mut device = crate::linux::open_device(path, true).map_err(video_error)?;
        let cap = ioctl::querycap::<Capability>(&device).map_err(video_error)?;
        if cap.driver != "meson-vdec"
            || !cap
                .device_caps()
                .contains(Capabilities::VIDEO_M2M_MPLANE | Capabilities::STREAMING)
        {
            return Err(video_error("expected the Meson V4L2 multiplanar decoder"));
        }

        let compact = assist && shared.is_none();
        let out_format = if compact {
            let mut requested = Format {
                width,
                height,
                pixelformat: b"MJPG".into(),
                plane_fmt: vec![PlaneLayout::default()],
            };
            requested.plane_fmt[0].sizeimage = COMPACT_INPUT;
            let actual: Format =
                ioctl::s_fmt(&mut device, (INPUT, &requested)).map_err(video_error)?;
            if (actual.width, actual.height) != (width, height)
                || actual.pixelformat != requested.pixelformat
                || actual.plane_fmt.len() != 1
                || actual.plane_fmt[0].sizeimage < COMPACT_INPUT
            {
                return Err(video_error("compressed slot was not negotiated"));
            }
            actual
        } else {
            set_format(&mut device, INPUT, resolution, b"MJPG", 1)?
        };
        let cap_format = set_format(&mut device, CAPTURE, resolution, b"YM12", 3)?;
        let stride = [0, 1, 2].map(|plane| cap_format.plane_fmt[plane].bytesperline as usize);
        let width = width as usize;
        if stride[0] < width
            || stride[1] < width / 2
            || stride[2] < width / 2
            || (out_format.plane_fmt[0].sizeimage as usize) < PARSER_MIN_BUFFER
        {
            return Err(video_error("invalid decoder plane layout"));
        }

        let request = |queue, count, flags| {
            ioctl::reqbufs::<usize>(&device, queue, MemoryType::Mmap, count, flags)
                .map_err(video_error)
        };
        let uncached = MemoryConsistency::empty();
        let capture_flags = if map_capture {
            MemoryConsistency::MEMORY_FLAG_NON_COHERENT
        } else {
            uncached
        };
        if let Some(layout) = shared {
            layout.allocate(&device, out_format)?;
        } else if request(INPUT, 1, uncached)? == 0 {
            return Err(video_error("missing decoder input queue"));
        }
        if request(CAPTURE, CAPTURE_BUFFERS, capture_flags)
            .or_else(|_| request(CAPTURE, CAPTURE_BUFFERS, uncached))?
            != CAPTURE_BUFFERS as usize
        {
            return Err(video_error("decoder did not allocate the required buffers"));
        }
        let input = if shared.is_some() {
            None
        } else {
            Some(
                map_buffer(&device, INPUT, 0, 1)?
                    .pop()
                    .ok_or_else(|| video_error("missing decoder input plane"))?,
            )
        };
        let mut capture = Vec::with_capacity(CAPTURE_BUFFERS as usize);
        for index in 0..CAPTURE_BUFFERS {
            if map_capture {
                capture.push(map_buffer(&device, CAPTURE, index as usize, 3)?);
            }
            queue_buffer(&device, CAPTURE, index, &[0, 0, 0])?;
        }
        ioctl::streamon(&device, CAPTURE).map_err(video_error)?;

        Ok(Self {
            device,
            input,
            shared,
            capture,
            stride,
            width,
            height: height as usize,
            output_streaming: false,
            next_timestamp_us: 1,
            poll_first: compact,
        })
    }

    /// A rejected frame is recoverable once neither queue owns its buffers.
    pub(super) fn decode_frame(&mut self, jpeg: &[u8]) -> Result<Option<V4l2Buffer>> {
        if !self.stage_jpeg(jpeg)? {
            return Ok(None);
        }
        let stamp = self.submit_jpeg(0, jpeg.len())?;
        let deadline = Instant::now() + DECODE_TIMEOUT;
        // The picture cannot be ready yet, so the assist profile polls before
        // its first DQBUF. A spurious wake still uses the original deadline.
        let decoded = dequeue_impl::<false>(
            &self.device,
            CAPTURE,
            PollFlags::POLLIN,
            deadline,
            MemoryType::Mmap,
            &mut WaitParts::default(),
            self.poll_first,
        )
        .map_err(|e| crate::fault::mark("vdec_wait", e))?;
        let input = dequeue(&self.device, INPUT, PollFlags::POLLOUT, deadline)
            .map_err(|e| crate::fault::mark("vdec_wait", e))?;
        if input.flags().contains(BufferFlags::ERROR) {
            self.release_frame(decoded.index())?;
            return Ok(None);
        }
        self.check_picture(decoded, stamp)
    }

    pub(super) fn capture_file(&self) -> &File {
        &self.device
    }

    pub(super) fn stage_jpeg(&mut self, jpeg: &[u8]) -> Result<bool> {
        let input = self
            .input
            .as_mut()
            .ok_or_else(|| video_error("not a copy-mode decoder"))?;
        if input.len() < PARSER_MIN_BUFFER {
            return Err(video_error("MJPEG input buffer is too small"));
        }
        if !jpeg.starts_with(&[0xff, 0xd8]) || jpeg.len() > input.len() - PARSER_MAX_OVERHEAD {
            return Ok(false);
        }

        input[..jpeg.len()].copy_from_slice(jpeg);
        Ok(true)
    }

    pub(super) fn submit_jpeg(&mut self, index: u32, length: usize) -> Result<u64> {
        let capacity = match (self.shared, &self.input) {
            (Some(layout), None) if index < layout.count => 1 << 20,
            (None, Some(mapped)) if index == 0 => mapped.size(),
            _ => return Err(video_error("unexpected decoder input slot")),
        };
        if length < 4 || length > capacity.saturating_sub(PARSER_MAX_OVERHEAD) {
            return Err(video_error("invalid staged JPEG length"));
        }
        let timestamp_us = self.next_timestamp_us;
        self.next_timestamp_us += 1;
        let mut input = QBuffer::<MmapHandle>::new(INPUT, index).set_timestamp(
            (timestamp_us / 1_000_000) as _,
            (timestamp_us % 1_000_000) as _,
        );
        input.planes.push(QBufPlane::new(length));
        ioctl::qbuf::<_, ()>(&self.device, input).map_err(video_error)?;
        if !self.output_streaming {
            ioctl::streamon(&self.device, INPUT).map_err(video_error)?;
            self.output_streaming = true;
        }

        Ok(timestamp_us)
    }

    pub(super) fn parser_done(&self, index: u32, deadline: Instant) -> Result<()> {
        let src = dequeue(&self.device, INPUT, PollFlags::POLLOUT, deadline)?;
        if src.index() != index
            || src.memory() != MemoryType::Mmap
            || src.queue() != INPUT
            || src.flags().contains(BufferFlags::ERROR)
        {
            return Err(video_error("decoder input completion failed"));
        }
        Ok(())
    }

    pub(super) fn picture(&self, stamp: u64, deadline: Instant) -> Result<Option<V4l2Buffer>> {
        let decoded = dequeue(&self.device, CAPTURE, PollFlags::POLLIN, deadline)?;
        self.check_picture(decoded, stamp)
    }

    fn check_picture(&self, decoded: V4l2Buffer, stamp: u64) -> Result<Option<V4l2Buffer>> {
        if decoded.queue() != CAPTURE
            || decoded.memory() != MemoryType::Mmap
            || decoded.index() >= CAPTURE_BUFFERS
        {
            return Err(video_error("unexpected decoder output slot"));
        }
        if decoded.flags().contains(BufferFlags::ERROR) {
            self.release_frame(decoded.index())?;
            return Ok(None);
        }
        let timestamp = decoded.timestamp();
        if u64::try_from(timestamp.tv_sec) != Ok(stamp / 1_000_000)
            || u64::try_from(timestamp.tv_usec) != Ok(stamp % 1_000_000)
        {
            return Err(video_error("decoder returned an out-of-order MJPEG frame"));
        }
        Ok(Some(decoded))
    }

    pub(super) fn export_capture(
        &self,
        encoder_format: &Format,
    ) -> Result<Vec<Vec<DmaBufHandle<File>>>> {
        if encoder_format
            .plane_fmt
            .iter()
            .map(|plane| plane.bytesperline as usize)
            .ne(self.stride)
        {
            return Err(video_error("decoder and encoder strides differ"));
        }
        (0..CAPTURE_BUFFERS as usize)
            .map(|index| {
                (0..3)
                    .map(|plane| {
                        ioctl::expbuf::<File>(
                            &self.device,
                            CAPTURE,
                            index,
                            plane,
                            ioctl::ExpbufFlags::CLOEXEC | ioctl::ExpbufFlags::RDWR,
                        )
                        .map(DmaBufHandle::from)
                        .map_err(video_error)
                    })
                    .collect()
            })
            .collect()
    }

    pub(super) fn release_frame(&self, index: u32) -> Result<()> {
        queue_buffer(&self.device, CAPTURE, index, &[0, 0, 0])
    }

    pub(super) fn release_handle(&self) -> Result<File> {
        self.device.try_clone().map_err(video_error)
    }

    /// On an error the caller drops this decoder before using the software fallback.
    pub(super) fn decode_into(&mut self, jpeg: &[u8], nv12: &mut Vec<u8>) -> Result<()> {
        let y_len = self.width * self.height;
        let nv12_len = y_len + y_len / 2;
        let decoded = self
            .decode_frame(jpeg)?
            .ok_or_else(|| video_error("decoder rejected this JPEG"))?;
        let buffer = self
            .capture
            .get(decoded.index() as usize)
            .ok_or_else(|| video_error("decoder returned an invalid capture index"))?;
        let mut plane_data = [&[][..]; 3];
        for (plane, (mapped, layout)) in buffer.iter().zip(decoded.planes_iter()).enumerate() {
            let offset = layout.data_offset.copied().unwrap_or(0) as usize;
            plane_data[plane] = mapped
                .get(offset..*layout.bytesused as usize)
                .ok_or_else(|| video_error("invalid decoded plane bounds"))?;
        }
        let [y_stride, u_stride, v_stride] = self.stride;
        let [src_y, src_u, src_v] = plane_data;
        if src_y.len() < y_stride * self.height
            || src_u.len() < u_stride * (self.height / 2)
            || src_v.len() < v_stride * (self.height / 2)
        {
            return Err(video_error("short decoded plane"));
        }

        nv12.clear();
        nv12.try_reserve(nv12_len).map_err(video_error)?;
        let (y, uv) = nv12.spare_capacity_mut()[..nv12_len].split_at_mut(y_len);
        for (dst, src) in y
            .chunks_exact_mut(self.width)
            .zip(src_y.chunks_exact(y_stride))
        {
            dst.write_copy_of_slice(&src[..self.width]);
        }
        for ((row, u), v) in uv
            .chunks_exact_mut(self.width)
            .zip(src_u.chunks_exact(u_stride))
            .zip(src_v.chunks_exact(v_stride))
        {
            for ((uv, &u), &v) in row.chunks_exact_mut(2).zip(u).zip(v) {
                uv.write_copy_of_slice(&[u, v]);
            }
        }
        self.release_frame(decoded.index())?;
        // Every visible luma and chroma byte was written above after the plane bounds checks.
        unsafe { nv12.set_len(nv12_len) };
        Ok(())
    }
}

impl Drop for V4l2MjpegDecoder {
    fn drop(&mut self) {
        if self.output_streaming {
            let _ = ioctl::streamoff(&self.device, INPUT);
        }
        let _ = ioctl::streamoff(&self.device, CAPTURE);
    }
}

pub(super) fn set_format(
    device: &mut File,
    queue: QueueType,
    size: Resolution,
    fourcc: &[u8; 4],
    planes: usize,
) -> Result<Format> {
    let requested = Format {
        width: size.width,
        height: size.height,
        pixelformat: fourcc.into(),
        plane_fmt: vec![PlaneLayout::default(); planes],
    };
    let actual: Format = ioctl::s_fmt(device, (queue, &requested)).map_err(video_error)?;
    if actual.width != size.width
        || actual.height != size.height
        || actual.pixelformat != fourcc.into()
        || actual.plane_fmt.len() != planes
    {
        return Err(video_error("decoder did not accept the requested format"));
    }
    Ok(actual)
}

pub(super) fn map_buffer(
    device: &File,
    queue: QueueType,
    index: usize,
    planes: usize,
) -> Result<Vec<PlaneMapping>> {
    let buffer = ioctl::querybuf::<QueryBuffer>(device, queue, index).map_err(video_error)?;
    if buffer.planes.len() != planes {
        return Err(video_error("decoder buffer has the wrong plane count"));
    }
    buffer
        .planes
        .iter()
        .map(|plane| ioctl::mmap(device, plane.mem_offset, plane.length).map_err(video_error))
        .collect()
}

pub(super) fn queue_buffer(
    device: &File,
    queue: QueueType,
    index: u32,
    sizes: &[usize],
) -> Result<()> {
    let mut buffer = QBuffer::<MmapHandle>::new(queue, index);
    buffer
        .planes
        .extend(sizes.iter().copied().map(QBufPlane::new));
    ioctl::qbuf::<_, ()>(device, buffer).map_err(video_error)
}

pub(super) fn dequeue(
    device: &File,
    queue: QueueType,
    events: PollFlags,
    deadline: Instant,
) -> Result<V4l2Buffer> {
    dequeue_with_memory(device, queue, events, deadline, MemoryType::Mmap)
}

pub(super) fn dequeue_with_memory(
    device: &File,
    queue: QueueType,
    events: PollFlags,
    deadline: Instant,
    memory: MemoryType,
) -> Result<V4l2Buffer> {
    dequeue_impl::<false>(device, queue, events, deadline, memory, &mut WaitParts::default(), false)
}

#[derive(Default)]
pub(super) struct WaitParts {
    pub poll: Duration,
    pub capture_dq: Duration,
}

pub(super) fn dequeue_encoded(
    device: &File,
    deadline: Instant,
    split: &mut WaitParts,
) -> Result<V4l2Buffer> {
    dequeue_impl::<true>(device, CAPTURE, PollFlags::POLLIN, deadline, MemoryType::Mmap, split, false)
}

fn dequeue_impl<const MEASURE: bool>(
    device: &File,
    queue: QueueType,
    events: PollFlags,
    deadline: Instant,
    memory: MemoryType,
    split: &mut WaitParts,
    mut poll_first: bool,
) -> Result<V4l2Buffer> {
    loop {
        if !std::mem::take(&mut poll_first) {
            let stamp = MEASURE.then(Instant::now);
            let result = ioctl::dqbuf::<V4l2Buffer>(device, queue, memory);
            if let Some(start) = stamp {
                split.capture_dq += start.elapsed();
            }
            match result {
                Ok(buffer) => return Ok(buffer),
                Err(IoctlConvertError::IoctlError(DqBufIoctlError::NotReady)) => {}
                Err(error) => return Err(video_error(error)),
            }
        }
        let time_left = deadline.saturating_duration_since(Instant::now());
        if time_left.is_zero() {
            return Err(video_error("completion timed out"));
        }
        let wait = PollTimeout::try_from(time_left).map_err(video_error)?;
        let mut fds = [PollFd::new(device.as_fd(), events)];
        let stamp = MEASURE.then(Instant::now);
        let result = poll(&mut fds, wait);
        if let Some(start) = stamp {
            split.poll += start.elapsed();
        }
        match result {
            Ok(0) => return Err(video_error("completion timed out")),
            Ok(_)
                if fds[0].revents().is_some_and(|flags| {
                    flags.intersects(PollFlags::POLLHUP | PollFlags::POLLNVAL | PollFlags::POLLERR)
                }) =>
            {
                return Err(video_error("device signalled an error"));
            }
            Ok(_) | Err(Errno::EINTR) => {}
            Err(error) => return Err(video_error(error)),
        }
    }
}

fn video_error(error: impl std::fmt::Display) -> AppError {
    AppError::VideoError(format!("V4L2 MJPEG: {error}"))
}
