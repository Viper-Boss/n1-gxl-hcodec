//! One replaceable, decoded picture between a single VDEC and a single encoder.
//! Once taken, the encoder owns the picture until its input queue returns it.
use std::sync::{Condvar, Mutex};

pub(super) struct Latest<T> {
    state: Mutex<(Option<T>, bool)>,
    changed: Condvar,
}

impl<T> Latest<T> {
    pub(super) fn new() -> Self {
        Self {
            state: Mutex::new((None, false)),
            changed: Condvar::new(),
        }
    }

    // Return a displaced lease so the caller releases it *outside* the lock.
    pub(super) fn offer(&self, item: T) -> Result<Option<T>, T> {
        let mut state = self.state.lock().unwrap();
        if state.1 {
            return Err(item);
        }
        let old = state.0.replace(item);
        if old.is_none() {
            self.changed.notify_one();
        }
        Ok(old)
    }

    pub(super) fn take(&self) -> Option<T> {
        let mut state = self.state.lock().unwrap();
        while state.0.is_none() && !state.1 {
            state = self.changed.wait(state).unwrap();
        }
        state.0.take()
    }

    pub(super) fn finish(&self) {
        self.state.lock().unwrap().1 = true;
        self.changed.notify_one();
    }

    pub(super) fn abort(&self) {
        let old = {
            let mut state = self.state.lock().unwrap();
            state.1 = true;
            state.0.take()
        };
        self.changed.notify_one();
        drop(old);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    #[test]
    fn current_is_never_replaced_and_eof_drains_the_last_frame() {
        let slot = Latest::new();
        assert_eq!(slot.offer(1), Ok(None));
        let encoding = slot.take();
        for frame in 2..=5000 {
            let old = slot.offer(frame).unwrap();
            assert_eq!(old, if frame == 2 { None } else { Some(frame - 1) });
        }
        slot.finish();
        assert_eq!(encoding, Some(1));
        assert_eq!(slot.offer(5001), Err(5001));
        assert_eq!(slot.take(), Some(5000));
        assert_eq!(slot.take(), None);
    }
    #[test]
    fn abort_releases_only_pending_and_wakes_waiters() {
        let lease = Arc::new(());
        let slot = Latest::new();
        slot.offer(lease.clone()).unwrap();
        let encoding = slot.take();
        slot.offer(lease.clone()).unwrap();
        slot.abort();
        assert_eq!(Arc::strong_count(&lease), 2);
        assert!(slot.take().is_none());
        drop(encoding);
        assert_eq!(Arc::strong_count(&lease), 1);
        let empty = Arc::new(Latest::<i32>::new());
        let worker = empty.clone();
        let thread = std::thread::spawn(move || worker.take());
        empty.abort();
        assert_eq!(thread.join().unwrap(), None);
    }
    #[test]
    fn concurrent_reader_gets_monotonic_ids_and_exact_accounting() {
        let slot = Arc::new(Latest::new());
        let worker = slot.clone();
        let reader = std::thread::spawn(move || {
            let mut last = 0;
            let mut taken = 0;
            while let Some(id) = worker.take() {
                assert!(id > last);
                last = id;
                taken += 1;
            }
            (last, taken)
        });
        let mut dropped = 0;
        for i in 1..=10000 {
            if slot.offer(i).unwrap().is_some() {
                dropped += 1;
            }
        }
        slot.finish();
        let (last, taken) = reader.join().unwrap();
        assert_eq!(last, 10000);
        assert_eq!(taken + dropped, 10000);
    }
}
