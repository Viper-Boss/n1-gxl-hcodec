// SPDX-License-Identifier: AGPL-3.0-only
//! On-demand CPU decode for the managed 1080p30 profile.
//!
//! VDEC decodes everything it can. A waiting JPEG stays in the latest-frame
//! mailbox. When a JPEG had to wait at least `WAIT_US` before VDEC took it,
//! the *next* arrival may use one CPU slot while that VDEC job is still
//! running. Finishing the job disarms the assist, so a normal picture stream
//! costs no CPU decode at all.
use std::collections::VecDeque;
use std::sync::mpsc::{SyncSender, TrySendError};

pub(crate) const WAIT_US: u64 = 10_000;

/// At most one job per decoder, in input order. A picture that finished early
/// waits here until its predecessor went to HCODEC or was rejected.
pub(crate) struct Tickets<T> {
    pending: VecDeque<(bool, Option<T>)>,
    armed: bool,
}

#[derive(Debug, PartialEq, Eq)]
pub(crate) struct Mismatch;

impl<T> Tickets<T> {
    pub fn new() -> Self {
        Self {
            pending: VecDeque::with_capacity(2),
            armed: false,
        }
    }

    fn running(&self, hardware: bool) -> bool {
        self.pending.iter().any(|(hw, _)| *hw == hardware)
    }

    /// `Some(true)`: VDEC may take the next JPEG. `Some(false)`: the CPU may.
    pub fn route(&self) -> Option<bool> {
        if !self.running(true) {
            return Some(true);
        }
        (self.armed && self.pending.len() == 1).then_some(false)
    }

    /// A JPEG above the compact VDEC slot. Order is still kept by the ticket.
    pub fn cpu_free(&self) -> bool {
        self.pending.len() < 2 && !self.running(false)
    }

    pub fn submitted(&mut self, hardware: bool, wait_us: u64) {
        debug_assert!(self.pending.len() < 2 && !self.running(hardware));
        self.pending.push_back((hardware, None));
        self.armed = hardware && wait_us >= WAIT_US;
    }

    pub fn complete(&mut self, hardware: bool, picture: Option<T>) -> Result<(), Mismatch> {
        let i = self
            .pending
            .iter()
            .position(|(hw, done)| *hw == hardware && done.is_none())
            .ok_or(Mismatch)?;
        if hardware {
            self.armed = false;
        }
        if picture.is_some() {
            self.pending[i].1 = picture;
        } else {
            self.pending.remove(i);
        }
        Ok(())
    }

    /// Hand finished pictures over in order. `Err` means the encoder is gone.
    pub fn send_ready(&mut self, jobs: &SyncSender<T>) -> Result<usize, Mismatch> {
        let mut sent = 0;
        while let Some((_, slot)) = self.pending.front_mut() {
            let Some(picture) = slot.take() else { break };
            match jobs.try_send(picture) {
                Ok(()) => {
                    self.pending.pop_front();
                    sent += 1;
                }
                Err(TrySendError::Full(picture)) => {
                    *slot = Some(picture);
                    break;
                }
                Err(TrySendError::Disconnected(_)) => return Err(Mismatch),
            }
        }
        Ok(sent)
    }

    pub fn is_empty(&self) -> bool {
        self.pending.is_empty()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::mpsc::sync_channel;

    #[test]
    fn needs_a_backlog_and_disarms_on_completion() {
        let mut b = Tickets::new();
        assert_eq!(b.route(), Some(true));
        b.submitted(true, WAIT_US - 1);
        assert_eq!(b.route(), None);
        b.complete(true, None).unwrap();
        b.submitted(true, WAIT_US);
        assert_eq!(b.route(), Some(false));
        b.complete(true, Some(1)).unwrap();
        // The finished picture still blocks VDEC until HCODEC takes it.
        assert_eq!(b.route(), None);
        let (tx, rx) = sync_channel(1);
        assert_eq!(b.send_ready(&tx).unwrap(), 1);
        assert_eq!(rx.try_recv().unwrap(), 1);
        assert_eq!(b.route(), Some(true));
    }

    #[test]
    fn orders_reverse_completions_and_preserves_a_blocked_tail() {
        let mut b = Tickets::new();
        let (tx, rx) = sync_channel(1);
        b.submitted(true, 12_000);
        b.submitted(false, 0);
        assert_eq!(b.route(), None);
        b.complete(false, Some(2)).unwrap();
        assert_eq!(b.send_ready(&tx).unwrap(), 0);
        b.complete(true, Some(1)).unwrap();
        assert_eq!(b.send_ready(&tx).unwrap(), 1);
        assert_eq!(rx.try_recv().unwrap(), 1);
        assert_eq!(b.route(), Some(true));
        b.submitted(true, 0);
        b.complete(true, None).unwrap();
        assert_eq!(b.send_ready(&tx).unwrap(), 1);
        assert_eq!(rx.try_recv().unwrap(), 2);
        assert!(b.is_empty());
        assert_eq!(b.complete(true, None), Err(Mismatch));
    }

    #[test]
    fn an_oversize_picture_on_the_cpu_does_not_block_vdec() {
        let mut b = Tickets::new();
        let (tx, rx) = sync_channel(2);
        assert!(b.cpu_free());
        b.submitted(false, 0);
        assert!(!b.cpu_free());
        assert_eq!(b.route(), Some(true));
        b.submitted(true, WAIT_US);
        assert_eq!(b.route(), None);
        b.complete(true, Some(2)).unwrap();
        assert_eq!(b.send_ready(&tx).unwrap(), 0);
        b.complete(false, Some(1)).unwrap();
        assert_eq!(b.send_ready(&tx).unwrap(), 2);
        assert_eq!([rx.try_recv().unwrap(), rx.try_recv().unwrap()], [1, 2]);
    }

    #[test]
    fn random_schedules_never_reorder_or_exceed_two_jobs() {
        // xorshift, fixed seeds. No timing, only every interleaving class.
        for seed in 1..400u64 {
            let mut x = seed.wrapping_mul(0x9e37_79b9_7f4a_7c15) | 1;
            let mut next = move |n: u64| {
                x ^= x << 13;
                x ^= x >> 7;
                x ^= x << 17;
                x % n
            };
            let mut b = Tickets::new();
            let (tx, rx) = sync_channel(1);
            let mut running = [None::<u32>; 2];
            let (mut id, mut last) = (0, 0);
            for _ in 0..300 {
                match next(4) {
                    0 => {
                        let big = next(10) == 0;
                        let to = if big { b.cpu_free().then_some(false) } else { b.route() };
                        if let Some(hw) = to {
                            assert!(running[usize::from(hw)].is_none());
                            id += 1;
                            b.submitted(hw, next(20_000));
                            running[usize::from(hw)] = Some(id);
                        }
                    }
                    1 | 2 => {
                        let hw = next(2) == 1;
                        if let Some(done) = running[usize::from(hw)].take() {
                            b.complete(hw, (next(8) != 0).then_some(done)).unwrap();
                        }
                    }
                    _ => {
                        if let Ok(seen) = rx.try_recv() {
                            assert!(seen > last);
                            last = seen;
                        }
                    }
                }
                b.send_ready(&tx).unwrap();
                assert!(b.pending.len() <= 2);
            }
        }
    }
}
