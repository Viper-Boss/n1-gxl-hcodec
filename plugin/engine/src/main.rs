#[cfg(any(target_os = "linux", test))]
mod mailbox;
#[cfg(any(target_os = "linux", test))]
mod protocol;

#[cfg(target_os = "linux")]
mod assist;
#[cfg(target_os = "linux")]
mod direct;
#[cfg(target_os = "linux")]
mod fault;
#[cfg(target_os = "linux")]
mod h264_color;
#[cfg(target_os = "linux")]
mod latest;
#[cfg(target_os = "linux")]
mod mjpeg_h264_dmabuf;
#[cfg(target_os = "linux")]
mod mjpeg_v4l2;
#[cfg(target_os = "linux")]
mod parallel;
#[cfg(target_os = "linux")]
mod refresh;
#[cfg(any(target_os = "linux", test))]
mod timing;
#[cfg(target_os = "linux")]
mod scheduling;
#[cfg(target_os = "linux")]
mod shared_input;
#[cfg(target_os = "linux")]
mod software;
#[cfg(all(target_os = "linux", feature = "webrtc-output"))]
mod webrtc_output;

#[cfg(target_os = "linux")]
use linux::{AppError, EncodedFrame, Metrics, Options, Resolution, Result};

#[cfg(target_os = "linux")]
fn main() {
    fault::exit_on_panic();
    if let Err(error) = linux::run() {
        fault::report(&error.to_string());
        std::process::exit(1);
    }
}

#[cfg(not(target_os = "linux"))]
fn main() {
    eprintln!("n1-codec-engine requires Linux and the GXL V4L2 devices");
    std::process::exit(1);
}

#[cfg(target_os = "linux")]
mod linux {
    use std::io;
    use std::path::{Path, PathBuf};
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::sync::Arc;
    use std::time::{Duration, Instant};
    use v4l2r::ioctl::{enum_fmt, EnumFmtError};
    use v4l2r::{PixelFormat, QueueType};

    use super::mailbox::{Mailbox, Work};
    use super::parallel::ParallelMjpegH264;
    use super::protocol::{read_jpeg, write_h264};
    #[cfg(feature = "webrtc-output")]
    use super::{protocol::read_h264, webrtc_output::Transport};

    // A sandboxed console has no /dev/video* nodes. Its local broker supplies
    // open descriptors. Keep CLI path handling for standalone diagnostics.
    pub(super) fn open_device(path: &Path, nonblock: bool) -> io::Result<std::fs::File> {
        use std::os::fd::FromRawFd;
        use std::os::unix::fs::OpenOptionsExt;
        if let Some(raw) = path.to_str().and_then(|p| p.strip_prefix("fd:")) {
            let fd = raw
                .parse::<i32>()
                .ok()
                .filter(|n| *n >= 3)
                .ok_or_else(|| io::Error::from(io::ErrorKind::InvalidInput))?;
            // Duplicate first. Malformed, closed or repeated arguments must
            // never produce multiple File owners of the same descriptor.
            let copy = unsafe { libc::fcntl(fd, libc::F_DUPFD_CLOEXEC, 3) };
            if copy == -1 {
                return Err(io::Error::last_os_error());
            }
            return Ok(unsafe { std::fs::File::from_raw_fd(copy) });
        }
        std::fs::OpenOptions::new()
            .read(true)
            .write(true)
            .custom_flags(if nonblock { libc::O_NONBLOCK } else { 0 })
            .open(path)
    }

    #[test]
    fn broker_fd_has_independent_ownership() {
        use std::os::fd::AsRawFd;
        let original = std::fs::File::open("/dev/null").unwrap();
        let alias = format!("fd:{}", original.as_raw_fd());
        let duplicate = open_device(Path::new(&alias), true).unwrap();
        assert_ne!(duplicate.as_raw_fd(), original.as_raw_fd());
        drop(duplicate);
        assert!(original.metadata().is_ok());
        assert!(open_device(Path::new("fd:1"), false).is_err());
        assert!(open_device(Path::new("fd:invalid"), false).is_err());
    }

    #[derive(Clone, Copy)]
    pub struct Resolution {
        pub width: u32,
        pub height: u32,
    }

    pub struct EncodedFrame {
        pub data: bytes::Bytes,
        pub key: i32,
        pub pts: i64,
    }

    #[derive(Debug)]
    pub enum AppError {
        VideoError(String),
    }

    impl std::fmt::Display for AppError {
        fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            match self {
                Self::VideoError(error) => formatter.write_str(error),
            }
        }
    }

    impl std::error::Error for AppError {}
    pub type Result<T> = std::result::Result<T, AppError>;

    #[derive(Clone, Copy, PartialEq, Eq)]
    enum Mode {
        Hardware,
        Software,
        Hybrid,
    }

    pub struct Options {
        mode: Mode,
        decoder: PathBuf,
        pub(super) encoder: PathBuf,
        pub(super) heap: PathBuf,
        pub(super) size: Resolution,
        pub(super) fps: u32,
        pub(super) kbps: u32,
        pub(super) full_range: bool,
        pub(super) cpu_workers: usize,
        pub(super) camera: Option<PathBuf>,
        pub(super) stop_on_eof: bool,
        pub(super) fixed_imports: bool,
        pub(super) tuned: bool,
        /// 1080p30 only: VDEC first, one CPU decode when a backlog builds up.
        pub(super) assist: bool,
        pub(super) capture_limit: u64,
        pub(super) mmap_test: Option<crate::direct::MmapTest>,
        pub(super) shared_input: bool,
        pub(super) ahead_ms: Option<u32>,
        pub(super) latest: bool,
    }

    impl Options {
        pub(super) fn cpu_count(&self) -> usize {
            if self.mode == Mode::Hardware {
                0
            } else {
                self.cpu_workers
            }
        }
    }

    #[derive(Default)]
    pub struct Stage {
        frames: AtomicU64,
        elapsed_us: AtomicU64,
    }

    impl Stage {
        pub fn record(&self, elapsed: Duration) {
            self.frames.fetch_add(1, Ordering::Relaxed);
            self.elapsed_us
                .fetch_add(elapsed.as_micros() as u64, Ordering::Relaxed);
        }
    }

    impl Stage {
        pub fn count(&self) -> u64 {
            self.frames.load(Ordering::Relaxed)
        }
    }

    #[derive(Default)]
    pub struct Metrics {
        pub refresh: Option<Arc<crate::refresh::Refresh>>,
        pub decode: Stage,
        pub cpu_decode: Stage,
        pub encode: Stage,
        pub fps: u32,
        pub tuned: bool,
        pub timings: std::sync::Mutex<crate::timing::Timings>,
        pub submitted: AtomicU64,
        pub received: AtomicU64,
        pub received_bytes: AtomicU64,
        pub scheduler_drops: AtomicU64,
        pub decode_drops: AtomicU64,
        pub ready_drops: AtomicU64,
        pub out_of_order: AtomicU64,
        pub replaced: AtomicU64,
        pub encode_errors: AtomicU64,
        /// 0 off, 1 waiting for memory, 2 ready, 3 unavailable (hardware only)
        pub assist: std::sync::atomic::AtomicU8,
        /// JPEGs above the compact VDEC slot that only the CPU can decode
        pub oversize: AtomicU64,
        cpu_time_us: AtomicU64,
        cpu_worker_frames: [AtomicU64; 4],
        output_bytes: AtomicU64,
    }

    impl Metrics {
        pub fn record_cpu_decode(&self, worker: usize, elapsed: Duration, cpu_us: u64) {
            self.cpu_decode.record(elapsed);
            self.cpu_time_us.fetch_add(cpu_us, Ordering::Relaxed);
            self.cpu_worker_frames[worker].fetch_add(1, Ordering::Relaxed);
        }
    }

    fn report(metrics: &Metrics, frames: &Mailbox, elapsed: Duration) {
        #[cfg(feature = "webrtc-output")]
        {
            let window = metrics.timings.lock().unwrap().take();
            if let Some(w) = window {
                w.report(frames.deferred(), metrics.out_of_order.load(Ordering::Relaxed),
                         metrics.replaced.load(Ordering::Relaxed));
            }
        }
        if let Some(d) = metrics.refresh.as_ref().and_then(|g| g.demand.as_ref()) {
            eprintln!(
                r#"{{"viewer_connected":{},"idle_omitted":{},"idle_bytes":{}}}"#,
                d.connected.load(Ordering::Relaxed),
                d.skipped.load(Ordering::Relaxed),
                d.skipped_bytes.load(Ordering::Relaxed)
            );
        }
        eprintln!(
            "{{\"sample_ms\":{},\"input_frames\":{},\"input_bytes\":{},\"mailbox_drops\":{},\"hardware_decoded\":{},\"hardware_decode_us\":{},\"encoder_input_frames\":{},\"h264_frames\":{},\"h264_encode_us\":{},\"h264_bytes\":{},\"cpu_decoded\":{},\"cpu_decode_us\":{},\"cpu_time_us\":{},\"cpu_worker_frames\":{:?},\"scheduler_drops\":{},\"decode_drops\":{},\"ready_drops\":{},\"encode_errors\":{},\"assist\":{},\"oversize\":{}}}",
            elapsed.as_millis(), metrics.received.load(Ordering::Relaxed),
            metrics.received_bytes.load(Ordering::Relaxed), frames.dropped(),
            metrics.decode.frames.load(Ordering::Relaxed), metrics.decode.elapsed_us.load(Ordering::Relaxed),
            metrics.submitted.load(Ordering::Relaxed), metrics.encode.frames.load(Ordering::Relaxed),
            metrics.encode.elapsed_us.load(Ordering::Relaxed), metrics.output_bytes.load(Ordering::Relaxed),
            metrics.cpu_decode.frames.load(Ordering::Relaxed), metrics.cpu_decode.elapsed_us.load(Ordering::Relaxed),
            metrics.cpu_time_us.load(Ordering::Relaxed),
            metrics.cpu_worker_frames.each_ref().map(|value| value.load(Ordering::Relaxed)),
            metrics.scheduler_drops.load(Ordering::Relaxed), metrics.decode_drops.load(Ordering::Relaxed),
            metrics.ready_drops.load(Ordering::Relaxed), metrics.encode_errors.load(Ordering::Relaxed),
            metrics.assist.load(Ordering::Relaxed), metrics.oversize.load(Ordering::Relaxed),
        );
    }

    fn require_format(
        path: &Path,
        queue: QueueType,
        expected: PixelFormat,
    ) -> std::result::Result<(), Box<dyn std::error::Error>> {
        let node =
            std::fs::File::open(path).map_err(|error| format!("{}: {error}", path.display()))?;
        for index in 0..64 {
            match enum_fmt::<PixelFormat>(&node, queue, index) {
                Ok(format) if format == expected => return Ok(()),
                Ok(_) => {}
                Err(EnumFmtError::IoctlError(nix::errno::Errno::EINVAL)) => break,
                Err(error) => return Err(format!("{}: {error}", path.display()).into()),
            }
        }
        Err(format!("{} 未提供 {} 格式", path.display(), expected).into())
    }

    fn probe(args: &[std::ffi::OsString]) -> std::result::Result<(), Box<dyn std::error::Error>> {
        let decoder = Path::new(&args[0]);
        let encoder = Path::new(&args[1]);
        let heap = Path::new(&args[2]);
        let mode = args[3].to_str().ok_or("invalid mode")?;
        if !matches!(mode, "software" | "hardware" | "hybrid") {
            return Err("invalid mode".into());
        }
        let mut errors = Vec::new();
        if matches!(mode, "hardware" | "hybrid") {
            if let Err(error) =
                require_format(decoder, QueueType::VideoOutputMplane, b"MJPG".into())
            {
                errors.push(error.to_string());
            }
        }
        for (queue, format) in [
            (QueueType::VideoOutputMplane, b"YM12"),
            (QueueType::VideoCaptureMplane, b"H264"),
        ] {
            if let Err(error) = require_format(encoder, queue, format.into()) {
                errors.push(error.to_string());
            }
        }
        if matches!(mode, "software" | "hybrid") {
            if let Err(error) = std::fs::OpenOptions::new()
                .read(true)
                .write(true)
                .open(heap)
            {
                errors.push(format!("{}: {error}", heap.display()));
            }
        }
        if errors.is_empty() {
            return Ok(());
        }
        Err(errors.join(" / ").into())
    }

    pub fn run() -> std::result::Result<(), Box<dyn std::error::Error>> {
        const USAGE: &str = "Usage: n1-codec-engine DECODER ENCODER WIDTH HEIGHT FPS KBPS [--mode=hardware|software|hybrid] [--cpu-workers=2] [--dma-heap=/dev/dma_heap/linux,cma] [--jpeg-bt601-full-range] [--webrtc-socket=PATH] [--uvc=fd:N] [--capture-limit=N] [--uvc-shared] [--uvc-ahead-ms=0..32] [--uvc-latest] [--uvc-mmap=copy3|defer2|defer3] [--uvc-gop-sec=1|2] [--uvc-stop-stdin] [--fixed-imports] [--uvc-viewer-gate] [--hybrid-60|--hardware-30 [--cpu-assist]]";
        let args: Vec<_> = std::env::args_os().skip(1).collect();
        if args.len() == 5 && args[0] == "--probe" {
            return probe(&args[1..]);
        }
        if args.len() == 1 && args[0] == "--help" {
            eprintln!("{USAGE}");
            eprintln!("       n1-codec-engine --probe DECODER ENCODER DMA_HEAP MODE");
            return Ok(());
        }
        #[cfg(feature = "webrtc-output")]
        if args.len() == 2 && args[0] == "--relay-input" {
            let mut transport = Transport::bind(args[1].as_os_str().as_ref())?;
            let mut input = io::stdin().lock();
            while let Some(frame) = read_h264(&mut input)? {
                transport.push(frame);
            }
            return Ok(());
        }
        if args.len() < 6 {
            return Err(USAGE.into());
        }
        let number = |index: usize| -> std::result::Result<u32, Box<dyn std::error::Error>> {
            Ok(args[index].to_str().ok_or(USAGE)?.parse()?)
        };
        let size = Resolution {
            width: number(2)?,
            height: number(3)?,
        };
        let fps = number(4)?;
        let kbps = number(5)?;
        if !(256..=1920).contains(&size.width)
            || !(144..=1080).contains(&size.height)
            || size.width % 2 != 0
            || size.height % 2 != 0
            || !(1..=60).contains(&fps)
            || !(128..=40_000).contains(&kbps)
        {
            return Err("resolution, fps or bitrate outside the engine's supported range".into());
        }
        let mut options = Options {
            mode: Mode::Hardware,
            decoder: args[0].clone().into(),
            encoder: args[1].clone().into(),
            heap: "/dev/dma_heap/linux,cma".into(),
            size,
            fps,
            kbps,
            full_range: false,
            cpu_workers: 2,
            camera: None,
            stop_on_eof: false,
            fixed_imports: false,
            tuned: false,
            assist: false,
            capture_limit: 0,
            mmap_test: None,
            shared_input: false,
            ahead_ms: None,
            latest: false,
        };
        #[cfg(feature = "webrtc-output")]
        let mut socket = None::<PathBuf>;
        let mut interval = None;
        let mut viewer_gate = false;
        let mut tuned_hardware = false;
        for flag in &args[6..] {
            let flag = flag.to_str().ok_or(USAGE)?;
            #[cfg(feature = "webrtc-output")]
            if let Some(path) = flag.strip_prefix("--webrtc-socket=") {
                socket = Some(path.into());
                continue;
            }
            if let Some(value) = flag.strip_prefix("--uvc-gop-sec=") {
                if interval.is_some() {
                    return Err("duplicate GOP interval".into());
                }
                interval = Some(match value {
                    "1" => 1,
                    "2" => 2,
                    _ => return Err("expected GOP interval 1 or 2".into()),
                });
            } else if let Some(name) = flag.strip_prefix("--uvc-mmap=") {
                if options.mmap_test.is_some() {
                    return Err("duplicate MMAP test".into());
                }
                options.mmap_test = Some(crate::direct::MmapTest::parse(name)?);
            } else if flag == "--uvc-viewer-gate" {
                if viewer_gate {
                    return Err("duplicate viewer gate".into());
                }
                viewer_gate = true;
            } else if flag == "--fixed-imports" {
                if options.fixed_imports {
                    return Err("duplicate fixed imports".into());
                }
                options.fixed_imports = true;
            } else if flag == "--uvc-stop-stdin" {
                if options.stop_on_eof {
                    return Err("duplicate stop pipe".into());
                }
                options.stop_on_eof = true;
            } else if flag == "--uvc-latest" {
                if options.latest {
                    return Err("duplicate latest flag".into());
                }
                options.latest = true;
            } else if let Some(ms) = flag.strip_prefix("--uvc-ahead-ms=") {
                if options.ahead_ms.replace(ms.parse()?).is_some() {
                    return Err("duplicate ahead timing".into());
                }
            } else if flag == "--uvc-shared" {
                options.shared_input = true;
            } else if let Some(path) = flag.strip_prefix("--uvc=") {
                options.camera = Some(path.into());
            } else if let Some(n) = flag.strip_prefix("--capture-limit=") {
                options.capture_limit = n.parse()?;
            } else if let Some(mode) = flag.strip_prefix("--mode=") {
                options.mode = match mode {
                    "hardware" => Mode::Hardware,
                    "software" => Mode::Software,
                    "hybrid" => Mode::Hybrid,
                    _ => return Err(USAGE.into()),
                };
            } else if let Some(value) = flag.strip_prefix("--cpu-workers=") {
                options.cpu_workers = value.parse()?;
            } else if let Some(value) = flag.strip_prefix("--dma-heap=") {
                options.heap = value.into();
            } else if matches!(flag, "--hybrid-60" | "--hardware-30") && !options.tuned {
                tuned_hardware = flag == "--hardware-30";
                options.tuned = true;
            } else if flag == "--cpu-assist" {
                if options.assist {
                    return Err("duplicate CPU assist".into());
                }
                options.assist = true;
            } else if flag == "--jpeg-bt601-full-range" {
                options.full_range = true;
            } else {
                return Err(USAGE.into());
            }
        }
        if options.assist
            && !(tuned_hardware && options.heap.to_str().is_some_and(|v| v.starts_with("fd:")))
        {
            return Err("CPU assist requires --hardware-30 and a managed DMA heap".into());
        }
        if options.tuned {
            #[cfg(not(feature = "webrtc-output"))]
            return Err("enhanced profiles need WebRTC".into());
            #[cfg(feature = "webrtc-output")]
            if (options.mode, fps) != (if tuned_hardware { (Mode::Hardware, 30) } else { (Mode::Hybrid, 60) })
                || options.cpu_workers != 2 || !options.full_range
                || (size.width, size.height, kbps) != (1920, 1080, 3000)
                || options.fixed_imports || options.shared_input
                || options.camera.is_some() != options.stop_on_eof
                || (options.camera.is_some() && !tuned_hardware)
                || viewer_gate || interval.is_some() || socket.is_none()
                || (!tuned_hardware && !options.heap.to_str().is_some_and(|v| v.starts_with("fd:")))
                || ![&options.decoder, &options.encoder].iter()
                    .all(|p| p.to_str().is_some_and(|v| v.starts_with("fd:"))) {
                return Err("enhanced profiles require managed 1080p hardware 30 or hybrid 60, 3000 kbps and WebRTC".into());
            }
        }
        if interval.is_some()
            && (options.mode != Mode::Hardware
                || !matches!(fps, 30 | 60)
                || (size.width, size.height) != (1920, 1080)
                || !(1..=1200).contains(&options.capture_limit)
                || !options
                    .camera
                    .as_ref()
                    .is_some_and(|p| p.to_string_lossy().starts_with("fd:")))
        {
            return Err(
                "GOP test requires inherited hardware UVC 1080p30/60 and limit 1..1200".into(),
            );
        }
        if options.mmap_test.is_some()
            && (options.shared_input
                || options.mode != Mode::Hardware
                || !matches!(fps, 30 | 60)
                || (size.width, size.height) != (1920, 1080)
                || !(1..=1200).contains(&options.capture_limit)
                || !options
                    .camera
                    .as_ref()
                    .is_some_and(|p| p.to_string_lossy().starts_with("fd:")))
        {
            return Err(
                "MMAP test requires non-shared inherited hardware UVC 1080p30/60 and limit 1..1200"
                    .into(),
            );
        }
        if options.latest
            && (options.mode != Mode::Hardware
                || !matches!(fps, 30 | 60)
                || (size.width, size.height) != (1920, 1080)
                || !(1..=1200).contains(&options.capture_limit)
                || !options
                    .camera
                    .as_ref()
                    .is_some_and(|p| p.to_string_lossy().starts_with("fd:")))
        {
            return Err(
                "latest requires inherited hardware UVC 1080p30/60 and limit 1..1200".into(),
            );
        }
        if let Some(ms) = options.ahead_ms {
            if ms > 32
                || fps != 60
                || (size.width, size.height) != (1920, 1080)
                || options.mode != Mode::Hardware
                || !(1..=1200).contains(&options.capture_limit)
                || !options
                    .camera
                    .as_ref()
                    .is_some_and(|p| p.to_string_lossy().starts_with("fd:"))
            {
                return Err("ahead requires hardware 1080p60, inherited UVC, limit 1..1200 and delay 0..32 ms".into());
            }
        }
        if options.shared_input
            && (options.camera.is_none() || !(1..=3600).contains(&options.capture_limit))
        {
            return Err("shared input requires --uvc=fd:N and --capture-limit=1..3600".into());
        }
        if options.capture_limit != 0 && options.camera.is_none() {
            return Err("capture limit requires a direct camera".into());
        }
        if options.camera.is_some() && options.mode != Mode::Hardware {
            return Err("direct capture requires hardware mode".into());
        }
        if !(1..=4).contains(&options.cpu_workers) {
            return Err("cpu-workers must be between 1 and 4".into());
        }

        if viewer_gate {
            #[cfg(not(feature = "webrtc-output"))]
            return Err("viewer gate requires WebRTC".into());
            #[cfg(feature = "webrtc-output")]
            if socket.as_ref().is_none_or(|path| path.as_os_str().is_empty())
                || !options.stop_on_eof
                || !(1..=3000).contains(&options.capture_limit)
                || (size.width, size.height, fps) != (1920, 1080, 30)
                || !options.camera.as_ref().is_some_and(|p| p.to_string_lossy().starts_with("fd:"))
            {
                return Err("viewer gate requires managed WebRTC UVC 1080p30 and limit 1..3000".into());
            }
        }
        if options.fixed_imports
            && (!options.stop_on_eof
                || !(1..=3600).contains(&options.capture_limit)
                || !options
                    .camera
                    .as_ref()
                    .is_some_and(|p| p.to_string_lossy().starts_with("fd:")))
        {
            return Err("fixed imports require managed direct input and limit 1..3600".into());
        }
        if options.stop_on_eof {
            use std::os::unix::fs::FileTypeExt;
            if options.camera.is_none()
                || fps != 30
                || (!options.shared_input && !options.fixed_imports && !viewer_gate && options.capture_limit != 0)
                || options.latest
                || interval.is_some()
                || options.ahead_ms.is_some()
                || options.mmap_test.is_some()
                || !std::fs::metadata("/proc/self/fd/0")?.file_type().is_fifo()
            {
                return Err("stop pipe requires inherited hardware UVC 1080p30, plain MMAP without a limit or bounded shared/fixed/viewer input, and a pipe on stdin".into());
            }
        }

        let mailbox = Arc::new(Mailbox::default());
        let metrics = Arc::new(Metrics {
            fps,
            tuned: options.tuned,
            refresh: if options.tuned {
                Some(Arc::new(crate::refresh::Refresh::new(4)))
            } else if viewer_gate {
                Some(Arc::new(crate::refresh::Refresh::viewer_trial()))
            } else {
                interval.map(|s| Arc::new(crate::refresh::Refresh::new(s)))
            },
            ..Default::default()
        });
        let decoder = (options.mode != Mode::Software).then_some(options.decoder.as_path());
        let mut codec =
            ParallelMjpegH264::open(&options, decoder, mailbox.clone(), metrics.clone())
                .map_err(|e| crate::fault::mark("device_open", e))?;
        #[cfg(feature = "webrtc-output")]
        let mut transport = socket
            .as_deref()
            .map(|path| Transport::with_refresh(path, metrics.refresh.clone(), options.full_range))
            .transpose()
            .map_err(|e| crate::fault::mark("webrtc_socket", e))?;
        if options.camera.is_none() {
            let read_mailbox = mailbox.clone();
            let read_metrics = metrics.clone();
            std::thread::Builder::new()
                .name("jpeg-input".into())
                .spawn(move || {
                    let mut input = io::stdin().lock();
                    loop {
                        match read_jpeg(&mut input) {
                            Ok(Some(frame)) => {
                                read_metrics.received.fetch_add(1, Ordering::Relaxed);
                                read_metrics
                                    .received_bytes
                                    .fetch_add(frame.data.len() as u64, Ordering::Relaxed);
                                read_mailbox.push(frame);
                            }
                            Ok(None) => {
                                read_mailbox.finish(None);
                                break;
                            }
                            Err(error) => {
                                crate::fault::note("input_pipe", &error);
                                read_mailbox.finish(Some(error));
                                break;
                            }
                        }
                    }
                })?;
        }

        let started = Instant::now();
        let mut last_report = started;
        // The non-UVC controller can start signaling as soon as the first
        // IDR is queued. Never reset the one-second metrics window early.
        #[cfg(feature = "webrtc-output")]
        let mut waiting_for_key = options.camera.is_none();
        let mut stdout = io::stdout().lock();
        loop {
            let job = mailbox.work_if(codec.has_pending(), codec.accepts_input())?;
            let packets = match job {
                Work::Input(frame) => {
                    codec.submit(frame);
                    Vec::new()
                }
                Work::Output => codec.drain()?,
                Work::End => break,
            };
            for packet in packets {
                metrics
                    .output_bytes
                    .fetch_add(packet.data.len() as u64, Ordering::Relaxed);
                #[cfg(feature = "webrtc-output")]
                if let Some(output) = transport.as_mut() {
                    let key = packet.key != 0;
                    output.push(packet);
                    if waiting_for_key && key {
                        waiting_for_key = false;
                        eprintln!(r#"{{"first_h264":true}}"#);
                    }
                    continue;
                }
                write_h264(&mut stdout, packet.pts, packet.key != 0, &packet.data)?;
            }
            if last_report.elapsed() >= Duration::from_secs(1) {
                report(&metrics, &mailbox, started.elapsed());
                last_report = Instant::now();
            }
        }
        report(&metrics, &mailbox, started.elapsed());
        if options.stop_on_eof {
            drop(codec);
            // Recheck for lease failures reported during the final worker joins.
            if !matches!(mailbox.work(false)?, Work::End) {
                return Err("unexpected work after direct drain".into());
            }
            eprintln!(r#"{{"uvc_stopped":true}}"#);
        }
        if let Some(g) = &metrics.refresh {
            eprintln!(
                "GOP {} {} {}",
                fps * g.seconds,
                g.requested.load(Ordering::Relaxed),
                g.forced.load(Ordering::Relaxed)
            );
        }
        Ok(())
    }
}
