"use strict";

const byId = (id) => document.getElementById(id);
const connection = byId("connection");
const start = byId("start");
const stop = byId("stop");
const message = byId("message");
const play = byId("play");
const video = byId("video");
const tracks = {"cpu-trend": [], "memory-trend": [], "encoded-trend": []};
const format = (value, unit, digits = 1) =>
  Number.isFinite(value) ? `${value.toFixed(digits)} ${unit}` : "—";
const draw = (name, sample, upperBound) => {
  const canvas = byId(name);
  const track = tracks[name];
  track.push(Number.isFinite(sample) ? sample : null);
  if (track.length > 60) track.shift();
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(canvas.clientWidth * scale);
  canvas.height = Math.round(canvas.clientHeight * scale);
  const ctx = canvas.getContext("2d");
  ctx.strokeStyle = "#95f3bc";
  ctx.lineWidth = 1.6 * scale;
  ctx.beginPath();
  let connected = false;
  track.forEach((value, index) => {
    if (value === null) {
      connected = false;
      return;
    }
    const x = canvas.width * index / 59;
    const y = (canvas.height - 2 * scale) * (1 - Math.min(1, value / upperBound)) + scale;
    if (connected) ctx.lineTo(x, y);
    else ctx.moveTo(x, y);
    connected = true;
  });
  ctx.stroke();
};

const active = ["starting", "running", "stopping"];
const stateLabels = {idle: "待机", starting: "正在连接采集", running: "独立转码中", stopping: "正在停止", error: "转码中断"};
const modeLabels = {software: "CPU 软解", hardware: "硬件解码", hybrid: "混合"};
let peer = null;
let firstFrameDeadline = null;
let receiveSample = null;
let presented = null;
let presentationCallback = null;
// Keep a fixed-size histogram. Do not collect frame data or retain timestamps.
function newCadence() {
  return {prev: null, n: 0, elapsed: 0, frames: 0, longest: 0, missed: 0, bins: new Uint32Array(501)};
}
let cadence = newCadence();
function observePresentation(s, time, number) {
  const prev = s.prev;
  if (!Number.isFinite(time) || !Number.isFinite(number)) { s.prev = null; return; }
  s.prev = {time, number};
  if (!prev || number <= prev.number || time <= prev.time) return;
  const dt = time - prev.time, count = number - prev.number;
  s.elapsed += dt;
  s.frames += count;
  // Callback gaps cannot tell us the spacing of the individual frames.
  if (count !== 1) { s.missed += count - 1; return; }
  s.bins[Math.min(500, Math.round(dt))]++;
  s.n++;
  s.longest = Math.max(s.longest, dt);
}
function describeCadence(s) {
  if (!s.n || !s.elapsed) return "";
  let target = Math.ceil(0.95 * s.n), p95 = 0;
  while (p95 < 500 && (target -= s.bins[p95]) > 0) p95++;
  return " 前台平均 " + (1000 * s.frames / s.elapsed).toFixed(2) +
    " fps · 帧间隔 P95 " + (p95 === 500 ? "≥500" : p95) + " ms · 最长 " +
    s.longest.toFixed(1) + " ms · 有效间隔 " + s.n + " · 未采样帧 " + s.missed + "。";
}
document.addEventListener("visibilitychange", () => { cadence.prev = null; presented = null; });
const waitingDetail = byId("playback-detail").textContent;
const clientMetrics = ["received-fps", "presented-fps", "received-bitrate", "client-decode",
  "client-buffer", "client-rtt", "client-drops"];

function resetClientMetrics() {
  receiveSample = null;
  clientMetrics.forEach(id => { byId(id).textContent = "—"; });
  byId("playback-detail").textContent = waitingDetail;
}
const readings = [
  ["source-rate", "source_fps", "fps"], ["hardware-rate", "hardware_fps", "fps"],
  ["hardware-delay", "hardware_ms", "ms"], ["software-rate", "software_fps", "fps"],
  ["software-delay", "software_ms", "ms"], ["encoder-input", "encoder_input_fps", "fps"],
  ["encoder-output", "encoded_fps", "fps"], ["encoder-delay", "encode_ms", "ms"],
];

let lastStatus;
const direct = byId("direct");
const shared = byId("shared");
function updateRoute(status) {
  const busy = active.includes(status.state);
  const hardware = byId("controls").elements.mode.value === "hardware";
  byId("direct-row").hidden = !status.direct_enabled;
  direct.disabled = busy || !hardware || !status.direct_enabled;
  if (busy) direct.checked = !!status.direct_active;
  else if (direct.disabled || lastStatus?.direct_active) direct.checked = false;
  const selected = busy ? status.direct_active : direct.checked;
  const allowShared = selected && status.shared_trial_seconds > 0;
  byId("shared-row").hidden = !allowShared;
  const fixedSeconds = status.fixed_import_seconds || 0;
  const sharedSeconds = status.shared_trial_seconds || 0;
  const viewerSeconds = status.viewer_trial_seconds || 0;
  const directSeconds = viewerSeconds && fixedSeconds
    ? Math.min(viewerSeconds, fixedSeconds) : viewerSeconds || fixedSeconds;
  const together = directSeconds ? Math.min(directSeconds, sharedSeconds) : sharedSeconds;
  byId("shared-duration").textContent = together || "";
  shared.disabled = busy || !allowShared;
  if (busy) shared.checked = !!status.shared_active;
  else if (!allowShared || lastStatus?.direct_active) shared.checked = false;
  const useShared = busy ? status.shared_active : shared.checked;
  const inp = status.jpeg_input;
  const detail = byId("jpeg-input");
  detail.hidden = !(busy && selected && inp && typeof inp.jpeg_shared === "boolean");
  detail.replaceChildren();
  if (!detail.hidden) {
    const item = (name, value) => {
      const cell = document.createElement("div");
      const label = document.createElement("span");
      const number = document.createElement("strong");
      label.textContent = name;
      number.textContent = value;
      cell.append(label, number);
      detail.append(cell);
    };
    item("JPEG 输入", inp.jpeg_shared ? "DMA-BUF" : "MMAP");
    item("累计复制", format(inp.jpeg_copied / 1048576, "MiB", 2));
    item("累计提交", format(inp.jpeg_submitted / 1048576, "MiB", 2));
    item("归还 / 序号缺口", inp.jpeg_returns + " / " + inp.jpeg_gaps);
    const bindings = status.hcodec_imports;
    const count = bindings && bindings.binds + bindings.changes + bindings.reuses;
    if (count > 0) {
      item("HCODEC 输入索引", bindings.hcodec_indices + " 个");
      item("首次绑定 / 换绑", bindings.binds + " / " + bindings.changes);
      item("复用次数", bindings.reuses);
      item("平均入队", format(bindings.qbuf_ns / count / 1e6, "ms", 3));
    }
  }
  const trial = byId("fixed-trial");
  const names = [fixedSeconds && "固定索引", viewerSeconds && "空闲抽帧"].filter(Boolean);
  trial.hidden = !(selected && names.length);
  trial.textContent = trial.hidden ? "" : names.join(" + ") + "试验 · " +
    (useShared ? together : directSeconds) + " 秒后自动停止" +
    (viewerSeconds ? " · 无人观看时约 5 fps，接入播放恢复全速" : "");
  const viewer = status.viewer_stats;
  if (!trial.hidden && viewerSeconds && busy && typeof viewer?.viewer_connected === "boolean") {
    trial.textContent += (viewer.viewer_connected ? " · 播放端已连接" : " · 等待播放") +
      " · 空闲期间跳过 " + viewer.idle_omitted + " 帧（" + format(viewer.idle_bytes / 1048576, "MiB", 2) + " MJPEG）";
  }
  byId("route").textContent = selected ? (useShared ? "共享输入" : "MMAP 输入") : "经 OneKVM";
  byId("source-summary").textContent = status.source_label ||
    (selected ? "USB 直采 → VDEC → DMA-BUF → HCODEC → WebRTC" : "OneKVM 采集 → MJPEG 解码 → H.264 硬编码");
  const target = status.active_capture || (selected ? {width:1920, height:1080, fps:30} : status.capture);
  byId("capture-label").textContent = status.active_capture ? "本次转码参数" : "转码预设";
  byId("capture").textContent = `${target.width} × ${target.height} / ${target.fps} fps`;
  if (status.state === "idle" && !status.source_label && status.enabled && message.dataset.action !== "error")
    message.textContent = selected ? "手动启动 · 采集卡忙时不会抢占或自动切换输入。" : "按需启动 · 硬解档最高 30 fps，60 fps 输入会抽帧。";
  for (const radio of byId("controls").elements.mode) {
    if (busy) radio.checked = radio.value === status.mode;
    radio.disabled = busy;
  }
  lastStatus = status;
  return target;
}

function render(status) {
  const {host, engine, transport, state, mode, source_label: sourceLabel} = status;
  connection.textContent = "控制服务在线";
  connection.classList.add("online");
  const target = updateRoute(status);
  const proc = status.process || {};
  byId("process-cpu").textContent = format(proc.cpu_percent, "%");
  byId("process-pss").textContent = format(proc.pss_bytes == null ? NaN : proc.pss_bytes / 1048576, "MiB", 2);
  // Idle samples have fewer encoded frames than captured frames.
  byId("reduction").textContent = !(status.direct_active && status.viewer_trial_seconds) && engine.source_mbps > 0
    ? format(100 * (1 - engine.h264_mbps / engine.source_mbps), "%") : "—";
  byId("arrivals").textContent = format(engine.arrival_fps ?? engine.source_fps, "fps");
  byId("run-state").textContent = sourceLabel ?? (stateLabels[state] + (active.includes(state) ? ` · ${modeLabels[mode]}` : ""));
  start.disabled = !status.enabled || active.includes(state);
  stop.disabled = !status.enabled || !["running", "starting"].includes(state);
  if (peer && state !== "running") closePlayback("独立转码已停止");
  play.disabled = state !== "running";
  if (status.error) message.textContent = status.error;
  else if (sourceLabel) message.textContent = "当前仅回放编码样本。";
  else if (!status.enabled) message.textContent = "监控已开启，独立转码尚未启用。";
  else if (state === "running" && status.direct_active && status.viewer_trial_seconds) {
    const v = status.viewer_stats;
    message.textContent = typeof v?.viewer_connected === "boolean"
      ? (v.viewer_connected ? "播放端已连接 · 全速转码" : "等待播放 · 点击「连接播放」恢复全速")
      : "等待观看状态数据";
  }
  else if (state === "running" && status.direct_active && status.fixed_import_seconds)
    message.textContent = "固定索引试验中，点击「连接播放」查看画面。可随时停止。";
  else if (state === "running" && status.shared_active)
    message.textContent = "共享输入试验中，点击「连接播放」查看画面。到时自动停止，也可手动停止。";
  else if (state === "running") message.textContent = "转码中，点击「连接播放」查看画面。离开控制页约 90 秒后自动停止。";
  else if (state === "stopping") message.textContent = "正在释放设备并检查原驱动。";
  byId("cpu").textContent = format(host.cpu_percent, "%", 0);
  byId("memory").textContent = format(host.memory_bytes / 1073741824, "GiB", 2);
  byId("memory-total").textContent = host.memory_total_bytes
    ? `总内存 ${format(host.memory_total_bytes / 1073741824, "GiB", 2)}` : "整机已用内存";
  byId("encoded").textContent = format(engine.encoded_fps, "fps");
  byId("encoded-bitrate").textContent = Number.isFinite(engine.h264_mbps)
    ? `视频净码率 ${format(engine.h264_mbps, "Mbps", 2)}` : "等待编码数据";
  readings.forEach(([id, key, unit]) => { byId(id).textContent = format(engine[key], unit); });
  byId("source-bitrate").textContent = format(engine.arrival_mbps ?? engine.source_mbps, "Mbps MJPEG", 2);
  byId("software-workers").textContent = Number.isFinite(engine.cpu_workers_active)
    ? (engine.cpu_workers_active
      ? `${engine.cpu_workers_active} 路在线 · ${format(engine.cpu_cores_equivalent, "等效核心", 2)}`
      : "本采样窗未参与")
    : "—";
  byId("packed-rate").textContent = format(transport.packed_fps, "fps");
  byId("packet-delay").textContent = format(transport.packetization_ms, "ms", 3);
  byId("packet-rate").textContent = format(transport.sent_packets_per_second, "包/秒", 0);
  byId("sent-rate").textContent = format(transport.sent_fps, "fps");
  byId("sent-bitrate").textContent = format(transport.rtp_mbps, "Mbps RTP", 2);
  byId("drops").textContent = `转码丢帧 ${format(engine.drops_per_second, "帧/秒")} · 传输队列丢帧 ${format(transport.transport_drops_per_second, "帧/秒")}`;
  draw("cpu-trend", host.cpu_percent, 100);
  draw("memory-trend", 100 * host.memory_bytes / host.memory_total_bytes, 100);
  if (Number.isFinite(engine.encode_errors_per_second)) {
    byId("drops").textContent += ` · 其中编码错误 ${format(engine.encode_errors_per_second, "帧/秒")}`;
  }
  if (Number.isInteger(status.startup_skipped)) {
    byId("drops").textContent += ` · 启动期跳过 ${status.startup_skipped} 帧`;
  }
  draw("encoded-trend", engine.encoded_fps, target.fps);
}

function describeSource({format: fmt, width, height, fps}) {
  return [fmt, width && height ? `${width} × ${height}` : null,
    fps ? `${Number(fps.toFixed(2))} fps` : null].filter(Boolean).join(" · ") || "未报告";
}

async function refreshSource() {
  const note = byId("source-note");
  try {
    const response = await fetch("/api/source", {cache: "no-store", signal: AbortSignal.timeout(3800)});
    const info = await response.json();
    if (!response.ok) throw new Error(info.message);
    const {configured, input, switching, stream_mode: mode} = info;
    byId("configured").textContent = describeSource(configured);
    byId("reported").textContent = lastStatus?.direct_active ? "直采期间暂停回读" : input.state === "locked" ? describeSource(input)
      : input.state === "no_signal" ? "无信号" : "设备未报告";
    const differs = input.state === "locked" && ["width", "height", "fps", "format"].some(
      k => input[k] && configured[k] && input[k] !== configured[k]);
    const notes = [switching ? "正在切换串流" : mode === "mjpeg" ? "纯 MJPEG"
      : mode ? `WebRTC · ${mode.toUpperCase()}，独立转码需切换到纯 MJPEG` : "串流模式未知"];
    if (differs) notes.push("保存设置与设备回读不同");
    notes.push(lastStatus?.direct_active
      ? "直采独占设备，实际到达帧率由引擎报告"
      : "设备参数可能随串流启动改变，实测帧率仅在独立转码时显示");
    note.textContent = notes.join("。") + "。";
    note.classList.toggle("warn", differs || input.state === "no_signal");
  } catch (error) {
    byId("configured").textContent = byId("reported").textContent = "—";
    note.classList.remove("warn");
    note.textContent = error.message?.startsWith("请先") ? error.message + "登录后可查看采集参数。"
      : "暂时无法读取 OneKVM 参数，系统监控仍可使用。";
  } finally {
    setTimeout(refreshSource, 15000);
  }
}

function detachViewer(id) {
  if (typeof id !== "string" || !/^[0-9a-f]{32}$/.test(id)) return;
  fetch("/api/disconnect", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({playback_id: id}), keepalive: true,
  }).catch(() => {}); // On an abrupt disconnect ICE and the session timer still apply.
}

function closePlayback(status) {
  clearTimeout(firstFrameDeadline);
  firstFrameDeadline = null;
  const old = peer;
  peer = null;
  old?.close();
  detachViewer(old?.playbackId);
  if (presentationCallback !== null) video.cancelVideoFrameCallback?.(presentationCallback);
  presented = presentationCallback = null;
  cadence = newCadence();
  resetClientMetrics();
  video.srcObject = null;
  video.hidden = true;
  play.textContent = "连接播放";
  byId("playback-state").textContent = status;
}

function waitForIce(connection) {
  if (connection.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    function done() {
      connection.removeEventListener("icegatheringstatechange", check);
      clearTimeout(deadline);
      resolve();
    }
    const check = () => { if (connection.iceGatheringState === "complete") done(); };
    const deadline = setTimeout(done, 4000);
    connection.addEventListener("icegatheringstatechange", check);
    check();
  });
}

async function connectPlayback() {
  if (peer) return closePlayback("播放已断开");
  if (!window.RTCPeerConnection) return closePlayback("浏览器未提供 WebRTC");
  const connection = new RTCPeerConnection({iceServers: []});
  peer = connection;
  play.textContent = "断开播放";
  byId("playback-state").textContent = "正在建立 WebRTC 连接";
  connection.ontrack = ({track}) => {
    if (peer !== connection) return;
    video.srcObject = new MediaStream([track]);
    video.hidden = false;
    if (video.requestVideoFrameCallback) {
      const onFrame = (_, metadata) => {
        if (peer !== connection) return;
        if (!document.hidden) {
          presented = metadata.presentedFrames;
          observePresentation(cadence, metadata.expectedDisplayTime, presented);
        }
        presentationCallback = video.requestVideoFrameCallback(onFrame);
      };
      presentationCallback = video.requestVideoFrameCallback(onFrame);
    }
    video.play().catch(() => {
      if (peer === connection) closePlayback("浏览器未能开始播放，请重新连接。");
    });
  };
  connection.onconnectionstatechange = () => {
    if (peer !== connection) return;
    if (connection.connectionState === "failed") closePlayback("WebRTC 连接失败");
    if (connection.connectionState === "disconnected") {
      resetClientMetrics();
      byId("playback-state").textContent = "播放连接中断";
    }
    if (connection.connectionState === "connected") byId("playback-state").textContent = "WebRTC 已连接";
  };
  try {
    const transceiver = connection.addTransceiver("video", {direction: "recvonly"});
    const codecs = RTCRtpReceiver.getCapabilities("video")?.codecs.filter(
      (codec) => codec.mimeType.toLowerCase() === "video/h264"
    );
    if (codecs?.length && transceiver.setCodecPreferences) transceiver.setCodecPreferences(codecs);
    await connection.setLocalDescription(await connection.createOffer());
    await waitForIce(connection);
    if (peer !== connection) return;
    const response = await fetch("/api/offer", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(connection.localDescription), signal: AbortSignal.timeout(12000),
    });
    const reply = await response.json();
    if (peer !== connection) return detachViewer(reply.playback_id);
    connection.playbackId = reply.playback_id;
    if (!response.ok) throw new Error(reply.message);
    // This service sends a complete answer and does not trickle ICE.
    if (!/^a=candidate:/m.test(reply.answer?.sdp || "")) {
      throw new Error("N1 未提供 WebRTC 网络地址，请检查服务的网卡枚举权限。");
    }
    await connection.setRemoteDescription(reply.answer);
    if (peer !== connection) return;
    firstFrameDeadline = setTimeout(() => {
      if (peer !== connection) return;
      if (connection.connectionState !== "connected") {
        closePlayback("WebRTC 连接超时，请检查与 N1 的局域网 UDP 连通性。");
      } else if (video.readyState < 2) {
        closePlayback("WebRTC 已连接，但未收到可播放的首帧。请检查 H.264 输出和发送帧率。");
      }
    }, 12000);
  } catch (error) {
    if (peer === connection) closePlayback(error.message || "播放协商失败");
  }
}

function clientRates(previous, current, seconds) {
  const delta = name => {
    const a = previous[name], b = current[name];
    return Number.isFinite(a) && Number.isFinite(b) && b >= a ? b - a : NaN;
  };
  const decoded = delta("framesDecoded"), emitted = delta("jitterBufferEmittedCount");
  const headers = current.headerBytesReceived === undefined ? 0 : delta("headerBytesReceived");
  return {
    decoded: decoded / seconds,
    presented: delta("presented") / seconds,
    mbps: (delta("bytesReceived") + headers) * 8e-6 / seconds,
    decodeMs: decoded > 0 ? delta("totalDecodeTime") * 1000 / decoded : NaN,
    bufferMs: emitted > 0 ? delta("jitterBufferDelay") * 1000 / emitted : NaN,
  };
}

async function refreshPlayback() {
  const connection = peer;
  if (!connection || connection.connectionState !== "connected") return;
  const reports = await connection.getStats();
  if (peer !== connection) return;
  let observed = false;
  reports.forEach((entry) => {
    if (entry.type !== "inbound-rtp" || entry.kind !== "video") return;
    observed = true;
    const current = {...entry, presented: document.hidden ? null : presented};
    const transport = reports.get(entry.transportId);
    const pair = reports.get(transport?.selectedCandidatePairId);
    byId("client-rtt").textContent = format(pair?.currentRoundTripTime * 1000, "ms");
    byId("client-drops").textContent = `${entry.framesDropped ?? "—"} / ${entry.freezeCount ?? "—"}`;
    const resolution = entry.frameWidth && entry.frameHeight ? `${entry.frameWidth} × ${entry.frameHeight}` : "等待首帧";
    const lost = Number.isFinite(entry.packetsLost) ? Math.max(0, entry.packetsLost) : "—";
    byId("playback-detail").textContent = document.hidden ? "后台页面暂停统计画面呈现帧率。"
      : `${resolution} · 累计丢包 ${lost} · 解码和缓冲为单帧平均值，网络往返为当前连接 RTT。` +
        describeCadence(cadence);
    if (receiveSample?.id === entry.id && entry.timestamp > receiveSample.timestamp) {
      const seconds = (entry.timestamp - receiveSample.timestamp) / 1000;
      const rates = clientRates(receiveSample, current, seconds);
      byId("received-fps").textContent = format(rates.decoded, "fps");
      byId("presented-fps").textContent = format(rates.presented, "fps");
      byId("received-bitrate").textContent = format(rates.mbps, "Mbps", 2);
      byId("client-decode").textContent = format(rates.decodeMs, "ms", 2);
      byId("client-buffer").textContent = format(rates.bufferMs, "ms");
    }
    receiveSample = current;
  });
  if (!observed) resetClientMetrics();
}

async function refresh() {
  try {
    const response = await fetch("/api/status", {cache: "no-store", signal: AbortSignal.timeout(2500)});
    if (!response.ok) throw new Error();
    render(await response.json());
    await refreshPlayback().catch(() => {});
  } catch {
    connection.textContent = "控制服务断开";
    connection.classList.remove("online");
    start.disabled = stop.disabled = true;
    byId("run-state").textContent = "数据已暂停更新";
  } finally {
    setTimeout(refresh, 1000);
  }
}

async function submit(action, data) {
  start.disabled = stop.disabled = true;
  try {
    const response = await fetch(`/api/${action}`, {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
      signal: AbortSignal.timeout(5000),
    });
    message.textContent = (await response.json()).message;
    message.dataset.action = response.ok ? "ok" : "error";
  } catch {
    message.textContent = "控制请求未完成，请查看服务状态。";
  }
}

byId("controls").addEventListener("submit", (event) => {
  event.preventDefault();
  const mode = new FormData(event.currentTarget).get("mode");
  submit("start", {mode, direct: !direct.disabled && direct.checked,
    shared: !shared.disabled && shared.checked});
});
byId("controls").addEventListener("change", () => { if (lastStatus) updateRoute(lastStatus); });
stop.addEventListener("click", () => submit("stop", {}));
play.addEventListener("click", connectPlayback);
refresh();
refreshSource();

window.addEventListener("pagehide", () => { if (peer) closePlayback(""); });
