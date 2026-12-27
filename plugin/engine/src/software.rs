use std::fs::File;
use std::os::fd::{AsRawFd, FromRawFd};
use std::path::Path;

use nix::errno::Errno;
use v4l2r::ioctl::PlaneMapping;
use v4l2r::memory::DmaBufHandle;

use crate::{AppError, Resolution, Result};

#[repr(C)]
struct HeapAllocation {
    len: u64,
    fd: u32,
    fd_flags: u32,
    heap_flags: u64,
}

nix::ioctl_readwrite!(heap_alloc, b'H', 0, HeapAllocation);
nix::ioctl_write_ptr!(dma_sync, b'b', 0, u64);

const DMA_SYNC_WRITE: u64 = 2;
const DMA_SYNC_END: u64 = 4;

type Decode = unsafe extern "C" fn(
    *const u8,
    usize,
    *mut u8,
    i32,
    *mut u8,
    i32,
    *mut u8,
    i32,
    i32,
    i32,
    i32,
    i32,
) -> i32;

#[cfg(feature = "static-yuv")]
extern "C" {
    fn MJPGToI420(
        sample: *const u8,
        sample_size: usize,
        y: *mut u8,
        y_stride: i32,
        u: *mut u8,
        u_stride: i32,
        v: *mut u8,
        v_stride: i32,
        src_width: i32,
        src_height: i32,
        dst_width: i32,
        dst_height: i32,
    ) -> i32;
}

pub(super) struct YuvDecoder {
    decode: Decode,
    #[cfg(not(feature = "static-yuv"))]
    _library: libloading::Library,
}

impl YuvDecoder {
    pub(super) fn open() -> Result<Self> {
        #[cfg(feature = "static-yuv")]
        return Ok(Self { decode: MJPGToI420 });
        #[cfg(not(feature = "static-yuv"))]
        {
            let path = std::env::var_os("N1_CODEC_LIBYUV").unwrap_or_else(|| "libyuv.so.0".into());
            // Keep the library loaded for the lifetime of its function pointer.
            let library = unsafe { libloading::Library::new(path) }.map_err(error)?;
            let decode = unsafe { *library.get::<Decode>(b"MJPGToI420\0").map_err(error)? };
            Ok(Self {
                decode,
                _library: library,
            })
        }
    }

    fn convert(
        &self,
        jpeg: &[u8],
        maps: &mut [PlaneMapping; 3],
        strides: [usize; 3],
        size: Resolution,
    ) -> bool {
        let [y, u, v] = maps;
        let [w, h] = [size.width as i32, size.height as i32];
        // Plane extents are checked at allocation and match the encoder's I420 geometry.
        unsafe {
            (self.decode)(
                jpeg.as_ptr(),
                jpeg.len(),
                y.as_mut_ptr(),
                strides[0] as i32,
                u.as_mut_ptr(),
                strides[1] as i32,
                v.as_mut_ptr(),
                strides[2] as i32,
                w,
                h,
                w,
                h,
            ) == 0
        }
    }
}

pub(super) struct SoftwareBuffer {
    pub(super) planes: [DmaBufHandle<File>; 3],
    maps: [PlaneMapping; 3],
    strides: [usize; 3],
    size: Resolution,
}

impl SoftwareBuffer {
    pub(super) fn allocate(
        heap: &File,
        sizes: [usize; 3],
        strides: [usize; 3],
        size: Resolution,
    ) -> Result<Self> {
        let plane = |i: usize| {
            let divisor = if i == 0 { 1 } else { 2 };
            let visible = (
                size.width as usize / divisor,
                size.height as usize / divisor,
            );
            if strides[i] < visible.0 || sizes[i] / strides[i] < visible.1 {
                return Err(error("invalid planar encoder geometry"));
            }
            let mut args = HeapAllocation {
                len: sizes[i] as u64,
                fd: 0,
                fd_flags: (libc::O_RDWR | libc::O_CLOEXEC) as u32,
                heap_flags: 0,
            };
            // The heap ioctl returns a new descriptor owned by this process.
            unsafe { heap_alloc(heap.as_raw_fd(), &mut args) }.map_err(error)?;
            let fd = DmaBufHandle::from(unsafe { File::from_raw_fd(args.fd as i32) });
            let map = fd.map().map_err(error)?;
            Ok((fd, map))
        };
        let (y, y_map) = plane(0)?;
        let (u, u_map) = plane(1)?;
        let (v, v_map) = plane(2)?;
        Ok(Self {
            planes: [y, u, v],
            maps: [y_map, u_map, v_map],
            strides,
            size,
        })
    }

    pub(super) fn decode(&mut self, yuv: &YuvDecoder, jpeg: &[u8]) -> Result<bool> {
        for (index, plane) in self.planes.iter().enumerate() {
            if let Err(failure) = sync(&plane.0, DMA_SYNC_WRITE) {
                for previous in &self.planes[..index] {
                    let _ = sync(&previous.0, DMA_SYNC_WRITE | DMA_SYNC_END);
                }
                return Err(failure);
            }
        }

        let decoded = yuv.convert(jpeg, &mut self.maps, self.strides, self.size);
        if decoded {
            for (index, map) in self.maps.iter_mut().enumerate() {
                let divisor = if index == 0 { 1 } else { 2 };
                pad_plane(
                    map,
                    self.strides[index],
                    self.size.width as usize / divisor,
                    self.size.height as usize / divisor,
                );
            }
        }

        let mut first_failure = None;
        for plane in &self.planes {
            if let Err(failure) = sync(&plane.0, DMA_SYNC_WRITE | DMA_SYNC_END) {
                first_failure.get_or_insert(failure);
            }
        }
        first_failure.map_or(Ok(decoded), Err)
    }
}

pub(super) fn open_heap(path: &Path) -> Result<File> {
    crate::linux::open_device(path, false).map_err(error)
}

pub(super) fn sync(file: &File, flags: u64) -> Result<()> {
    loop {
        // Only the worker that owns this buffer can enter its CPU access interval.
        match unsafe { dma_sync(file.as_raw_fd(), &flags) } {
            Ok(_) => return Ok(()),
            Err(Errno::EINTR) => continue,
            Err(failure) => return Err(error(failure)),
        }
    }
}

fn pad_plane(data: &mut [u8], stride: usize, width: usize, height: usize) {
    let visible = height * stride;
    for row in data[..visible].chunks_exact_mut(stride) {
        let edge = row[width - 1];
        row[width..].fill(edge);
    }
    let (visible, padding) = data.split_at_mut(visible);
    let last_row = &visible[visible.len() - stride..];
    for row in padding.chunks_mut(stride) {
        row.copy_from_slice(&last_row[..row.len()]);
    }
}

fn error(value: impl std::fmt::Display) -> AppError {
    AppError::VideoError(format!("CPU MJPEG path: {value}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repeats_the_visible_edge_into_encoder_padding() {
        let mut bytes = [1, 2, 0, 0, 3, 4, 0, 0, 0, 0, 0, 0];
        pad_plane(&mut bytes, 4, 2, 2);
        assert_eq!(bytes, [1, 2, 2, 2, 3, 4, 4, 4, 3, 4, 4, 4]);
    }

    #[test]
    fn decodes_synthetic_mjpeg_into_the_same_three_plane_layout() {
        fn map(length: u64) -> PlaneMapping {
            let fd =
                unsafe { libc::memfd_create(c"n1-jpeg-test".as_ptr(), libc::MFD_CLOEXEC as u32) };
            assert!(fd >= 0);
            let file = unsafe { File::from_raw_fd(fd) };
            file.set_len(length).unwrap();
            v4l2r::ioctl::mmap(&file, 0, length as u32).unwrap()
        }
        let mut maps = [map(640 * 368), map(320 * 184), map(320 * 184)];
        let yuv = YuvDecoder::open().unwrap();
        assert!(yuv.convert(
            include_bytes!("../tests/fixtures/synthetic-422.jpg"),
            &mut maps,
            [640, 320, 320],
            Resolution {
                width: 640,
                height: 360
            }
        ));
        let sample = [
            maps[0][90 * 640 + 80],
            maps[1][45 * 320 + 40],
            maps[2][45 * 320 + 40],
        ];
        assert!(
            sample
                .into_iter()
                .zip([91u8, 87, 225])
                .all(|(a, b)| a.abs_diff(b) <= 2),
            "{sample:?}"
        );
    }
}
