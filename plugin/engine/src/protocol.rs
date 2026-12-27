#[cfg(target_os = "linux")]
use std::io::Write;
use std::io::{self, Read};

// The Meson VDEC's one compressed input slot has a 1 MiB allocation.
const MAX_JPEG: usize = 1024 * 1024 - (1024 + 7 + 512);

pub struct Jpeg {
    /// Immediately after the last compressed byte entered the engine.
    pub received: std::time::Instant,
    pub pts_ms: i64,
    pub data: Vec<u8>,
}

pub fn read_jpeg(input: &mut impl Read) -> io::Result<Option<Jpeg>> {
    let mut first = [0];
    if input.read(&mut first)? == 0 {
        return Ok(None);
    }
    let mut header = [0; 12];
    header[0] = first[0];
    input.read_exact(&mut header[1..])?;
    let pts_ms = i64::from_le_bytes(header[..8].try_into().unwrap());
    let length = u32::from_le_bytes(header[8..].try_into().unwrap()) as usize;
    if pts_ms < 0 || !(4..=MAX_JPEG).contains(&length) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "invalid JPEG forwarding header",
        ));
    }
    let mut data = vec![0; length];
    input.read_exact(&mut data)?;
    if !data.starts_with(&[0xff, 0xd8]) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "invalid JPEG marker",
        ));
    }
    Ok(Some(Jpeg {
        pts_ms,
        data,
        received: std::time::Instant::now(),
    }))
}

#[cfg(target_os = "linux")]
pub fn write_h264(output: &mut impl Write, pts_ms: i64, key: bool, data: &[u8]) -> io::Result<()> {
    let len = u32::try_from(data.len())
        .map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "H.264 frame too large"))?;
    let mut header = [0; 13];
    header[..8].copy_from_slice(&pts_ms.to_le_bytes());
    header[8..12].copy_from_slice(&len.to_le_bytes());
    header[12] = u8::from(key);
    output.write_all(&header)?;
    output.write_all(data)?;
    output.flush()
}

#[cfg(all(target_os = "linux", feature = "webrtc-output"))]
pub fn read_h264(input: &mut impl Read) -> io::Result<Option<crate::EncodedFrame>> {
    let mut header = [0u8; 13];
    if input.read(&mut header[..1])? == 0 {
        return Ok(None);
    }
    input.read_exact(&mut header[1..])?;
    let pts = i64::from_le_bytes(header[..8].try_into().unwrap());
    let length = u32::from_le_bytes(header[8..12].try_into().unwrap()) as usize;
    if pts < 0 || !(4..=16 * 1024 * 1024).contains(&length) || header[12] > 1 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "invalid H.264 forwarding header",
        ));
    }
    let mut data = vec![0; length];
    input.read_exact(&mut data)?;
    Ok(Some(crate::EncodedFrame {
        data: data.into(),
        pts,
        key: header[12].into(),
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn preserves_pts_and_reads_the_next_frame() {
        let mut source = Vec::new();
        for pts in [33i64, 66] {
            source.extend_from_slice(&pts.to_le_bytes());
            source.extend_from_slice(&4u32.to_le_bytes());
            source.extend_from_slice(&[0xff, 0xd8, 0xff, 0xd9]);
        }
        let mut input = source.as_slice();
        assert_eq!(read_jpeg(&mut input).unwrap().unwrap().pts_ms, 33);
        assert_eq!(read_jpeg(&mut input).unwrap().unwrap().pts_ms, 66);
        assert!(read_jpeg(&mut input).unwrap().is_none());
    }

    #[test]
    fn rejects_oversized_and_truncated_frames() {
        let mut header = [0u8; 12];
        header[8..].copy_from_slice(&u32::MAX.to_le_bytes());
        assert_eq!(
            read_jpeg(&mut &header[..]).err().unwrap().kind(),
            io::ErrorKind::InvalidData
        );
        assert_eq!(
            read_jpeg(&mut &header[..10]).err().unwrap().kind(),
            io::ErrorKind::UnexpectedEof
        );
    }
}
