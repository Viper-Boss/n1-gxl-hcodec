//! GXL MJPEG decode and H.264 encode with shared V4L2 capture buffers.

use std::fs::File;
use std::path::Path;
use std::sync::Arc;
use std::time::{Duration, Instant};

use bytes::Bytes;
use v4l2r::bindings::{
    v4l2_control, v4l2_fract, v4l2_streamparm, V4L2_CID_MPEG_VIDEO_BITRATE,
    V4L2_CID_MPEG_VIDEO_FORCE_KEY_FRAME, V4L2_CID_MPEG_VIDEO_GOP_SIZE,
    V4L2_CID_MPEG_VIDEO_H264_I_FRAME_QP,
};
use v4l2r::ioctl::{
    self, BufferFlags, Capability, MemoryConsistency, PlaneMapping, QBufPlane, QBuffer, V4l2Buffer,
};
use v4l2r::memory::{DmaBufHandle, MemoryType};

use super::mjpeg_v4l2::{
    dequeue_encoded, WaitParts, map_buffer, queue_buffer, set_format, V4l2MjpegDecoder, CAPTURE, INPUT,
};
use crate::mailbox::Mailbox;
use crate::{AppError, EncodedFrame, Resolution, Result};

const ENCODE_TIMEOUT: Duration = Duration::from_secs(2);
/// Private control of the guarded encoder module, V4L2_CID_USER_BASE + 0x1f00.
const N1_JPEG_BYTES: u32 = 0x0098_2800;
pub(super) const MAX_CONSECUTIVE_FRAME_ERRORS: u8 = 3;

nix::ioctl_readwrite!(set_control_ioctl, b'V', 28, v4l2_control);

pub(super) type DmaPlanes = Arc<Vec<DmaBufHandle<File>>>;

pub(super) fn decoder_plane_sizes(decoded: &V4l2Buffer) -> Result<[usize; 3]> {
    let mut bytes_used = [0; 3];
    for (length, layout) in bytes_used.iter_mut().zip(decoded.planes_iter()) {
        if layout.data_offset.copied().unwrap_or(0) != 0 {
            return Err(video_error("unexpected decoder plane offset"));
        }
        *length = *layout.bytesused as usize;
    }
    Ok(bytes_used)
}

// The slot comes from VDEC DQBUF, never from a round-robin prediction.
// The exported plane vector lives for the entire encoder session.
fn input_index<T>(
    fixed: bool,
    slot: Option<u32>,
    exported: &[Arc<Vec<T>>],
    planes: &[T],
) -> Result<u32> {
    if planes.len() != 3 {
        return Err(video_error("expected three source planes"));
    }
    if !fixed {
        return Ok(0);
    }
    let slot = slot.ok_or_else(|| video_error("missing VDEC lease"))?;
    if !exported
        .get(slot as usize)
        .is_some_and(|v| std::ptr::eq(v.as_slice(), planes))
    {
        return Err(video_error("VDEC lease and exported planes differ"));
    }
    Ok(slot)
}

#[derive(Default)]
struct Imports {
    last: [Option<u32>; 7],
    bound: u64,
    changed: u64,
    reused: u64,
    queue_ns: u128,
}

impl Imports {
    fn record(&mut self, index: u32, slot: u32, elapsed: Duration) {
        match self.last[index as usize].replace(slot) {
            None => self.bound += 1,
            Some(old) if old != slot => self.changed += 1,
            Some(_) => self.reused += 1,
        }
        self.queue_ns += elapsed.as_nanos();
    }

    fn report(&self, count: u32) {
        eprintln!(
            r#"{{"hcodec_indices":{},"binds":{},"changes":{},"reuses":{},"qbuf_ns":{}}}"#,
            count,
            self.bound,
            self.changed,
            self.reused,
            self.queue_ns
        );
    }
}

pub(super) struct DmaH264Encoder {
    device: File,
    fixed: bool,
    tuned: bool,
    managed: Option<Arc<Mailbox>>,
    imports: Imports,
    input_count: u32,
    pub(super) sources: Vec<DmaPlanes>,
    output: Vec<PlaneMapping>,
    pub(super) sizes: [usize; 3],
    pub(super) strides: [usize; 3],
    output_streaming: bool,
    jpeg_bt601_full_range: bool,
    sps_minimum_level: u8,
    idr_floor: i32,
    size_hint: bool,
}

impl DmaH264Encoder {
    /// Size of the JPEG behind the next QBUF, for the adaptive IDR guard. Only
    /// the guarded encoder module has this control. Call right before
    /// `encode_planes` from the single submitting thread.
    pub(super) fn set_jpeg_size(&self, bytes: usize) -> Result<()> {
        if !self.size_hint {
            return Ok(());
        }
        // Zero means unknown, which the driver treats as a risky picture.
        let value = if (4..=1 << 20).contains(&bytes) { bytes as i32 } else { 0 };
        set_control(&self.device, N1_JPEG_BYTES, value)
    }

    pub(super) fn open(
        decoder: Option<&V4l2MjpegDecoder>,
        path: &Path,
        resolution: Resolution,
        fps: u32,
        bitrate: u32,
        gop: u32,
        jpeg_bt601_full_range: bool,
        fixed: bool,
        tuned: bool,
        assist: bool,
        managed: Option<Arc<Mailbox>>,
    ) -> Result<Self> {
        let mut device = crate::linux::open_device(path, true).map_err(video_error)?;
        let cap = ioctl::querycap::<Capability>(&device).map_err(video_error)?;
        if cap.driver != "meson-venc-h264" {
            return Err(video_error("expected the Meson H.264 encoder"));
        }
        let input = set_format(&mut device, INPUT, resolution, b"YM12", 3)?;
        set_format(&mut device, CAPTURE, resolution, b"H264", 1)?;
        let sources: Vec<DmaPlanes> = decoder
            .map(|source| source.export_capture(&input))
            .transpose()?
            .unwrap_or_default()
            .into_iter()
            .map(Arc::new)
            .collect();
        let sizes = [0, 1, 2].map(|i| input.plane_fmt[i].sizeimage as usize);
        let strides = [0, 1, 2].map(|i| input.plane_fmt[i].bytesperline as usize);
        let mut params: v4l2_streamparm = ioctl::g_parm(&device, INPUT).map_err(video_error)?;
        params.parm.output.timeperframe = v4l2_fract {
            numerator: 1,
            denominator: fps.max(1),
        };
        ioctl::s_parm::<_, v4l2_streamparm>(&device, params).map_err(video_error)?;
        set_control(&device, V4L2_CID_MPEG_VIDEO_BITRATE, bps(bitrate))?;
        set_control(&device, V4L2_CID_MPEG_VIDEO_GOP_SIZE, gop as i32)?;
        // On the N1, 1080p CPU-produced I420 repeatedly failed on the first
        // IDR at 26. The decoder-owned DMA buffers worked at the default.
        let idr_floor = if decoder.is_none() && resolution.height == 1080 {
            set_control(&device, V4L2_CID_MPEG_VIDEO_H264_I_FRAME_QP, 32)?;
            32
        } else {
            26
        };

        let flags = MemoryConsistency::empty();
        if fixed && (managed.is_none() || sources.len() != 4) {
            return Err(video_error("fixed imports require four VDEC surfaces"));
        }
        // Only the DMA-BUF descriptor table grows. Keep a single encoded output.
        if tuned && (fixed || (managed.is_some() && fps != 30) || sources.len() != 4) {
            return Err(video_error("enhanced imports require four VDEC surfaces"));
        }
        // CPU assist imports one software surface at index 4.
        let count = match (tuned, fps, assist) {
            (true, 60, _) => 7,
            (true, 30, true) => 5,
            _ if fixed || tuned => 4,
            _ => 1,
        };
        let granted = ioctl::reqbufs::<usize>(&device, INPUT, MemoryType::DmaBuf, count, flags)
            .map_err(video_error)?;
        if granted != count as usize {
            let _ = ioctl::reqbufs::<usize>(&device, INPUT, MemoryType::DmaBuf, 0, flags);
            return Err(video_error("unexpected encoder input count"));
        }
        if ioctl::reqbufs::<usize>(&device, CAPTURE, MemoryType::Mmap, 1, flags)
            .map_err(video_error)?
            != 1
        {
            return Err(video_error("unexpected encoder queue size"));
        }
        // The unmodified module rejects the control. Work without the hint then.
        let size_hint = assist && set_control(&device, N1_JPEG_BYTES, 0).is_ok();
        let output = map_buffer(&device, CAPTURE, 0, 1)?;
        queue_buffer(&device, CAPTURE, 0, &[0])?;
        ioctl::streamon(&device, CAPTURE).map_err(video_error)?;
        Ok(Self {
            device,
            sources,
            fixed,
            tuned,
            managed,
            imports: Imports::default(),
            input_count: count,
            output,
            sizes,
            strides,
            output_streaming: false,
            idr_floor,
            size_hint,
            jpeg_bt601_full_range,
            sps_minimum_level: crate::h264_color::gxl_minimum_level(
                resolution.width,
                resolution.height,
                fps,
                bitrate,
            ),
        })
    }

    // The driver recreates its planar instance after an error. Never decrease
    // the floor on a later failure. Keep the limit on consecutive failures.
    pub(super) fn recover_idr(&mut self) -> Result<()> {
        self.idr_floor = (self.idr_floor + 6).min(44);
        set_control(
            &self.device,
            V4L2_CID_MPEG_VIDEO_H264_I_FRAME_QP,
            self.idr_floor,
        )
    }

    pub(super) fn encode_planes(
        &mut self,
        slot: Option<u32>,
        sources: &[DmaBufHandle<File>],
        bytes_used: [usize; 3],
        pts: i64,
        request_idr: bool,
        parts: &mut crate::timing::Parts,
    ) -> Result<Option<EncodedFrame>> {
        let start_submit = Instant::now();
        let index = if self.tuned && matches!(slot, Some(4..=6)) && sources.len() == 3 {
            // Only SoftwareLease can supply these additional three indices.
            slot.unwrap()
        } else {
            input_index(self.fixed || self.tuned, slot, &self.sources, sources)?
        };
        if index >= self.input_count {
            return Err(video_error("slot outside the negotiated input table"));
        }
        if request_idr {
            set_control(&self.device, V4L2_CID_MPEG_VIDEO_FORCE_KEY_FRAME, 0)?;
        }
        let mut input = QBuffer::<DmaBufHandle<File>>::new(INPUT, index);
        for ((source, bytes_used), required) in sources.iter().zip(bytes_used).zip(self.sizes) {
            if bytes_used < required {
                return Err(video_error(
                    "decoder output plane is too small for encoding",
                ));
            }
            input
                .planes
                .push(QBufPlane::new_from_handle(source, bytes_used));
        }
        let before = self.managed.as_ref().map(|_| Instant::now());
        let qbuf_start = Instant::now();
        ioctl::qbuf::<_, ()>(&self.device, input).map_err(video_error)?;
        let qbuf = qbuf_start.elapsed();
        if let (Some(start), Some(slot)) = (before, slot) {
            self.imports.record(index, slot, start.elapsed());
            let frames = self.imports.bound + self.imports.changed + self.imports.reused;
            if frames == 1 || frames % 30 == 0 {
                self.imports.report(self.input_count);
            }
        }
        if !self.output_streaming {
            ioctl::streamon(&self.device, INPUT).map_err(video_error)?;
            self.output_streaming = true;
        }
        let start_capture = Instant::now();
        let mut split = WaitParts::default();
        let encoded = dequeue_encoded(&self.device, Instant::now() + ENCODE_TIMEOUT, &mut split)
            .map_err(|e| crate::fault::mark("hcodec_wait", video_error(e)))?;
        let start_output = Instant::now();
        let consumed = ioctl::dqbuf::<V4l2Buffer>(&self.device, INPUT, MemoryType::DmaBuf)
            .map_err(video_error)?;
        let start_finish = Instant::now();
        if consumed.index() != index || encoded.index() != 0 {
            return Err(video_error("unexpected HCODEC completion index"));
        }
        if encoded.flags().contains(BufferFlags::ERROR)
            || consumed.flags().contains(BufferFlags::ERROR)
        {
            queue_buffer(&self.device, CAPTURE, encoded.index(), &[0])?;
            return Ok(None);
        }
        let layout = encoded
            .planes_iter()
            .next()
            .ok_or_else(|| video_error("missing H.264 bitstream plane"))?;
        let start = layout.data_offset.copied().unwrap_or(0) as usize;
        let packet = self.output[0]
            .get(start..*layout.bytesused as usize)
            .filter(|data| !data.is_empty())
            .ok_or_else(|| video_error("invalid H.264 bitstream bounds"))?;
        let key = i32::from(encoded.flags().contains(BufferFlags::KEYFRAME));
        let tagged = if key == 1 {
            crate::h264_color::annotate_gxl_sps(
                packet,
                self.sps_minimum_level,
                self.jpeg_bt601_full_range,
            )
        } else {
            None
        };
        let data = tagged.map_or_else(|| Bytes::copy_from_slice(packet), Bytes::from);
        queue_buffer(&self.device, CAPTURE, encoded.index(), &[0])?;
        *parts = crate::timing::Parts {
            ingest_us: None,
            qbuf_us: crate::timing::us(qbuf),
            poll_us: crate::timing::us(split.poll),
            capture_dq_us: crate::timing::us(split.capture_dq),
            submit_us: crate::timing::us(start_capture.duration_since(start_submit)),
            capture_us: crate::timing::us(start_output.duration_since(start_capture)),
            output_us: crate::timing::us(start_finish.duration_since(start_output)),
            finish_us: crate::timing::us(start_finish.elapsed()),
        };
        Ok(Some(EncodedFrame { data, key, pts }))
    }
}

impl Drop for DmaH264Encoder {
    fn drop(&mut self) {
        let input_ok = !self.output_streaming || ioctl::streamoff(&self.device, INPUT).is_ok();
        let output_ok = ioctl::streamoff(&self.device, CAPTURE).is_ok();
        if let Some(mailbox) = &self.managed {
            // The inherited descriptor can outlive our duplicate. Explicitly
            // release imported planes while the VDEC exports are still valid.
            let released = matches!(
                ioctl::reqbufs::<usize>(
                    &self.device,
                    INPUT,
                    MemoryType::DmaBuf,
                    0,
                    MemoryConsistency::empty()
                ),
                Ok(0)
            );
            self.imports.report(self.input_count);
            eprintln!(
                "HCODEC_RELEASE {} {} {}",
                u8::from(input_ok),
                u8::from(output_ok),
                u8::from(released)
            );
            if !input_ok || !output_ok || !released {
                mailbox.finish(Some(std::io::Error::other("HCODEC import cleanup failed")));
            }
        }
    }
}

fn set_control(device: &File, id: u32, value: i32) -> Result<()> {
    use std::os::fd::AsRawFd;
    let mut control = v4l2_control { id, value };
    // The V4L2 ioctl accesses this control only for the duration of the call.
    unsafe { set_control_ioctl(device.as_raw_fd(), &mut control) }.map_err(video_error)?;
    Ok(())
}

fn bps(kbps: u32) -> i32 {
    kbps.saturating_mul(1000).min(i32::MAX as u32) as i32
}

fn video_error(error: impl std::fmt::Display) -> AppError {
    AppError::VideoError(format!("Meson DMA MJPEG to H.264: {error}"))
}

#[cfg(test)]
mod import_tests {
    use super::*;

    #[test]
    fn binding_follows_the_lease_and_rejects_a_different_allocation() {
        let planes: Vec<_> = (0..4).map(|_| Arc::new(vec![1, 2, 3])).collect();
        for i in [3, 1, 1, 2, 0] {
            let view = &planes[i as usize];
            assert_eq!(input_index(true, Some(i), &planes, view).unwrap(), i);
            assert_eq!(input_index(false, Some(i), &planes, view).unwrap(), 0);
        }
        for wrong in [None, Some(0), Some(4), Some(u32::MAX)] {
            assert!(input_index(true, wrong, &planes, &planes[1]).is_err());
        }
        assert!(input_index(true, Some(1), &planes, &[1, 2, 3]).is_err());
        assert!(input_index(true, Some(1), &planes, &planes[1][..2]).is_err());
    }

    #[test]
    fn managed_assist_reuses_fifth_import_without_rebinding_vdec() {
        let mut imports = Imports::default();
        for index in [0, 1, 2, 3, 4, 0, 4] {
            imports.record(index, index, Duration::ZERO);
        }
        assert_eq!((imports.bound, imports.changed, imports.reused), (5, 0, 2));
    }

    #[test]
    fn distinguishes_initial_binding_from_reuse_and_rebinding() {
        let mut single = Imports::default();
        let mut fixed = Imports::default();
        for slot in [3, 1, 1, 2, 0, 2] {
            single.record(0, slot, Duration::from_nanos(20));
            fixed.record(slot, slot, Duration::from_nanos(20));
        }
        assert_eq!((single.bound, single.changed, single.reused), (1, 4, 1));
        assert_eq!((fixed.bound, fixed.changed, fixed.reused), (4, 0, 2));
        assert_eq!(fixed.queue_ns, 120);
    }
}
