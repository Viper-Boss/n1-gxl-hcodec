// SPDX-License-Identifier: AGPL-3.0-only
//! The first fatal cause, kept across worker threads.
//!
//! A dying worker closes its channels, so the main loop often sees a secondary
//! error ("worker stopped", a broken pipe) after the real one. The first
//! recorded code wins and is printed once as a single JSON line on stderr.
use std::sync::Mutex;

static FIRST: Mutex<Option<(&'static str, String)>> = Mutex::new(None);

pub(crate) fn note(code: &'static str, message: impl std::fmt::Display) {
    let mut first = FIRST.lock().unwrap_or_else(|e| e.into_inner());
    if first.is_none() {
        *first = Some((code, message.to_string()));
    }
}

/// Record and pass the error on unchanged.
pub(crate) fn mark<E: std::fmt::Display>(code: &'static str, error: E) -> E {
    note(code, &error);
    error
}

fn quote(text: &str) -> String {
    let mut out = String::with_capacity(text.len() + 2);
    out.push('"');
    for c in text.chars().take(240) {
        match c {
            '"' | '\\' => {
                out.push('\\');
                out.push(c);
            }
            c if c.is_control() => out.push(' '),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn line(code: &str, message: &str, last: &str) -> String {
    format!(
        r#"{{"engine_fault":{},"message":{},"final":{}}}"#,
        quote(code),
        quote(message),
        quote(last)
    )
}

/// `last` is what the main loop finally returned.
pub(crate) fn report(last: &str) {
    let first = FIRST.lock().unwrap_or_else(|e| e.into_inner()).take();
    let (code, message) = first.unwrap_or(("unclassified", last.to_owned()));
    eprintln!("{}", line(code, &message, last));
}

/// A panicked worker would otherwise leave the main loop waiting forever.
/// Closing the descriptors on exit makes the kernel release both codecs.
pub(crate) fn exit_on_panic() {
    std::panic::set_hook(Box::new(|info| {
        let place = info
            .location()
            .map_or_else(String::new, |l| format!("{}:{}", l.file(), l.line()));
        note("panic", &place);
        report(&place);
        std::process::exit(101);
    }));
}

#[cfg(test)]
#[test]
fn first_cause_wins_and_output_is_one_json_line() {
    note("vdec_timeout", "slot 3");
    note("worker_stopped", "later");
    assert_eq!(FIRST.lock().unwrap().as_ref().unwrap().0, "vdec_timeout");
    let text = line("a", "quote \" slash \\ line\nend", "ok");
    assert!(!text.contains('\n'));
    #[cfg(feature = "webrtc-output")]
    {
        let value: serde_json::Value = serde_json::from_str(&text).unwrap();
        assert_eq!(value["message"], "quote \" slash \\ line end");
        assert_eq!(value["engine_fault"], "a");
    }
}
