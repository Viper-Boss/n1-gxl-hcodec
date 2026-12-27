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
document.addEventListener("visibilitychange", () => { cadence.prev = null; presented = null; receiveSample = null; });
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
let inputInfo;
const tuned = byId("enhanced");
const watch = byId("watch");
let pendingWatch = null;
let commandBusy = false;
const mib = bytes => Number.isFinite(bytes) ? format(bytes / 1048576, "MiB", 1) : "—";
const ms = us => us > 0 ? format(us / 1000, "ms", 2) : "—";
let sourcePhase = "loading";
let readingSource = false;
let nextSource;
let lastSourceCheck = -Infinity;
let statusOnline = false;
function inputPoint() {
  if (!inputInfo || inputInfo.switching || inputInfo.stream_mode !== "mjpeg"
      || inputInfo.input?.state === "no_signal") return null;
  const point = inputInfo.input?.state === "locked" ? inputInfo.input : inputInfo.configured;
  const fps = point?.fps ?? inputInfo.configured?.fps;
  return point && ["MJPEG", "MJPG"].includes(point.format) && point.width && point.height && fps
    ? {...point, fps} : null;
}

function matchingMode(status) {
  const point = inputPoint();
  if (!point || point.width !== 1920 || point.height !== 1080) return null;
  const matches = rate => point.fps >= rate * .9985 && point.fps <= rate;
  return matches(30) && status.hardware30_enabled ? "hardware" :
         matches(60) && status.hybrid60_enabled ? "hybrid" : null;
}

function blockedInput() {
  if (sourcePhase === "loading") return "正在检查登录和输入信号…";
  if (sourcePhase === "login") return "在同一浏览器登录 OneKVM，再回到这里检测。监控无需登录。";
  if (!inputInfo) return "暂时读不到输入，请检查 OneKVM 后重新检测。";
  if (inputInfo.switching) return "正在切换串流，请稍后重新检测。";
  if (inputInfo.stream_mode !== "mjpeg") return "请在 OneKVM 选择纯 MJPEG，再回来检测。";
  if (direct.checked) return "";
  if (inputInfo.input?.state === "no_signal") return "采集卡没有信号，请检查 HDMI 输入和供电。";
  const source = inputPoint();
  if (!source) return "请确认采集卡使用 MJPEG 并能读到分辨率和帧率。";
  const {width, height, fps} = source;
  if (width < 256 || width > 1920 || height < 144 || height > 1080 ||
      width % 2 || height % 2 || fps < 1 || fps > 60) return "当前输入超出范围，请选择偶数尺寸、最高 1080p60 的 MJPEG。";
  return "";
}

function guide(status) {
  const busy = active.includes(status.state);
  const panel = byId("source-guide");
  const login = byId("one-login");
  const suggest = byId("suggest");
  const hold = status.lease === "unconfirmed";
  const issue = blockedInput();
  const mode = matchingMode(status);
  const selected = byId("controls").elements.mode.value;
  const mismatch = tuned.checked && mode !== selected;
  const recommend = mode === "hybrid" ? "1080p60 混合增强" : "1080p30 硬解增强";
  const warn = hold || (!busy && (issue || mismatch));
  panel.parentElement.hidden = busy && !hold && !issue || !status.enabled;
  panel.classList.toggle("warn", Boolean(warn));
  login.hidden = !login.hasAttribute("href") || (sourcePhase !== "login" && (!inputInfo || inputInfo.stream_mode === "mjpeg"));
  suggest.hidden = busy || !!issue || !mode || hold || direct.checked || (mode === selected && tuned.checked);
  suggest.disabled = commandBusy || !statusOnline;
  suggest.textContent = "选用" + recommend;
  panel.textContent = hold ? "上次归还驱动未确认，请检查硬件服务，暂时不能启动。"
    : issue || (mismatch ? "输入已变化。请取消增强或重新选择匹配的档位，避免误用普通档。"
      : direct.checked ? "直连仅使用空闲采集卡。请先关闭 OneKVM 画面预览。"
      : tuned.checked ? "已选" + recommend + "。启动时会再检查 MJPEG 4:2:2，停止后恢复原驱动。"
      : mode ? "建议" + recommend + "。选档不会自动取流，保留普通档也可手动启动。"
      : "当前为普通档。增强适用于 1080p30 或 1080p60 的 MJPEG 4:2:2。");
  start.disabled = watch.disabled = commandBusy || !statusOnline || !status.enabled || busy || hold || !!issue || mismatch;
}

function updateTuned(status) {
  const busy = active.includes(status.state);
  const mode = busy ? status.mode : byId("controls").elements.mode.value;
  const hardware = mode === "hardware";
  const supported = hardware ? status.hardware30_enabled : mode === "hybrid" && status.hybrid60_enabled;
  const available = matchingMode(status) === mode;
  const enabled = status.hardware30_active || status.hybrid60_active;
  const exclusive = hardware && direct.checked;
  byId("tuned-row").hidden = !supported;
  byId("tuned-name").textContent = hardware ? "1080p30 硬解增强" : "1080p60 混合增强";
  if (busy) tuned.checked = !!enabled;
  else if (exclusive || !supported || lastStatus?.hybrid60_active || lastStatus?.hardware30_active ||
           tuned.dataset.mode !== mode) tuned.checked = false;
  // An input change must never turn a manual enhanced start into a legacy start.
  tuned.disabled = busy || exclusive || !supported || (!available && !tuned.checked);
  tuned.dataset.mode = mode;
  const need = hardware ? "29.97 或 30" : "59.94 或 60";
  byId("tuned-note").textContent = exclusive
    ? "直采使用原有驱动路径。取消直连后可选择增强档。"
    : !available && !enabled ? "需已登录并使用 1920 × 1080、" + need + " fps 的纯 MJPEG 输入。控制台不会修改 OneKVM。"
    : (hardware ? "全硬件编解码，按实际帧数分配码率。"
                : "VDEC 与两路 CPU 共享工作，使用三槽软解缓冲。") +
      (enabled ? "增强驱动使用中，停止后恢复原驱动。" : "仅本次启用，停止后恢复原驱动。");
}

function value(id, text, alert = false) {
  const el = byId(id);
  el.textContent = text ?? "—";
  el.dataset.alert = String(alert);
}

function drawParts(t) {
  const values = [t.submit_us, t.capture_us, t.output_us, t.finish_us];
  const sum = values.reduce((a,b) => a + b, 0);
  const area = byId("split-chart");
  area.hidden = !(t.p_frames && Number.isFinite(sum) && sum > 0);
  if (area.hidden) return;
  const canvas = byId("part-bar");
  const colors = ["#74ebc2","#7cbeff","#ccb0ff","#ffc583"];
  const names = ["提交输入", "等待编码结果", "OUTPUT 出队", "复制与归还"];
  const legend = byId("part-legend");
  legend.replaceChildren();
  canvas.width = Math.round(canvas.clientWidth * (window.devicePixelRatio || 1));
  canvas.height = 12;
  const ctx = canvas.getContext("2d");
  let x = 0;
  values.forEach((n, i) => {
    const part = document.createElement("span");
    part.textContent = names[i] + " " + format(n / 1000, "ms", 3);
    legend.append(part);
    const width = canvas.width * n / sum;
    ctx.fillStyle = colors[i];
    ctx.fillRect(x, 0, width, canvas.height);
    x += width;
  });
}

function diagnostics(status) {
  const host = status.host || {}, t = status.timing || {}, totals = status.summary || {};
  const s = status.transport || {}, last = status.last_run;
  const labels = {idle:"未申请", pending:"正在申请", active:"使用中", restoring:"恢复中",
    restored:"原驱动已恢复", unconfirmed:"恢复未确认", external:"外部管理"};
  value("version", status.version ? "· v" + status.version : "");
  value("lease-state", labels[status.lease] ?? "—", status.lease === "unconfirmed");
  value("profile", status.hardware30_active ? "硬解增强 · 30 fps 目标" : status.hybrid60_active ? "混合增强 · 60 fps 目标" :
    (status.direct_active ? "USB 直采" : "独立按需转码"));
  value("temperature", format(host.temperature_c, "°C", 1), host.temperature_c >= 70);
  value("hot", totals.temperature_max_c != null
    ? "本次最高 " + format(totals.temperature_max_c, "°C", 1) : "系统温度传感器");
  value("cma", mib(host.cma_free_bytes));
  value("cma-total", host.cma_total_bytes ? "预留 " + mib(host.cma_total_bytes) : "连续内存");
  value("rate-mean", format(totals.mean_mbps, "Mbps", 2), totals.mean_mbps > status.kbps / 1000);
  value("rate-target", status.kbps ? "目标 " + format(status.kbps / 1000, "Mbps", 1) : "H.264 净码率");
  const budget = 1000 / t.fps;
  value("deadline", t.fps ? "最近采样窗 · 每帧预算 " + format(budget, "ms", 2) : "等待编码数据");
  value("p95", ms(t.p95_us), t.p95_us > budget * 1000);
  value("pmax", ms(t.p_max_us), t.p_late > 0);
  value("p1max", ms(t.p1_max_us), t.p1_late > 0);
  value("imax", ms(t.idr_max_us));
  value("plimit", totals.p_frames ? totals.p_late + " / " + totals.p_frames : "—", totals.p_late > 0);
  value("p1limit", totals.p1_frames ? totals.p1_late + " / " + totals.p1_frames : "—", totals.p1_late > 0);
  drawParts(t);
  value("health-note", t.p_frames ? "色条对应本采样窗最慢的 P 帧。等待编码结果包含驱动调度和硬件执行。"
    : "首张 P 帧指紧随关键帧的第一张预测帧。没有样本时显示横线。");
  byId("path-note").hidden = !t.p_frames;
  value("path-note", "按输入来源统计 P 帧平均编码耗时 · VDEC " + ms(t.p_hw_us / t.p_hw)
    + " · CPU " + ms(t.p_cpu_us / t.p_cpu) + " · 本窗 IDR " + (t.idr_frames || 0) + " 帧");
  // Keep the last run inspectable after releasing the driver.
  const summary = status.summary || last || {};
  const worst = summary.p_worst_window;
  byId("ingress").hidden = !totals.ingest_frames;
  value("ingress", "引擎收齐 JPEG 至产出 H.264 · 平均 " + ms(totals.ingest_mean_us) +
    " · P95 " + ms(totals.ingest_p95_upper_us) + " · 最长 " + ms(totals.ingest_max_us) +
    "。含解码、排队与编码，不含网络和显示。");
  byId("slow-detail").hidden = !worst;
  if (worst) {
    value("run-p95", ms(summary.p95_upper_us));
    value("run-p99", ms(summary.p99_upper_us));
    value("run-worst", ms(summary.p_max_us));
    for (const [id, n] of [["run-qbuf", worst.qbuf_us], ["run-poll", worst.poll_us], ["run-dq", worst.capture_dq_us]]) {
      value(id, n == null ? "—" : format(n / 1000,"ms",3));
    }
    const where = worst.slow_cpu ? "CPU 软解" : "VDEC 硬解";
    value("slow-note", (status.summary ? "本次" : "上次") + "最慢帧来自" + where +
      (worst.slow_p1 ? " · 关键帧后首帧" : " · 普通 P 帧") + "。QBUF 属于提交阶段，poll 和码流出队属于等待阶段。整场分位数向上取整至 0.01 ms。");
    byId("flow-note").hidden = !summary.ingest_frames;
    value("flow-note", "共 " + summary.ingest_frames + " 帧 · JPEG 到 H.264 的 P95 " +
      ms(summary.ingest_p95_upper_us) + " · 解码乱序丢弃 " + summary.out_of_order +
      " 帧 · 等待编码时覆盖 " + summary.replaced + " 帧。");
    byId("hold-note").hidden = !summary.held;
    value("hold-note", "解码忙时暂存 " + summary.held + " 帧 · 恢复送解 " + summary.resumed +
      " 帧 · 最长暂存 " + ms(summary.max_hold_us) + "。只保留最新一帧，送解后仍可能丢帧。");
  }
  value("queue", s.rtp_queue_limit ? s.rtp_queue_peak + " / " + s.rtp_queue_limit : "—");
  value("send-peak", ms(s.rtp_send_max_us));
  value("send-errors", s.rtp_timeouts == null ? "—" : s.rtp_timeouts + " / " + s.rtp_recoveries,
    s.rtp_timeouts > 0 || s.rtp_write_errors > 0);
  value("cma-min", mib(totals.cma_min_bytes));
  value("errors", totals.errors, totals.errors > 0);
  value("rate-peak", format(totals.peak_mbps, "Mbps", 2));
  const rates = status.engine?.drop_rates;
  value("drop-detail", rates ? "每秒丢帧 · 输入覆盖 " + format(rates.mailbox_drops,"")
    + " · 解码器忙 " + format(rates.scheduler_drops,"") + " · 解码失败 " + format(rates.decode_drops,"")
    + " · 等待编码 " + format(rates.ready_drops,"") : "");
  byId("recap").hidden = !last || active.includes(status.state);
  if (last) {
    const browser = viewerSnapshot(localViewer, status.generation);
    byId("recap-viewer").hidden = !browser;
    if (browser) value("recap-viewer", "本页前台统计 · " + format(browser.sampled_s, "秒") +
       " · 呈现 " + format(browser.presented_fps,"fps",2) + " · 单帧解码 " + format(browser.decode_ms,"ms",2) +
       " · 抖动缓冲 " + format(browser.jitter_buffer_ms,"ms",2) + " · 卡顿 " + (browser.freezes ?? "—"));
    value("recap-text", [last.tuned ? (last.mode === "hardware" ? "硬解增强" : "混合增强") : modeLabels[last.mode],
      format(last.elapsed_ms / 1000, "秒"), last.frames + " 帧", format(last.mean_fps,"fps",2),
      format(last.mean_mbps,"Mbps",2), "P 帧超时 " + last.p_late + "/" + last.p_frames,
      "整场 P95 " + ms(last.p95_upper_us), "丢帧 " + last.drops, "编码失败 " + last.errors,
      "最低空闲 CMA " + mib(last.cma_min_bytes), labels[last.lease]
    ].join(" · "));
  }
}

function exportSummary() {
  if (!lastStatus?.last_run) return;
  const payload = {version:lastStatus.version, target_kbps:lastStatus.kbps, ...lastStatus.last_run};
  const local = viewerSnapshot(localViewer, lastStatus.generation);
  if (local) payload.browser = local;
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)], {type:"application/json"}));
  link.download = "n1-codec-summary.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

const direct = byId("direct");
const shared = byId("shared");
function updateRoute(status) {
  const busy = active.includes(status.state);
  const hardware = (busy ? status.mode : byId("controls").elements.mode.value) === "hardware";
  byId("direct-row").hidden = !status.direct_enabled;
  direct.disabled = busy || !hardware || !status.direct_enabled;
  if (busy) direct.checked = !!status.direct_active;
  else if (direct.disabled || lastStatus?.direct_active) direct.checked = false;
  updateTuned(status);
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
  const src = inputPoint() || status.capture;
  const maxFps = hardware ? 30 : 60;
  const target = status.active_capture || (selected ? {width:1920, height:1080, fps:30} :
    {width:src.width, height:src.height, fps:Math.min(maxFps, Math.ceil(src.fps))});
  byId("capture-label").textContent = status.active_capture ? "本次转码参数" : "转码预设";
  byId("capture").textContent = `${target.width} × ${target.height} / ${target.fps} fps`;
  if (status.state === "idle" && !status.source_label && status.enabled && message.dataset.action !== "error")
    message.textContent = selected ? "手动启动 · 采集卡忙时不会抢占或自动切换输入。" : hardware ? "硬解最高 30 fps，60 fps 输入会抽帧。" : "仅在手动启动后取流，帧率取决于输入与系统负载。";
  for (const radio of byId("controls").elements.mode) {
    if (busy) radio.checked = radio.value === status.mode;
    radio.disabled = busy;
  }
  lastStatus = status;
  guide(status);
  return target;
}

function render(status) {
  const {host, engine, transport, state, mode, source_label: sourceLabel} = status;
  statusOnline = true;
  connection.textContent = "控制服务在线";
  connection.classList.add("online");
  if (localViewer && localViewer.generation !== status.generation) localViewer = null;
  const target = updateRoute(status);
  diagnostics(status);
  const proc = status.process || {};
  byId("process-cpu").textContent = format(proc.cpu_percent, "%");
  byId("process-pss").textContent = format(proc.pss_bytes == null ? NaN : proc.pss_bytes / 1048576, "MiB", 2);
  // Idle samples have fewer encoded frames than captured frames.
  byId("reduction").textContent = !(status.direct_active && status.viewer_trial_seconds) && engine.source_mbps > 0
    ? format(100 * (1 - engine.h264_mbps / engine.source_mbps), "%") : "—";
  byId("arrivals").textContent = format(engine.arrival_fps ?? engine.source_fps, "fps");
  byId("run-state").textContent = sourceLabel ?? (stateLabels[state] + (active.includes(state) ? ` · ${modeLabels[mode]}` : ""));
  stop.disabled = commandBusy || !status.enabled || !["running", "starting"].includes(state);
  if (peer && state !== "running") closePlayback("独立转码已停止");
  play.disabled = state !== "running";
  if (status.error) {
    message.dataset.action = "error";
    message.textContent = status.error;
  }
  else if (state === "starting") message.textContent = "等待 H.264 首帧与播放服务就绪…";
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
  else if (state === "running") message.textContent = peer ? "独立转码中 · 停止转码将释放硬件。" :
    "转码中，点击「连接播放」查看画面。离开控制页约 90 秒后自动停止。";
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
  if (readingSource) return;
  readingSource = true;
  clearTimeout(nextSource);
  byId("recheck").disabled = true;
  const note = byId("source-note");
  try {
    const response = await fetch("/api/source", {cache: "no-store", signal: AbortSignal.timeout(3800)});
    const info = await response.json();
    if (!response.ok || !info.input || !info.configured) {
      throw Object.assign(new Error(info.message), {status:response.status});
    }
    sourcePhase = "ready";
    inputInfo = info;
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
    inputInfo = null;
    sourcePhase = [401,403].includes(error.status) ? "login" : "unavailable";
    byId("configured").textContent = byId("reported").textContent = "—";
    note.classList.remove("warn");
    note.textContent = sourcePhase === "login" ? "未登录 · 采集信息与转码操作需要 OneKVM 会话。"
      : "暂时无法读取 OneKVM 参数，系统监控仍可使用。";
  } finally {
    lastSourceCheck = performance.now();
    readingSource = false;
    byId("recheck").disabled = false;
    nextSource = setTimeout(refreshSource, 15000);
    if (lastStatus) updateRoute(lastStatus);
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

// Aggregated in this tab only. Never serialize the RTCStatsReport or
// identifiers (ICE candidate address, SSRC, offer, track id or session).
function viewerTotals(generation) {
  return {generation, samples:0, elapsed:0, frames:0, presented:0, visible:0,
    bytes:0, headers:0, decodeTime:0, decoded:0, buffered:0, emitted:0,
    rtt:0, rttSamples:0, dropped:null, freezes:null, lost:null};
}
let localViewer = null;

function addViewer(t, p, q, rtt) {
  const dt = (q.timestamp - p.timestamp) / 1000;
  if (!(dt > 0 && dt <= 4)) return;
  const delta = name => Number.isFinite(p[name]) && Number.isFinite(q[name])
      && q[name] >= p[name] ? q[name] - p[name] : null;
  const frames = delta("framesDecoded"), bytes = delta("bytesReceived");
  if (frames == null || bytes == null) return;
  t.samples++;
  t.elapsed += dt;
  t.frames += frames;
  t.bytes += bytes;
  t.headers += delta("headerBytesReceived") ?? 0;
  const presentation = delta("presented");
  if (presentation != null) { t.presented += presentation; t.visible += dt; }
  const decode = delta("totalDecodeTime"), emitted = delta("jitterBufferEmittedCount");
  const buffered = delta("jitterBufferDelay");
  if (decode != null) { t.decodeTime += decode; t.decoded += frames; }
  if (emitted != null && buffered != null) { t.buffered += buffered; t.emitted += emitted; }
  if (Number.isFinite(rtt) && rtt >= 0) { t.rtt += rtt; t.rttSamples++; }
  for (const [name, field] of [["dropped","framesDropped"],["freezes","freezeCount"],["lost","packetsLost"]]) {
    const diff = delta(field);
    if (diff != null) t[name] = (t[name] ?? 0) + diff;
  }
}
function viewerSnapshot(t, generation) {
  if (!t?.samples || generation !== t.generation || !Number.isSafeInteger(generation)) return null;
  const rate = (amount, seconds) => seconds > 0 ? Math.round(1000 * amount / seconds) / 1000 : null;
  return {
    sampled_s:rate(t.elapsed,1), visible_s:rate(t.visible,1),
    decoded_fps:rate(t.frames,t.elapsed), presented_fps:rate(t.presented,t.visible),
    video_payload_mbps:rate(t.bytes * 8e-6,t.elapsed),
    decode_ms:rate(t.decodeTime * 1000,t.decoded), jitter_buffer_ms:rate(t.buffered * 1000,t.emitted),
    rtt_mean_ms:rate(t.rtt * 1000,t.rttSamples),
    dropped:t.dropped, freezes:t.freezes, lost_packets:t.lost,
  };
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
    const current = {presented: document.hidden ? null : presented};
    for (const k of ["id","timestamp","framesDecoded","headerBytesReceived","bytesReceived",
                     "totalDecodeTime","jitterBufferDelay","jitterBufferEmittedCount",
                     "framesDropped","freezeCount","packetsLost"]) current[k] = entry[k];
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
      if (!document.hidden && Number.isSafeInteger(lastStatus?.generation)) {
        localViewer ??= viewerTotals(lastStatus.generation);
        addViewer(localViewer, receiveSample, current, pair?.currentRoundTripTime);
      }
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
    const status = await response.json();
    render(status);
    if (pendingWatch) {
      const same = status.generation === pendingWatch.generation;
      if (performance.now() > pendingWatch.expires || status.generation > pendingWatch.generation ||
          (same && (status.mode !== pendingWatch.mode || !["starting","running"].includes(status.state)))) {
        pendingWatch = null;
      } else if (same && status.state === "running") {
        pendingWatch = null;
        if (!peer) connectPlayback();
      }
    }
    await refreshPlayback().catch(() => {});
  } catch {
    statusOnline = false;
    byId("suggest").disabled = true;
    connection.textContent = "控制服务断开";
    connection.classList.remove("online");
    start.disabled = watch.disabled = stop.disabled = true;
    if (!peer) play.disabled = true;
    byId("run-state").textContent = "数据已暂停更新";
  } finally {
    setTimeout(refresh, pendingWatch || lastStatus?.state === "starting" ? 200 : 1000);
  }
}

async function submit(action, data) {
  if (commandBusy) return false;
  commandBusy = true;
  start.disabled = watch.disabled = stop.disabled = true;
  try {
    const response = await fetch(`/api/${action}`, {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
      signal: AbortSignal.timeout(5000),
    });
    message.textContent = (await response.json()).message;
    message.dataset.action = response.ok ? "ok" : "error";
    if (response.status === 401) {
      sourcePhase = "login";
      inputInfo = null;
      if (lastStatus) updateRoute(lastStatus);
      refreshSource();
    }
    return response.ok;
  } catch {
    message.textContent = "控制请求未完成，请查看服务状态。";
    message.dataset.action = "error";
    return false;
  } finally {
    commandBusy = false;
  }
}

byId("controls").addEventListener("submit", async (event) => {
  event.preventDefault();
  const mode = new FormData(event.currentTarget).get("mode");
  if (commandBusy || start.disabled) return;
  const intent = event.submitter === watch && Number.isSafeInteger(lastStatus?.generation)
    ? {generation:lastStatus.generation + 1, mode, expires:performance.now() + 15000} : null;
  pendingWatch = null;
  const accepted = await submit("start", {mode, direct: !direct.disabled && direct.checked,
    shared: !shared.disabled && shared.checked,
    ...(!tuned.disabled && tuned.checked ? {[mode === "hardware" ? "hardware30" : "hybrid60"]:true} : {})});
  if (accepted && !peer) pendingWatch = intent;
});
byId("controls").addEventListener("change", () => { if (lastStatus) updateRoute(lastStatus); });
const login = byId("one-login");
if (window.location.protocol === "http:" && window.location.port === "3390") {
  const target = new URL("/", window.location.origin);
  target.port = "3389";
  login.href = target.href;
}
byId("recheck").addEventListener("click", refreshSource);
window.addEventListener("focus", () => {
  if (performance.now() - lastSourceCheck > 1000 && (sourcePhase !== "ready" || !active.includes(lastStatus?.state))) refreshSource();
});
byId("suggest").addEventListener("click", () => {
  if (!lastStatus || !statusOnline || commandBusy || !lastStatus.enabled || active.includes(lastStatus.state)
      || lastStatus.lease === "unconfirmed" || blockedInput() || direct.checked) return;
  const mode = matchingMode(lastStatus);
  if (!mode) return;
  byId("controls").elements.mode.value = mode;
  updateRoute(lastStatus);
  if (!tuned.disabled) {
    tuned.checked = true;
    updateRoute(lastStatus);
    watch.focus({preventScroll:true});
    byId("modes-title").scrollIntoView({block:"start"});
  }
});
byId("export").addEventListener("click", exportSummary);
stop.addEventListener("click", () => { pendingWatch = null; submit("stop", {}); });
play.addEventListener("click", () => { pendingWatch = null; connectPlayback(); });
refresh();
refreshSource();

window.addEventListener("pagehide", () => { pendingWatch = null; if (peer) closePlayback(""); });
