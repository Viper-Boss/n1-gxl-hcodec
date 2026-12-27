// SPDX-License-Identifier: AGPL-3.0-only
//! Lazy FU-A for single-slice Annex B pictures. The ordinary payloader
//! retains ownership of parameter sets, SEI and unusual access units.
use super::{EncodedFrame, Header, Packet, Packetizer, RTP_PAYLOAD};
use bytes::Bytes;
use memchr::memmem;

const CHUNK: usize = RTP_PAYLOAD - 2;
const START: &[u8] = &[0, 0, 1];

fn strip_prefix(data: &[u8]) -> Option<&[u8]> {
    data.strip_prefix(START)
        .or_else(|| data.strip_prefix(&[0, 0, 0, 1]))
}

// A complete SPS + PPS + optional SEI + one IDR clears any partial
// parameter sets in the library. Other layouts keep using its state.
fn idr_offset(data: &[u8]) -> Option<usize> {
    strip_prefix(data)?;
    let mut starts = memmem::find_iter(data, START).map(|p| p + START.len());
    let sps = starts.next()?;
    let pps = starts.next()?;
    if *data.get(sps)? & 31 != 7 || *data.get(pps)? & 31 != 8 {
        return None;
    }
    while let Some(pos) = starts.next() {
        match *data.get(pos)? & 0x9f {
            6 => continue,
            5 if starts.next().is_none() => return Some(pos),
            _ => return None,
        }
    }
    None
}

pub(super) struct Fragments<'a> {
    remaining: &'a [u8],
    tag: u8,
    first: bool,
    sequence: u16,
    timestamp: u32,
}

impl Packetizer {
    fn fragments<'a>(&mut self, nal: &'a [u8], pts: i64) -> Fragments<'a> {
        let sequence = self.sequence;
        let remaining = &nal[1..];
        // Reserve the complete sequence range even if the sender disconnects.
        self.sequence = self
            .sequence
            .wrapping_add(remaining.len().div_ceil(CHUNK) as u16);
        Fragments {
            remaining,
            tag: nal[0],
            first: true,
            sequence,
            timestamp: self.origin.wrapping_add((pts as u32).wrapping_mul(90)),
        }
    }
}

impl Iterator for Fragments<'_> {
    type Item = Packet;

    fn next(&mut self) -> Option<Self::Item> {
        if self.remaining.is_empty() {
            return None;
        }
        let (chunk, rest) = self.remaining.split_at(self.remaining.len().min(CHUNK));
        let last = rest.is_empty();
        let mut payload = Vec::with_capacity(chunk.len() + 2);
        payload.push(28 | (self.tag & 0x60));
        payload.push((self.tag & 31) | (u8::from(self.first) << 7) | (u8::from(last) << 6));
        payload.extend_from_slice(chunk);
        self.first = false;
        self.remaining = rest;
        let sequence_number = self.sequence;
        self.sequence = self.sequence.wrapping_add(1);
        Some(Packet {
            header: Header {
                version: 2,
                sequence_number,
                timestamp: self.timestamp,
                marker: last,
                ..Default::default()
            },
            payload: Bytes::from(payload),
        })
    }
}

pub(super) enum Batch<'a> {
    Ready(std::vec::IntoIter<Packet>),
    Lazy(std::iter::Chain<std::vec::IntoIter<Packet>, Fragments<'a>>),
}

impl Packetizer {
    pub(super) fn prepare<'a>(&mut self, frame: &'a EncodedFrame) -> Result<Batch<'a>, rtp::Error> {
        if frame.key != 0 {
            let offset = idr_offset(&frame.data);
            self.stream_ready = offset.is_some();
            if let Some(pos) = offset.filter(|&p| frame.data.len() - p > RTP_PAYLOAD) {
                // Feed the library through the IDR header to flush SPS/PPS
                // exactly as usual. The final one-byte NAL is never sent.
                let head = EncodedFrame {
                    data: frame.data.slice(..=pos),
                    pts: frame.pts,
                    key: frame.key,
                };
                let start = self.sequence;
                let mut prefix = self.packets(&head)?;
                if let Some(end) = prefix.pop() {
                    if end.header.marker && end.payload.as_ref() == &frame.data[pos..=pos] {
                        self.sequence = end.header.sequence_number;
                        let tail = self.fragments(&frame.data[pos..], frame.pts);
                        return Ok(Batch::Lazy(prefix.into_iter().chain(tail)));
                    }
                }
                // Unexpected library behavior. Replay the self-contained
                // parameter sets from the original sequence number.
                self.sequence = start;
                self.stream_ready = false;
            }
        } else if self.stream_ready {
            let nal = strip_prefix(&frame.data).unwrap_or_default();
            if !nal.is_empty() && nal[0] & 0x9f == 1 && memmem::find(nal, START).is_none() {
                if nal.len() > RTP_PAYLOAD {
                    let tail = self.fragments(nal, frame.pts);
                    return Ok(Batch::Lazy(Vec::new().into_iter().chain(tail)));
                }
                // The library already shares the original buffer for small slices.
            } else {
                self.stream_ready = false;
            }
        }
        self.packets(frame).map(|v| Batch::Ready(v.into_iter()))
    }
}

impl Batch<'_> {
    pub(super) fn is_empty(&self) -> bool {
        matches!(self, Self::Ready(p) if p.len() == 0)
    }
}

impl Iterator for Batch<'_> {
    type Item = Packet;
    fn next(&mut self) -> Option<Packet> {
        match self {
            Self::Ready(p) => p.next(),
            Self::Lazy(p) => p.next(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn compare(data: &[(bool, Vec<u8>)]) -> usize {
        let mut from = Packetizer::new();
        let mut to = Packetizer::new();
        from.sequence = 65534;
        to.sequence = from.sequence;
        from.origin = u32::MAX - 42;
        to.origin = from.origin;
        let mut fast = 0;
        for (i, (key, sample)) in data.iter().enumerate() {
            let f = EncodedFrame {
                data: sample.clone().into(),
                pts: i as i64 * 33 + 1,
                key: i32::from(*key),
            };
            let expected = from.packets(&f).unwrap();
            let batch = to.prepare(&f).unwrap();
            fast += usize::from(matches!(&batch, Batch::Lazy(_)));
            assert_eq!(expected, batch.collect::<Vec<_>>(), "frame {i}");
            assert_eq!(from.sequence, to.sequence);
        }
        fast
    }

    fn slice(n: usize) -> Vec<u8> {
        let mut d = vec![0, 0, 0, 1, 0x41];
        d.resize(n + 4, 0x55);
        d
    }
    fn key() -> Vec<u8> {
        vec![
            0, 0, 1, 0x67, 66, 0, 40, 0, 0, 1, 0x68, 1, 0, 0, 1, 6, 5, 0, 0, 1, 0x65, 1,
        ]
    }
    #[test]
    fn mtu_prefixes_and_wrapping_headers() {
        for prefix in [3, 4] {
            for tag in [1, 33, 65, 97] {
                let mut input = vec![(true, key())];
                for n in [1, 2, 1149, 1150, 1151, 2296, 2297, 2298, 65536] {
                    let mut b = slice(n);
                    b[4] = tag;
                    input.push((false, b[4 - prefix..].to_vec()));
                }
                assert_eq!(compare(&input), 5);
            }
        }
    }

    #[test]
    fn respects_pending_parameter_sets_and_unusual_layouts() {
        let large = slice(3500);
        let mut multiple = large.clone();
        multiple.extend_from_slice(&[0, 0, 0, 0, 1, 0x41, 1]);
        let mut late = key();
        late.extend_from_slice(&[0, 0, 1, 0x67, 5, 0, 0, 1, 0x68, 8]);
        assert_eq!(
            compare(&[
                (true, vec![0, 0, 1, 0x67, 1]),
                (true, vec![0, 0, 1, 0x68, 2]),
                (false, large.clone()),
                (true, late),
                (false, large.clone()),
                (true, key()),
                (false, multiple),
                (false, vec![]),
                (false, vec![0, 0, 1]),
                (false, vec![0x41; 3000]),
                (true, key()),
                (false, large)
            ]),
            1
        );
    }

    #[test]
    fn streams_only_a_final_single_idr_and_keeps_prefix_markers() {
        let mut idr = key();
        idr.resize(70000, 0x33);
        let mut more = idr.clone();
        more.extend_from_slice(&[0, 0, 1, 0x65, 0x22]);
        let mut sei = vec![0, 0, 0, 1, 0x67, 66, 0, 40, 0, 0, 1, 0x68, 1, 0, 0, 1, 0x06];
        sei.resize(4500, 0x44);
        sei.extend_from_slice(&[0, 0, 0, 1, 0x65]);
        sei.resize(13000, 0x77);
        assert_eq!(
            compare(&[(true, idr), (false, slice(3400)), (true, more), (true, sei)]),
            3
        );
    }

    #[test]
    fn abandoned_batch_reserves_all_sequence_numbers() {
        let mut p = Packetizer::new();
        p.sequence = 65535;
        let f = EncodedFrame {
            data: slice(2600).into(),
            pts: 0,
            key: 0,
        };
        assert_eq!(
            p.prepare(&f)
                .unwrap()
                .next()
                .unwrap()
                .header
                .sequence_number,
            65535
        );
        assert_eq!(
            p.prepare(&f)
                .unwrap()
                .next()
                .unwrap()
                .header
                .sequence_number,
            2
        );
    }
}
