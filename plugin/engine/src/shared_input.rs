//! Experimental shared compressed buffers. Only the decoder allocates storage.
//! VDEC OUTPUT index i and UVC CAPTURE index i refer to the same DMA-BUF.
use std::{fs::File, os::fd::AsRawFd};
use v4l2r::{
    bindings::{v4l2_create_buffers, v4l2_format},
    ioctl::{
        self, ExpbufFlags, QBufPlane, QBuffer, QueryBuffer, V4l2Buffer, V4l2PlanesWithBacking,
    },
    memory::{DmaBufHandle, MemoryType},
    Format, QueueType,
};

use crate::{mjpeg_v4l2::INPUT, AppError, Options, Result};

const MIB: u32 = 1 << 20;
const UVC: QueueType = QueueType::VideoCapture;
const READ: u64 = 1;
const END: u64 = 4;

fn err(e: impl std::fmt::Display) -> AppError {
    AppError::VideoError(format!("shared MJPEG: {e}"))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Layout {
    pub count: u32,
    pub bytes: u32,
    pub uvc_bytes: u32,
}

impl Layout {
    fn plan(size: u32, fps: u32) -> Result<Self> {
        if size == 0 || size > 4 * MIB || !matches!(fps, 30 | 60) {
            return Err(err("unsupported capture size or rate"));
        }
        Ok(Self {
            count: if fps == 60 { 3 } else { 2 },
            bytes: size.max(MIB),
            uvc_bytes: size,
        })
    }

    pub fn probe(options: &Options) -> Result<Option<Self>> {
        if !options.shared_input {
            return Ok(None);
        }
        let path = options
            .camera
            .as_deref()
            .ok_or_else(|| err("missing UVC"))?;
        if !path.to_string_lossy().starts_with("fd:")
            || options.cpu_count() != 0
            || (options.size.width, options.size.height) != (1920, 1080)
        {
            return Err(err("requires inherited 1080p hardware input"));
        }
        let file = crate::linux::open_device(path, true).map_err(err)?;
        let fmt = ioctl::g_fmt::<Format>(&file, UVC).map_err(err)?;
        if fmt.plane_fmt.len() != 1
            || fmt.pixelformat != b"MJPG".into()
            || (fmt.width, fmt.height) != (1920, 1080)
        {
            return Err(err("unexpected camera format"));
        }
        Self::plan(fmt.plane_fmt[0].sizeimage, options.fps).map(Some)
    }

    pub fn allocate(self, device: &File, mut fmt: Format) -> Result<()> {
        // Do not raise S_FMT sizeimage. This would switch the N1 decoder's
        // 2 MiB parser FIFO to 16 MiB. CREATE_BUFS only sizes the backing.
        if fmt.plane_fmt[0].sizeimage != MIB {
            return Err(err("expected the N1 1 MiB MJPEG format"));
        }
        let original = fmt.clone();
        fmt.plane_fmt[0].sizeimage = self.bytes;
        let request = v4l2_format::try_from((INPUT, &fmt)).map_err(err)?;
        let created: v4l2_create_buffers =
            ioctl::create_bufs(device, self.count, MemoryType::Mmap, request).map_err(err)?;
        if created.index != 0
            || created.count != self.count
            || ioctl::g_fmt::<Format>(device, INPUT).map_err(err)? != original
        {
            return Err(err("incomplete allocation or changed decoder format"));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Owner {
    App,
    Camera,
    Decoder,
}

#[derive(Debug)]
struct Owners(Vec<Owner>);
impl Owners {
    fn new(n: u32) -> Self {
        Self(vec![Owner::App; n as usize])
    }
    fn change(&mut self, i: u32, from: Owner, to: Owner) -> Result<()> {
        let live = self
            .0
            .get_mut(i as usize)
            .ok_or_else(|| err("unknown buffer"))?;
        if *live != from {
            return Err(err("buffer already belongs to the other queue"));
        }
        *live = to;
        Ok(())
    }
}

struct Slot {
    dma: DmaBufHandle<File>,
    mapping: ioctl::PlaneMapping,
}

pub(super) struct Pool {
    slots: Vec<Slot>,
    owners: Owners,
}

impl Pool {
    pub fn export(device: &File, layout: Layout) -> Result<Self> {
        let mut slots = Vec::new();
        for i in 0..layout.count as usize {
            let buf = ioctl::querybuf::<QueryBuffer>(device, INPUT, i).map_err(err)?;
            if buf.planes.len() != 1 || !(layout.bytes..=4 * MIB).contains(&buf.planes[0].length) {
                return Err(err("bad decoder allocation"));
            }
            let file = ioctl::expbuf::<File>(
                device,
                INPUT,
                i,
                0,
                ExpbufFlags::CLOEXEC | ExpbufFlags::RDWR,
            )
            .map_err(err)?;
            let len = file.metadata().map_err(err)?.len();
            if len < buf.planes[0].length as u64 || len > u64::from(4 * MIB) {
                return Err(err("bad export length"));
            }
            let dma = DmaBufHandle::from(file);
            let mapping = dma.map().map_err(err)?;
            slots.push(Slot { dma, mapping });
        }
        Ok(Self {
            slots,
            owners: Owners::new(layout.count),
        })
    }

    pub fn bytes(&self) -> usize {
        self.slots.iter().map(|s| s.mapping.size()).sum()
    }

    pub fn queue(&mut self, camera: &File, index: u32) -> Result<()> {
        self.owners.change(index, Owner::App, Owner::Camera)?;
        let slot = &self.slots[index as usize];
        let mut buf = QBuffer::<DmaBufHandle<File>>::new(UVC, index);
        let plane = QBufPlane::new_from_handle(&slot.dma, 0);
        if plane.0.length as usize != slot.mapping.size() {
            return Err(err("export length changed"));
        }
        buf.planes.push(plane);
        // A failed queue operation is fatal. Never try the other queue.
        ioctl::qbuf::<_, ()>(camera, buf).map_err(err)
    }

    pub fn receive(&mut self, buf: &V4l2Buffer, len: usize) -> Result<()> {
        let i = buf.index();
        self.owners.change(i, Owner::Camera, Owner::App)?;
        let slot = &self.slots[i as usize];
        let V4l2PlanesWithBacking::DmaBuf(mut planes) = buf.planes_with_backing_iter() else {
            return Err(err("camera did not return a DMA-BUF"));
        };
        let plane = planes.next().ok_or_else(|| err("missing UVC plane"))?;
        if plane.fd() != slot.dma.0.as_raw_fd() || len > slot.mapping.size() {
            return Err(err("camera returned the wrong backing"));
        }
        Ok(())
    }

    pub fn jpeg_ok(&self, i: u32, len: usize) -> Result<bool> {
        if self.owners.0.get(i as usize) != Some(&Owner::App) {
            return Err(err("slot not readable"));
        }
        let slot = &self.slots[i as usize];
        if len > slot.mapping.size() {
            return Err(err("JPEG too large"));
        }
        crate::software::sync(&slot.dma.0, READ)?;
        let valid = {
            let jpeg = &slot.mapping[..len];
            crate::direct::baseline422(jpeg)
        };
        crate::software::sync(&slot.dma.0, READ | END)?;
        Ok(valid)
    }

    pub fn submit(&mut self, i: u32) -> Result<()> {
        self.owners.change(i, Owner::App, Owner::Decoder)
    }
    pub fn release(&mut self, i: u32) -> Result<()> {
        self.owners.change(i, Owner::Decoder, Owner::App)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn limit_reserved_memory() {
        for (fps, count) in [(30, 2), (60, 3)] {
            for size in [1, MIB, MIB + 1, 4 * MIB] {
                let plan = Layout::plan(size, fps).unwrap();
                assert_eq!(plan.count, count);
                assert_eq!(plan.bytes, size.max(MIB));
                assert_eq!(plan.uvc_bytes, size);
            }
            assert!(Layout::plan(0, fps).is_err());
            assert!(Layout::plan(4 * MIB + 1, fps).is_err());
        }
        assert!(Layout::plan(MIB, 59).is_err());
    }

    #[test]
    fn never_requeue_before_parser_completion() {
        use Owner::*;
        let mut slots = Owners::new(3);
        for i in 0..3 {
            slots.change(i, App, Camera).unwrap();
        }
        slots.change(2, Camera, App).unwrap();
        slots.change(2, App, Decoder).unwrap();
        assert!(slots.change(2, App, Camera).is_err());
        assert!(slots.change(2, Camera, App).is_err());
        assert!(slots.change(0, Decoder, App).is_err());
        assert!(slots.change(3, Decoder, App).is_err());
        slots.change(2, Decoder, App).unwrap();
        assert!(slots.change(2, Decoder, App).is_err());
        slots.change(2, App, Camera).unwrap();
        assert_eq!(slots.0, vec![Camera; 3]);
    }
}
