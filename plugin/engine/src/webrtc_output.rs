use std::io;
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::sync::Arc;
use std::time::{Duration, Instant};

use rtp::codecs::h264::H264Payloader;
use rtp::header::Header;
use rtp::packet::Packet;
use rtp::packetizer::Payloader;
use serde_json::json;
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::net::{UnixListener, UnixStream};
use tokio::sync::{mpsc, watch, Mutex};
use tokio::time::timeout;
use webrtc::api::interceptor_registry::register_default_interceptors;
use webrtc::api::media_engine::{MediaEngine, MIME_TYPE_H264};
use webrtc::api::setting_engine::SettingEngine;
use webrtc::api::APIBuilder;
use webrtc::interceptor::registry::Registry;
use webrtc::peer_connection::peer_connection_state::RTCPeerConnectionState;
use webrtc::peer_connection::sdp::session_description::RTCSessionDescription;
use webrtc::peer_connection::RTCPeerConnection;
use webrtc::rtp_transceiver::rtp_codec::{
    RTCRtpCodecCapability, RTCRtpCodecParameters, RTPCodecType,
};
use webrtc::track::track_local::track_local_static_rtp::TrackLocalStaticRTP;
use webrtc::track::track_local::TrackLocalWriter;

use crate::h264_color::next_start_code;
use crate::refresh::Refresh;
use crate::EncodedFrame;
use std::sync::atomic::AtomicBool;
use webrtc::rtcp::payload_feedbacks::picture_loss_indication::PictureLossIndication;

const MAX_SIGNAL: u64 = 65536;
const RTP_PAYLOAD: usize = 1150;
const SIGNAL_TIMEOUT: Duration = Duration::from_secs(4);

type TransportResult<T> = Result<T, Box<dyn std::error::Error + Send + Sync>>;

pub(crate) struct Transport {
    frames: mpsc::Sender<EncodedFrame>,
    config: watch::Sender<Option<VideoConfig>>,
    skipped: Arc<AtomicU64>,
    wait_for_key: bool,
    refresh: Option<Arc<Refresh>>,
}

#[derive(Clone, PartialEq, Eq)]
struct VideoConfig {
    profile: [u8; 3],
}

impl VideoConfig {
    fn from_frame(data: &[u8]) -> Option<Self> {
        let mut next = next_start_code(data, 0);
        while let Some((offset, prefix)) = next {
            let start = offset + prefix;
            next = next_start_code(data, start);
            let nal = &data[start..next.map_or(data.len(), |(offset, _)| offset)];
            if nal.first().is_some_and(|tag| tag & 31 == 7) {
                return Some(Self {
                    profile: nal.get(1..4)?.try_into().ok()?,
                });
            }
        }
        None
    }

    fn rtp_capability(&self) -> RTCRtpCodecCapability {
        let [profile, constraints, level] = self.profile;
        RTCRtpCodecCapability {
            mime_type: MIME_TYPE_H264.to_owned(),
            clock_rate: 90_000,
            sdp_fmtp_line: format!(
                "level-asymmetry-allowed=1;packetization-mode=1;profile-level-id={profile:02x}{constraints:02x}{level:02x}"
            ),
            ..Default::default()
        }
    }
}

impl Transport {
    pub(crate) fn bind(path: &Path) -> io::Result<Self> {
        Self::with_refresh(path, None)
    }

    pub(crate) fn with_refresh(path: &Path, refresh: Option<Arc<Refresh>>) -> io::Result<Self> {
        let receiver_refresh = refresh.clone();
        let socket = std::os::unix::net::UnixListener::bind(path)?;
        socket.set_nonblocking(true)?;
        let runtime = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()?;
        let (frames, encoded) = mpsc::channel(4);
        let (config, config_rx) = watch::channel(None);
        let skipped = Arc::new(AtomicU64::new(0));
        let receiver_skipped = skipped.clone();
        std::thread::Builder::new()
            .name("h264-webrtc".into())
            .spawn(move || {
                runtime.block_on(async move {
                    match UnixListener::from_std(socket) {
                        Ok(listener) => {
                            run(
                                listener,
                                config_rx,
                                encoded,
                                receiver_skipped,
                                receiver_refresh,
                            )
                            .await
                        }
                        Err(error) => eprintln!("WebRTC socket failed: {error}"),
                    }
                });
            })?;
        Ok(Self {
            frames,
            config,
            skipped,
            wait_for_key: true,
            refresh,
        })
    }

    pub(crate) fn push(&mut self, frame: EncodedFrame) {
        let key = frame.key != 0;
        if key {
            if let Some(config) = VideoConfig::from_frame(&frame.data) {
                if let Some(d) = self.refresh.as_ref().and_then(|g| g.demand.as_ref()) {
                    d.configured.store(true, Relaxed);
                }
                self.config.send_if_modified(|old| {
                    if old.as_ref() == Some(&config) {
                        return false;
                    }
                    *old = Some(config);
                    true
                });
            }
        }
        if self.wait_for_key && !key {
            self.skipped.fetch_add(1, Relaxed);
            return;
        }
        self.wait_for_key = self.frames.try_send(frame).is_err();
        if self.wait_for_key {
            if let Some(g) = &self.refresh {
                g.request();
            }
            self.skipped.fetch_add(1, Relaxed);
        }
    }
}

fn accepts_pli(packet: &dyn webrtc::rtcp::packet::Packet, ssrc: u32) -> bool {
    packet
        .as_any()
        .downcast_ref::<PictureLossIndication>()
        .is_some_and(|p| p.media_ssrc == ssrc)
}

struct Viewer {
    playback_id: String,
    pli: Arc<AtomicBool>,
    connection: RTCPeerConnection,
    track: Arc<TrackLocalStaticRTP>,
}

async fn create_viewer(
    config: VideoConfig,
    offer: RTCSessionDescription,
    feedback: bool,
) -> TransportResult<(Viewer, RTCSessionDescription)> {
    let capability = config.rtp_capability();
    let mut media = MediaEngine::default();
    media.register_codec(
        RTCRtpCodecParameters {
            capability: capability.clone(),
            payload_type: 102,
            ..Default::default()
        },
        RTPCodecType::Video,
    )?;
    let registry = register_default_interceptors(Registry::new(), &mut media)?;
    let mut settings = SettingEngine::default();
    settings.set_include_loopback_candidate(true);
    let api = APIBuilder::new()
        .with_setting_engine(settings)
        .with_media_engine(media)
        .with_interceptor_registry(registry)
        .build();
    let connection = api.new_peer_connection(Default::default()).await?;
    let track = Arc::new(TrackLocalStaticRTP::new(
        capability,
        "h264".into(),
        "n1".into(),
    ));
    let pli = Arc::new(AtomicBool::new(false));
    let result = async {
        let sender = connection.add_track(track.clone()).await?;
        let notice = pli.clone();
        tokio::spawn(async move {
            while let Ok((packets, _)) = sender.read_rtcp().await {
                if feedback
                    && packets
                        .iter()
                        .any(|p| p.as_any().is::<PictureLossIndication>())
                {
                    let params = sender.get_parameters().await;
                    if params
                        .encodings
                        .iter()
                        .any(|e| packets.iter().any(|p| accepts_pli(p.as_ref(), e.ssrc)))
                    {
                        // Viewer-local flag. A superseded peer cannot refresh its successor.
                        notice.store(true, Relaxed);
                    }
                }
            }
        });
        connection.set_remote_description(offer).await?;
        let answer = connection.create_answer(None).await?;
        let mut gathering = connection.gathering_complete_promise().await;
        connection.set_local_description(answer).await?;
        timeout(SIGNAL_TIMEOUT, gathering.recv()).await?;
        let local = connection
            .local_description()
            .await
            .ok_or("missing local description")?;
        if !local
            .sdp
            .lines()
            .any(|line| line.starts_with("a=rtpmap:") && line.ends_with(" H264/90000"))
        {
            return Err("browser did not negotiate this H.264 profile".into());
        }
        Ok(local)
    }
    .await;
    match result {
        Ok(local) => Ok((
            Viewer {
                playback_id: format!("{:032x}", rand::random::<u128>()),
                connection,
                track,
                pli,
            },
            local,
        )),
        Err(error) => {
            let _ = connection.close().await;
            Err(error)
        }
    }
}

async fn signal(
    mut socket: UnixStream,
    mut config: watch::Receiver<Option<VideoConfig>>,
    viewer: Arc<Mutex<Option<Arc<Viewer>>>>,
    refresh: Option<Arc<Refresh>>,
) -> TransportResult<()> {
    let mut request = Vec::new();
    timeout(
        SIGNAL_TIMEOUT,
        BufReader::new(&mut socket)
            .take(MAX_SIGNAL + 1)
            .read_until(b'\n', &mut request),
    )
    .await??;
    if request.len() as u64 > MAX_SIGNAL {
        return Err("offer too large".into());
    }
    let message: serde_json::Value = serde_json::from_slice(&request)?;
    let demand = refresh.as_ref().and_then(|g| g.demand.as_ref());
    if let Some(d) = demand {
        if let Some(id) = message.get("disconnect").and_then(|v| v.as_str())
            .filter(|_| message.as_object().is_some_and(|m| m.len() == 1))
        {
            let old = {
                let mut guard = viewer.lock().await;
                guard.take_if(|v| v.playback_id == id)
            };
            let removed = old.is_some();
            if let Some(old) = old {
                d.detach();
                let _ = old.connection.close().await;
            }
            let reply = json!({"disconnected": removed});
            socket.write_all(reply.to_string().as_bytes()).await?;
            socket.write_all(b"\n").await?;
            return Ok(());
        }
    }
    let offer = serde_json::from_value(message)?;
    let settings = timeout(SIGNAL_TIMEOUT, config.wait_for(Option::is_some))
        .await
        .ok()
        .and_then(Result::ok)
        .and_then(|value| value.clone());
    let reply = if let Some(settings) = settings {
        match create_viewer(settings, offer, refresh.is_some()).await {
            Ok((candidate, answer)) => {
                let id = candidate.playback_id.clone();
                let previous = viewer.lock().await.replace(Arc::new(candidate));
                if let Some(d) = demand {
                    // Resume immediately on an accepted offer, before ICE completes.
                    d.wake();
                }
                if let Some(previous) = previous {
                    let _ = previous.connection.close().await;
                }
                if demand.is_some() {
                    json!({"answer": answer, "playback_id": id})
                } else {
                    json!({"answer": answer})
                }
            }
            Err(error) => json!({"error": error.to_string()}),
        }
    } else {
        json!({"error": "等待编码器输出 H.264 参数集，请稍后重试。"})
    };
    socket.write_all(reply.to_string().as_bytes()).await?;
    socket.write_all(b"\n").await?;
    Ok(())
}

#[derive(Default)]
struct Counters {
    frames: u64,
    bytes: u64,
    packets: u64,
    payload_us: u64,
    #[cfg(feature = "rtp-stream")]
    fragment_time: Duration,
    completed: u64,
}

impl Counters {
    fn total_payload_us(&self) -> u64 {
        #[cfg(feature = "rtp-stream")]
        return self.payload_us + self.fragment_time.as_micros() as u64;
        #[cfg(not(feature = "rtp-stream"))]
        self.payload_us
    }
}

#[cfg(feature = "rtp-stream")]
#[path = "fragments.rs"]
mod fragments;

struct Packetizer {
    #[cfg(feature = "rtp-stream")]
    stream_ready: bool,
    payloader: H264Payloader,
    sequence: u16,
    origin: u32,
}

impl Packetizer {
    fn new() -> Self {
        Self {
            #[cfg(feature = "rtp-stream")]
            stream_ready: true,
            payloader: H264Payloader::default(),
            sequence: rand::random(),
            origin: rand::random(),
        }
    }

    fn packets(&mut self, frame: &EncodedFrame) -> Result<Vec<Packet>, rtp::Error> {
        let timestamp = self
            .origin
            .wrapping_add((frame.pts as u32).wrapping_mul(90));
        let payload = self.payloader.payload(RTP_PAYLOAD, &frame.data)?;
        let count = payload.len();
        Ok(payload
            .into_iter()
            .enumerate()
            .map(|(index, payload)| {
                let sequence_number = self.sequence;
                self.sequence = self.sequence.wrapping_add(1);
                Packet {
                    header: Header {
                        version: 2,
                        sequence_number,
                        timestamp,
                        marker: index + 1 == count,
                        ..Default::default()
                    },
                    payload,
                }
            })
            .collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frame(pts: i64) -> EncodedFrame {
        let mut data = vec![0, 0, 0, 1, 0x67, 0x42, 0, 0x28, 0xe0, 0, 0, 1, 0x68, 0x12];
        data.extend_from_slice(&[0, 0, 1, 0x65]);
        data.extend(std::iter::repeat_n(0xff, RTP_PAYLOAD * 2));
        EncodedFrame {
            data: data.into(),
            key: 1,
            pts,
        }
    }

    #[test]
    fn packetizes_gxl_h264_at_capture_timestamps() {
        let mut packetizer = Packetizer::new();
        let source = frame(33);
        let profile = VideoConfig::from_frame(&source.data).unwrap();
        assert!(profile
            .rtp_capability()
            .sdp_fmtp_line
            .ends_with("profile-level-id=420028"));
        let first = packetizer.packets(&source).unwrap();
        let next = packetizer.packets(&frame(50)).unwrap();
        assert_eq!(first[0].payload[0] & 31, 24); // SPS/PPS aggregate
        assert_eq!(first[1].payload[0] & 31, 28); // FU-A
        assert_ne!(first[1].payload[1] & 0x80, 0);
        assert_ne!(first.last().unwrap().payload[1] & 0x40, 0);
        assert!(first
            .iter()
            .all(|packet| packet.payload.len() <= RTP_PAYLOAD));
        assert_eq!(
            first.iter().filter(|packet| packet.header.marker).count(),
            1
        );
        assert!(first.last().unwrap().header.marker);
        assert_eq!(
            next[0]
                .header
                .timestamp
                .wrapping_sub(first[0].header.timestamp),
            17 * 90
        );
        assert_eq!(
            next[0].header.sequence_number,
            first.last().unwrap().header.sequence_number.wrapping_add(1)
        );
    }

    #[test]
    fn feedback_only_for_our_media_stream() {
        let pli = PictureLossIndication {
            sender_ssrc: 42,
            media_ssrc: 9,
        };
        assert!(accepts_pli(&pli, 9));
        assert!(!accepts_pli(&pli, 42));
    }

    #[test]
    fn backpressure_requests_a_fresh_key_and_suppresses_dependents() {
        let (frames, mut rx) = mpsc::channel(1);
        let (config, _) = watch::channel(None);
        let g = Arc::new(Refresh::new(2));
        let mut t = Transport {
            frames,
            config,
            skipped: Arc::new(AtomicU64::new(0)),
            wait_for_key: true,
            refresh: Some(g.clone()),
        };
        t.push(frame(0));
        t.push(frame(1));
        assert_eq!(rx.try_recv().unwrap().pts, 0);
        let mut dependent = frame(2);
        dependent.key = 0;
        t.push(dependent);
        assert!(rx.try_recv().is_err());
        assert_eq!(g.requested.load(Relaxed), 1);
        assert_eq!(t.skipped.load(Relaxed), 2);
        t.push(frame(3));
        assert_eq!(rx.try_recv().unwrap().pts, 3);
    }

    #[tokio::test]
    #[ignore = "requires local UDP and Unix sockets"]
    async fn streams_over_webrtc_to_a_local_receiver() -> TransportResult<()> {
        use webrtc::rtp_transceiver::rtp_transceiver_direction::RTCRtpTransceiverDirection;
        use webrtc::rtp_transceiver::RTCRtpTransceiverInit;

        let path =
            std::env::temp_dir().join(format!("n1-webrtc-{:016x}.sock", rand::random::<u64>()));
        let mut output = Transport::bind(&path)?;
        output.push(frame(1));
        let mut media = MediaEngine::default();
        media.register_default_codecs()?;
        let mut settings = SettingEngine::default();
        settings.set_include_loopback_candidate(true);
        let api = APIBuilder::new()
            .with_media_engine(media)
            .with_setting_engine(settings)
            .build();
        let client = api.new_peer_connection(Default::default()).await?;
        let (received, mut packets) = mpsc::channel(10);
        client.on_track(Box::new(move |track, _, _| {
            let received = received.clone();
            Box::pin(async move {
                while let Ok((packet, _)) = track.read_rtp().await {
                    if received.send(packet).await.is_err() {
                        break;
                    }
                }
            })
        }));
        client
            .add_transceiver_from_kind(
                RTPCodecType::Video,
                Some(RTCRtpTransceiverInit {
                    direction: RTCRtpTransceiverDirection::Recvonly,
                    send_encodings: vec![],
                }),
            )
            .await?;
        let offer = client.create_offer(None).await?;
        let mut gathering = client.gathering_complete_promise().await;
        client.set_local_description(offer).await?;
        timeout(SIGNAL_TIMEOUT, gathering.recv()).await?;
        let mut socket = UnixStream::connect(&path).await?;
        socket
            .write_all(
                serde_json::to_string(&client.local_description().await.unwrap())?.as_bytes(),
            )
            .await?;
        socket.write_all(b"\n").await?;
        let mut response = String::new();
        timeout(
            Duration::from_secs(6),
            BufReader::new(socket).read_line(&mut response),
        )
        .await??;
        let answer: serde_json::Value = serde_json::from_str(&response)?;
        assert!(answer["answer"].is_object(), "{answer}");
        client
            .set_remote_description(serde_json::from_value(answer["answer"].clone())?)
            .await?;
        assert_eq!(
            timeout(Duration::from_secs(8), async {
                let mut pts = 33;
                loop {
                    output.push(frame(pts));
                    pts += 33;
                    if let Ok(packet) = timeout(Duration::from_millis(33), packets.recv()).await {
                        if let Some(packet) = packet {
                            if packet.header.marker {
                                break packet.payload[0] & 31;
                            }
                        }
                    }
                }
            })
            .await?,
            28
        );
        client.close().await?;
        drop(output);
        std::fs::remove_file(path)?;
        Ok(())
    }
}

async fn run(
    listener: UnixListener,
    config: watch::Receiver<Option<VideoConfig>>,
    mut frames: mpsc::Receiver<EncodedFrame>,
    skipped: Arc<AtomicU64>,
    refresh: Option<Arc<Refresh>>,
) {
    let signal_refresh = refresh.clone();
    let viewer = Arc::new(Mutex::new(None::<Arc<Viewer>>));
    let signal_viewer = viewer.clone();
    let signaling = tokio::spawn(async move {
        while let Ok((socket, _)) = listener.accept().await {
            if let Err(error) =
                signal(socket, config.clone(), signal_viewer.clone(), signal_refresh.clone()).await
            {
                eprintln!("WebRTC signaling failed: {error}");
            }
        }
    });
    let mut packetizer = Packetizer::new();
    let mut active_viewer: Option<Arc<Viewer>> = None;
    let mut await_idr = true;
    let mut asked = false;
    let mut counters = Counters::default();
    let started = Instant::now();
    let mut report = tokio::time::interval(Duration::from_secs(1));
    loop {
        tokio::select! {
            frame = frames.recv() => {
                let Some(frame) = frame else { break };
                let current = viewer.lock().await.clone();
                let connected = current.as_ref().is_some_and(|peer| {
                    peer.connection.connection_state() == RTCPeerConnectionState::Connected
                });
                if let Some(d) = refresh.as_ref().and_then(|g| g.demand.as_ref()) {
                    d.connected.store(connected, Relaxed);
                }
                let Some(current) = current else {
                    active_viewer = None;
                    await_idr = true;
                    asked = false;
                    continue;
                };
                if !connected {
                    await_idr = true;
                    asked = false;
                    continue;
                }
                if !active_viewer.as_ref().is_some_and(|old| Arc::ptr_eq(old, &current)) {
                    active_viewer = Some(current.clone());
                    packetizer = Packetizer::new();
                    await_idr = true;
                    asked = false;
                }
                if let Some(g) = &refresh {
                    let lost = current.pli.swap(false, Relaxed);
                    if frame.key == 0 && (lost || (await_idr && !asked)) {
                        g.request();
                        asked = true;
                    }
                }
                if await_idr && frame.key == 0 {
                    continue;
                }
                let time = Instant::now();
                #[cfg(feature = "rtp-stream")]
                let prepared = packetizer.prepare(&frame);
                #[cfg(not(feature = "rtp-stream"))]
                let prepared = packetizer.packets(&frame);
                let Ok(packets) = prepared else {
                    if let Some(g) = &refresh {
                        await_idr = true;
                        asked = true;
                        g.request();
                    }
                    continue;
                };
                if packets.is_empty() {
                    if let Some(g) = &refresh {
                        await_idr = true;
                        asked = true;
                        g.request();
                    }
                    continue;
                }
                counters.payload_us += time.elapsed().as_micros() as u64;
                counters.frames += 1;
                await_idr = false;
                asked = false;
                #[cfg(feature = "rtp-stream")]
                let packets = {
                    let mut batch = packets;
                    let elapsed = &mut counters.fragment_time;
                    std::iter::from_fn(move || {
                        let start = Instant::now();
                        let result = batch.next();
                        *elapsed += start.elapsed();
                        result
                    })
                };
                for packet in packets {
                    let sent = current.track.write_rtp(&packet).await;
                    if !matches!(sent, Ok(n) if n > 0) {
                        await_idr = true;
                        if let Some(g) = &refresh { g.request(); asked = true; }
                        break;
                    }
                    counters.packets += 1;
                    counters.bytes += (12 + packet.payload.len()) as u64;
                    counters.completed += u64::from(packet.header.marker);
                }
            }
            _ = report.tick() => {
                eprintln!("{}", json!({
                    "rtp_sample_ms": started.elapsed().as_millis(),
                    "rtp_frames": counters.frames,
                    "rtp_sent_frames": counters.completed,
                    "rtp_bytes": counters.bytes,
                    "rtp_packets": counters.packets,
                    "rtp_payload_us": counters.total_payload_us(),
                    "rtp_queue_drops": skipped.load(Relaxed),
                }));
            }
        }
    }
    signaling.abort();
    let final_viewer = viewer.lock().await.take();
    if let Some(viewer) = final_viewer {
        let _ = viewer.connection.close().await;
    }
}
