// SPDX-License-Identifier: AGPL-3.0-only
//! Recovery IDRs are independent
//! from the rate limiter for optional receiver requests.
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::time::{Duration, Instant};

pub(crate) struct Refresh {
    pub seconds: u32,
    pub demand: Option<Demand>,
    pending: AtomicBool,
    pub requested: AtomicU64,
    pub forced: AtomicU64,
}

// One extra early refresh after the first request of a short session.
// The first optional request usually provides the viewer's join frame.
#[derive(Default)]
pub(crate) struct Gate {
    last: Option<Instant>,
    count: u64,
    // Q8 exponentially smoothed bytes per encoded P and per actual IDR.
    p_q8: u64,
    key_q8: u64,
    budget_fps: u64,
}

impl Gate {
    pub fn enable_budget(&mut self, fps: u32) {
        self.budget_fps = match fps {
            30 | 60 => u64::from(fps),
            _ => 0,
        };
    }

    pub fn observe(&mut self, key: bool, size: usize) {
        let avg = if key {
            &mut self.key_q8
        } else {
            &mut self.p_q8
        };
        let n = (size.min(1 << 20) as u64) << 8;
        let weight = if key { 4 } else { self.budget_fps.max(1) };
        *avg = if *avg == 0 {
            n
        } else {
            (*avg * (weight - 1) + n) / weight
        };
    }

    // Only enabled for guarded 30 or 60 fps / 3 Mbps profiles. Reserve 10% headroom for variability.
    // An IDR replaces a P. Coalesce optional refreshes for at most 1.5 s.
    pub fn cooldown(&self) -> u64 {
        if self.count == 1 {
            return 120;
        }
        if self.budget_fps == 0 || self.count < 2 || self.key_q8 == 0 {
            return 500;
        }
        let residual = (337500u64 * 256).saturating_sub(self.p_q8 * self.budget_fps);
        if residual == 0 {
            return 1500;
        }
        let extra = self.key_q8.saturating_sub(self.p_q8);
        (extra * 1000).div_ceil(residual).clamp(500, 1500)
    }
}

impl Refresh {
    pub fn new(seconds: u32) -> Self {
        Self {
            seconds,
            demand: None,
            pending: AtomicBool::new(false),
            requested: AtomicU64::new(0),
            forced: AtomicU64::new(0),
        }
    }

    pub fn viewer_trial() -> Self {
        Self {
            demand: Some(Demand::default()),
            ..Self::new(1)
        }
    }

    pub fn request(&self) {
        self.requested.fetch_add(1, Relaxed);
        self.pending.store(true, Relaxed);
    }

    // A single encoder owns last. Preserve one pending request during cooldown.
    pub fn take(&self, gate: &mut Gate, now: Instant) -> bool {
        let minimum = gate.cooldown();
        if gate
            .last
            .is_some_and(|t| now.saturating_duration_since(t) < Duration::from_millis(minimum))
            || !self.pending.swap(false, Relaxed)
        {
            return false;
        }
        gate.last = Some(now);
        gate.count += 1;
        self.forced.fetch_add(1, Relaxed);
        true
    }
}

#[test]
fn requests_coalesce_and_survive_cooldown() {
    let r = Refresh::new(2);
    let mut last = Gate::default();
    let t = Instant::now();
    assert!(!r.take(&mut last, t));
    for _ in 0..100 {
        r.request();
    }
    assert!(r.take(&mut last, t));
    assert!(!r.take(&mut last, t + Duration::from_millis(119)));
    r.request();
    assert!(!r.take(&mut last, t + Duration::from_millis(119)));
    assert!(r.take(&mut last, t + Duration::from_millis(120)));
    r.request();
    assert!(!r.take(&mut last, t + Duration::from_millis(619)));
    assert!(r.take(&mut last, t + Duration::from_millis(620)));
    assert!(!r.take(&mut last, t + Duration::from_secs(2)));
    assert_eq!(r.forced.load(Relaxed), 3);
}

// Only the WebRTC sender observes the current peer, so a late disconnect
// callback from a replaced peer cannot put the new viewer to sleep.
#[derive(Default)]
pub(crate) struct Demand {
    pub configured: AtomicBool,
    pub connected: AtomicBool,
    warm_request: AtomicU64,
    pub skipped: AtomicU64,
    pub skipped_bytes: AtomicU64,
}

impl Demand {
    pub fn wake(&self) {
        self.warm_request.store(1, Relaxed);
    }

    pub fn detach(&self) {
        self.connected.store(false, Relaxed);
        self.warm_request.store(2, Relaxed);
    }
}

// Owned by the UVC thread. Keep dequeuing and validating every JPEG, even
// during idle sampling. The first and last capture must be admissible.
#[derive(Default)]
pub(crate) struct Sampler {
    warm: u32,
    consecutive: u32,
    last_pass: Option<i64>,
}

impl Sampler {
    pub fn omit(
        &mut self,
        demand: &Demand,
        count: u64,
        pts_ms: i64,
        last: bool,
        bytes: usize,
    ) -> bool {
        match demand.warm_request.swap(0, Relaxed) {
            1 => self.warm = 60,
            2 => self.warm = 0,
            _ => {}
        }
        let warm = self.warm > 0;
        self.warm = self.warm.saturating_sub(1);
        let recent = self
            .last_pass
            .is_some_and(|prev| (1..200).contains(&pts_ms.saturating_sub(prev)));
        if count > 30
            && !last
            && !warm
            && recent
            && self.consecutive < 5
            && demand.configured.load(Relaxed)
            && !demand.connected.load(Relaxed)
        {
            self.consecutive += 1;
            demand.skipped_bytes.fetch_add(bytes as u64, Relaxed);
            demand.skipped.fetch_add(1, Relaxed);
            true
        } else {
            self.last_pass = Some(pts_ms);
            self.consecutive = 0;
            false
        }
    }
}

#[cfg(test)]
mod viewer_tests {
    use super::*;
    #[test]
    fn only_after_setup_and_always_refresh_on_join() {
        let r = Refresh::viewer_trial();
        let d = r.demand.as_ref().unwrap();
        let mut s = Sampler::default();
        let pass = |s: &mut Sampler, i: i64| !s.omit(d, i as u64, i * 1000 / 30, false, 40);
        for i in 1..=45 {
            assert!(pass(&mut s, i));
        }
        d.configured.store(true, Relaxed);
        for i in 46..=75 {
            assert_eq!(pass(&mut s, i), i % 6 == 3);
        }
        assert_eq!(d.skipped.load(Relaxed), 25);
        assert_eq!(d.skipped_bytes.load(Relaxed), 1000);
        d.wake();
        for i in 76..=135 {
            assert!(pass(&mut s, i));
        }
        assert!(!pass(&mut s, 136));
        d.connected.store(true, Relaxed);
        for i in 137..=360 {
            assert!(pass(&mut s, i));
        }
        d.wake();
        d.detach();
        assert!(!pass(&mut s, 361));
        assert!(!s.omit(d, 362, 12066, true, 40));
        assert!(Refresh::new(2).demand.is_none());
    }

    #[test]
    fn time_and_frame_caps_are_independent() {
        let mut s = Sampler::default();
        let d = Demand::default();
        d.configured.store(true, Relaxed);
        for i in 1..=30 {
            assert!(!s.omit(&d, i, i as i64, false, 10));
        }
        for i in 31..=35 {
            assert!(s.omit(&d, i, i as i64, false, 10));
        }
        assert!(!s.omit(&d, 36, 36, false, 10));
        assert!(s.omit(&d, 37, 235, false, 10));
        assert!(!s.omit(&d, 38, 236, false, 10));
        assert!(!s.omit(&d, 39, 800, false, 10));
    }
}

#[test]
fn adaptive_refresh_is_bounded_and_pending_survives() {
    let mut g = Gate::default();
    let r = Refresh::new(4);
    g.enable_budget(60);
    g.observe(true, 90000);
    g.observe(false, 4500);
    let t = Instant::now();
    r.request();
    assert!(r.take(&mut g, t));
    assert_eq!(g.cooldown(), 120);
    r.request();
    assert!(r.take(&mut g, t + Duration::from_millis(120)));
    assert_eq!(g.cooldown(), 1267);
    for _ in 0..20 {
        r.request();
    }
    assert!(!r.take(&mut g, t + Duration::from_millis(1386)));
    assert!(r.take(&mut g, t + Duration::from_millis(1387)));
    for _ in 0..120 {
        g.observe(false, 9000);
    }
    assert_eq!(g.cooldown(), 1500);
    for _ in 0..500 {
        g.observe(false, 1000);
    }
    assert_eq!(g.cooldown(), 500);
    g.enable_budget(0);
    g.observe(false, usize::MAX);
    assert_eq!(g.cooldown(), 500);
}

#[test]
fn hardware_refresh_charges_thirty_p_frames_per_second() {
    let mut g = Gate::default();
    g.enable_budget(30);
    g.count = 2;
    g.observe(true, 90000);
    g.observe(false, 7500);
    assert_eq!(g.cooldown(), 734);
    g.enable_budget(60);
    assert_eq!(g.cooldown(), 1500);
}
