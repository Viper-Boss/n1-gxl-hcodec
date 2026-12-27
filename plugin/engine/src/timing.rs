// SPDX-License-Identifier: AGPL-3.0-only
//! Bounded per-interval statistics. Timestamps start in the encoder thread.
//! The CAPTURE interval includes driver scheduling and hardware execution.
use std::time::Duration;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(crate) struct Parts {
    pub ingest_us: Option<u64>,
    // Nested intervals. Do not add these to submit_us or capture_us.
    pub qbuf_us: u64,
    pub poll_us: u64,
    pub capture_dq_us: u64,
    pub submit_us: u64,
    pub capture_us: u64,
    pub output_us: u64,
    pub finish_us: u64,
}

pub(crate) fn us(d: Duration) -> u64 {
    d.as_nanos().div_ceil(1_000) as u64
}

#[derive(Default)]
pub(crate) struct Timings {
    window: Window,
    seq: u64,
    after_key: bool,
}

#[derive(Default)]
pub(crate) struct Window {
    pub seq: u64,
    pub fps: u32,
    p: Vec<u64>,
    ingest: Vec<u64>,
    count: u64,
    p1: u64,
    late: u64,
    late1: u64,
    peak: u64,
    peak1: u64,
    slow: Parts,
    slow_cpu: bool,
    slow_p1: bool,
    cpu: u64,
    cpu_us: u64,
    hw_us: u64,
    idrs: u64,
    idr_max: u64,
    idr_bytes: u64,
    p_bytes: u64,
}

impl Timings {
    pub fn add(
        &mut self,
        fps: u32,
        idr: bool,
        cpu: bool,
        bytes: usize,
        duration: Duration,
        parts: Parts,
    ) {
        let w = &mut self.window;
        w.fps = fps;
        let elapsed = us(duration);
        if let Some(time) = parts.ingest_us {
            if w.ingest.len() < 256 {
                w.ingest.push(time);
            }
        }
        if idr {
            w.idrs += 1;
            w.idr_max = w.idr_max.max(elapsed);
            w.idr_bytes += bytes as u64;
        } else {
            if w.p.len() < 256 {
                w.p.push(elapsed);
            }
            w.count += 1;
            w.p_bytes += bytes as u64;
            let late = u64::from(duration.as_nanos() * u128::from(fps) > 1_000_000_000);
            w.late += late;
            if self.after_key {
                w.p1 += 1;
                w.late1 += late;
                w.peak1 = w.peak1.max(elapsed);
            }
            if cpu {
                w.cpu += 1;
                w.cpu_us += elapsed;
            } else {
                w.hw_us += elapsed;
            }
            if elapsed > w.peak {
                w.peak = elapsed;
                w.slow = parts;
                w.slow_cpu = cpu;
                w.slow_p1 = self.after_key;
            }
        }
        self.after_key = idr;
    }

    pub fn take(&mut self) -> Option<Window> {
        if self.window.count + self.window.idrs == 0 {
            return None;
        }
        self.seq += 1;
        let mut w = std::mem::take(&mut self.window);
        w.seq = self.seq;
        Some(w)
    }
}

impl Window {
    fn percentile(&mut self) -> u64 {
        // Never silently compute a percentile on just part of a window.
        if self.count == 0 || self.p.len() as u64 != self.count {
            return 0;
        }
        let index = (self.p.len() * 95).div_ceil(100) - 1;
        *self.p.select_nth_unstable(index).1
    }

    #[cfg(feature = "webrtc-output")]
    pub fn report(mut self, deferred: (u64, u64, u64), out_of_order: u64, replaced: u64) {
        let p95 = self.percentile();
        eprintln!(
            "{}",
            serde_json::json!({
                "hcodec_window":self.seq, "fps":self.fps,
                "p_frames":self.count, "p_late":self.late, "p_max_us":self.peak,
                "p95_us":p95, "p1_frames":self.p1, "p1_late":self.late1, "p1_max_us":self.peak1,
                "p_cpu":self.cpu, "p_cpu_us":self.cpu_us, "p_hw":self.count - self.cpu,
                "p_hw_us":self.hw_us, "p_bytes":self.p_bytes,
                "idr_frames":self.idrs, "idr_max_us":self.idr_max, "idr_bytes":self.idr_bytes,
                "ingest_us":self.ingest, "out_of_order":out_of_order, "replaced":replaced,
                "p_us":self.p, "slow_cpu":self.slow_cpu, "slow_p1":self.slow_p1,
                "qbuf_us":self.slow.qbuf_us, "poll_us":self.slow.poll_us, "capture_dq_us":self.slow.capture_dq_us,
                "held":deferred.0, "resumed":deferred.1, "max_hold_us":deferred.2,
                "submit_us":self.slow.submit_us, "capture_us":self.slow.capture_us,
                "output_us":self.slow.output_us, "finish_us":self.slow.finish_us
            })
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn counts_actual_keys_across_windows_and_exact_fps_boundary() {
        let mut t = Timings::default();
        assert!(t.take().is_none());
        t.add(
            60,
            true,
            false,
            12,
            Duration::from_millis(30),
            Parts::default(),
        );
        let idr = t.take().unwrap();
        assert_eq!((idr.count, idr.idrs, idr.idr_bytes, idr.seq), (0, 1, 12, 1));
        let first = Parts {
            capture_us: 11500,
            ..Parts::default()
        };
        let worst = Parts {
            submit_us: 250,
            ..Parts::default()
        };
        t.add(60, false, true, 4, Duration::from_nanos(16_666_667), first);
        t.add(
            60,
            false,
            false,
            2,
            Duration::from_nanos(16_666_666),
            Parts::default(),
        );
        t.add(60, false, false, 2, Duration::from_millis(19), worst);
        let mut w = t.take().unwrap();
        assert_eq!(
            (w.seq, w.count, w.late, w.p1, w.late1, w.cpu),
            (2, 3, 2, 1, 1, 1)
        );
        assert_eq!(
            (w.p_bytes, w.peak1, w.percentile(), w.slow),
            (8, 16667, 19000, worst)
        );
        t.add(30, false, true, 1, Duration::from_millis(30), first);
        let w = t.take().unwrap();
        assert_eq!((w.p1, w.late), (0, 0));
    }
    #[test]
    fn bounded_nearest_rank_percentile() {
        let mut t = Timings::default();
        for i in 1..=60 {
            t.add(
                60,
                false,
                false,
                0,
                Duration::from_micros(i),
                Parts::default(),
            );
        }
        assert_eq!(t.take().unwrap().percentile(), 57);
        for _ in 0..300 {
            t.add(
                60,
                false,
                false,
                0,
                Duration::from_millis(18),
                Parts::default(),
            );
        }
        let mut w = t.take().unwrap();
        assert_eq!((w.late, w.p.len(), w.percentile()), (300, 256, 0));
    }
}
