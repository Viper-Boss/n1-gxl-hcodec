use std::io;
use std::sync::{Condvar, Mutex};
use std::time::Instant;

use crate::protocol::Jpeg;

#[derive(Default)]
struct State {
    latest: Option<Jpeg>,
    encoder_ready: bool,
    closed: bool,
    failure: Option<io::Error>,
    drain_error: Option<io::Error>,
    dropped: u64,
    held_since: Option<Instant>,
    held: u64,
    resumed: u64,
    max_hold_us: u64,
}

#[derive(Default)]
pub struct Mailbox {
    state: Mutex<State>,
    changed: Condvar,
}

pub enum Work {
    Input(Jpeg),
    Output,
    End,
}

impl Mailbox {
    pub fn push(&self, frame: Jpeg) {
        let mut state = self.state.lock().unwrap();
        if state.latest.replace(frame).is_some() {
            state.dropped += 1;
            state.held_since = None;
        }
        self.changed.notify_one();
    }

    pub fn finish(&self, error: Option<io::Error>) {
        let mut state = self.state.lock().unwrap();
        state.closed = true;
        // A final lease return may fail immediately before normal encoder EOF.
        if state.failure.is_none() {
            state.failure = error;
        }
        self.changed.notify_one();
    }

    // Called only by the managed camera producer once it has stopped submitting.
    // Leave already decoded frames available to the encoder until all leases return.
    pub fn finish_after_drain(&self, error: io::Error) {
        let mut state = self.state.lock().unwrap();
        state.closed = true;
        state.drain_error.get_or_insert(error);
        self.changed.notify_one();
    }

    pub fn output_ready(&self) {
        let mut state = self.state.lock().unwrap();
        state.encoder_ready = true;
        self.changed.notify_one();
    }

    pub fn work(&self, pending_outputs: bool) -> io::Result<Work> {
        self.work_if(pending_outputs, true)
    }

    // If all hybrid workers are busy we can keep the newest JPEG in
    // the existing overwrite slot. A worker clears busy *before* setting
    // encoder_ready under this mutex. No new DMA lease is acquired while waiting.
    pub fn work_if(&self, pending_outputs: bool, can_decode: bool) -> io::Result<Work> {
        let mut state = self.state.lock().unwrap();
        loop {
            if let Some(error) = state.failure.take() {
                return Err(error);
            }
            if std::mem::take(&mut state.encoder_ready) {
                return Ok(Work::Output);
            }
            if can_decode || !pending_outputs {
                if let Some(frame) = state.latest.take() {
                    if let Some(start) = state.held_since.take() {
                        state.resumed += 1;
                        state.max_hold_us =
                            state.max_hold_us.max(crate::timing::us(start.elapsed()));
                    }
                    return Ok(Work::Input(frame));
                }
            } else if state.latest.is_some() && state.held_since.is_none() {
                state.held_since = Some(Instant::now());
                state.held += 1;
            }
            if state.closed && !pending_outputs {
                if let Some(error) = state.drain_error.take() {
                    return Err(error);
                }
                return Ok(Work::End);
            }
            state = self.changed.wait(state).unwrap();
        }
    }

    pub fn deferred(&self) -> (u64, u64, u64) {
        let state = self.state.lock().unwrap();
        (state.held, state.resumed, state.max_hold_us)
    }

    pub fn dropped(&self) -> u64 {
        self.state.lock().unwrap().dropped
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn camera_error_is_preserved_through_drain_and_normal_finish() {
        let frames = Mailbox::default();
        frames.output_ready();
        frames.finish_after_drain(io::Error::other("stop failed"));
        frames.finish(None);
        assert!(matches!(frames.work(true), Ok(Work::Output)));
        assert!(matches!(frames.work(false), Err(e) if e.to_string() == "stop failed"));
    }

    #[test]
    fn prioritizes_completed_output_and_keeps_only_the_latest_capture() {
        let frames = Mailbox::default();
        frames.push(Jpeg {
            received: Instant::now(),
            pts_ms: 1,
            data: vec![],
        });
        frames.push(Jpeg {
            received: Instant::now(),
            pts_ms: 2,
            data: vec![],
        });
        frames.finish(None);
        frames.output_ready();
        assert!(matches!(frames.work(true).unwrap(), Work::Output));
        assert!(matches!(
            frames.work(false).unwrap(),
            Work::Input(Jpeg { pts_ms: 2, .. })
        ));
        assert_eq!(frames.dropped(), 1);
        assert!(matches!(frames.work(false).unwrap(), Work::End));
    }
}

#[test]
fn normal_finish_preserves_a_pending_return_error() {
    let mailbox = Mailbox::default();
    mailbox.finish(Some(io::Error::other("return failed")));
    mailbox.finish(None);
    assert!(mailbox.work(false).is_err());
}

#[cfg(test)]
#[test]
fn busy_decoder_preserves_newest_until_completion_without_a_second_queue() {
    use std::sync::Arc;
    use std::time::Duration;
    let frames = Arc::new(Mailbox::default());
    frames.push(Jpeg {
        received: Instant::now(),
        pts_ms: 101,
        data: vec![],
    });
    let consumer = Arc::clone(&frames);
    let job = std::thread::spawn(move || consumer.work_if(true, false));
    let wait_for_defer = |expected| {
        let until = Instant::now() + Duration::from_secs(3);
        while frames.deferred().0 < expected {
            assert!(Instant::now() < until);
            std::thread::yield_now();
        }
    };
    wait_for_defer(1);
    frames.push(Jpeg {
        received: Instant::now(),
        pts_ms: 102,
        data: vec![],
    });
    wait_for_defer(2);
    frames.output_ready();
    assert!(matches!(job.join().unwrap(), Ok(Work::Output)));
    frames.finish(None);
    assert!(matches!(
        frames.work_if(false, false),
        Ok(Work::Input(Jpeg { pts_ms: 102, .. }))
    ));
    assert!(matches!(frames.work_if(false, true), Ok(Work::End)));
    assert_eq!(frames.dropped(), 1);
    assert_eq!(frames.deferred().1, 1);
}

#[cfg(test)]
#[test]
fn deferred_wait_never_misses_prior_wakeup_or_failure() {
    let frames = Mailbox::default();
    frames.push(Jpeg {
        received: Instant::now(),
        pts_ms: 1,
        data: vec![],
    });
    frames.output_ready();
    assert!(matches!(frames.work_if(true, false), Ok(Work::Output)));
    frames.finish(Some(io::Error::other("codec failed")));
    assert!(matches!(frames.work_if(true, false), Err(e) if e.to_string() == "codec failed"));
}
