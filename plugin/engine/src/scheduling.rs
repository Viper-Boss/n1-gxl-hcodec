// SPDX-License-Identifier: AGPL-3.0-only
//! Linux fair scheduling for the optional N1 1080p30 and 1080p60 profiles. No CPU pinning,
//! real-time policy or CAP_SYS_NICE. Only the encoder spends the nice allowance.
use std::io;

#[repr(C)]
#[derive(Default)]
struct Attr {
    size: u32,
    policy: u32,
    flags: u64,
    nice: i32,
    priority: u32,
    runtime: u64,
    deadline: u64,
    period: u64,
    util_min: u32,
    util_max: u32,
}

fn current() -> io::Result<Attr> {
    let mut a = Attr::default();
    let size = std::mem::size_of::<Attr>();
    // pid zero targets this thread. The kernel writes at most size bytes.
    if unsafe { libc::syscall(libc::SYS_sched_getattr, 0, &mut a, size, 0) } != 0 {
        return Err(io::Error::last_os_error());
    }
    if a.size < 48
        || a.size as usize > size
        || a.policy != libc::SCHED_OTHER as u32
        || a.priority != 0
        || a.flags != 0
    {
        return Err(io::Error::other("expected unmodified fair scheduling"));
    }
    Ok(a)
}

pub fn software() -> io::Result<()> {
    if current()?.nice != 0
        || unsafe { libc::setpriority(libc::PRIO_PROCESS, 0, 3) } != 0
        || current()?.nice != 3
    {
        return Err(io::Error::other("unable to verify JPEG worker priority"));
    }
    Ok(())
}

pub fn encoder() -> io::Result<()> {
    let mut a = current()?;
    if a.nice != 0 {
        return Err(io::Error::other("unexpected initial encoder nice"));
    }
    // The controller can grant a hard ceiling of nice -5 with a zero soft
    // limit. Temporarily lift the soft limit, then drop both in this child.
    let mut limit = libc::rlimit {
        rlim_cur: 0,
        rlim_max: 0,
    };
    if unsafe { libc::getrlimit(libc::RLIMIT_NICE, &mut limit) } != 0 || limit.rlim_max < 25 {
        return Err(io::Error::other("encoder priority allowance unavailable"));
    }
    limit.rlim_cur = 25;
    if unsafe { libc::setrlimit(libc::RLIMIT_NICE, &limit) } != 0 {
        return Err(io::Error::last_os_error());
    }
    a.nice = -5;
    a.runtime = 1_000_000;
    let set = unsafe { libc::syscall(libc::SYS_sched_setattr, 0, &a, 0) };
    limit.rlim_cur = 0;
    limit.rlim_max = 0;
    if unsafe { libc::setrlimit(libc::RLIMIT_NICE, &limit) } != 0 || set != 0 {
        return Err(io::Error::other("unable to set encoder scheduling"));
    }
    let check = current()?;
    if check.nice != -5 || check.runtime != 1_000_000 {
        return Err(io::Error::other("encoder schedule readback failed"));
    }
    Ok(())
}

#[cfg(test)]
#[test]
fn linux_attr_layout() {
    assert_eq!(std::mem::size_of::<Attr>(), 56);
    assert_eq!(std::mem::offset_of!(Attr, runtime), 24);
}
