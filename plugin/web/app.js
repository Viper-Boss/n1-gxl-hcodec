"use strict";

const byId = (id) => document.getElementById(id);
const connection = byId("connection");
const start = byId("start");
const stop = byId("stop");
const message = byId("message");
const play = byId("play");
const video = byId("video");
const tracks = {"cpu-trend": [], "memory-trend": [], "temperature-trend": [], "encoded-trend": []};
let trendSeconds = 60;
let openTrend = null;
let selectedTime = null;
const chartInfo = {
  "cpu-trend": ["%", 1, 15],
  "temperature-trend": ["°C", 1, 4],
  "memory-trend": ["GiB", 2, .04],
  "encoded-trend": ["fps", 1, 4],
};
const format = (value, unit, digits = 1) =>
  Number.isFinite(value) ? `${value.toFixed(digits)} ${unit}` : "—";

function meterValue(name, number, unit, digits, alert = false) {
  const el = byId(name);
  el.dataset.alert = String(alert);
  if (!Number.isFinite(number)) {
    el.textContent = "—";
    return;
  }
  const suffix = document.createElement("span");
  suffix.textContent = " " + unit;
  el.replaceChildren(number.toFixed(digits), suffix);
}

// Keep only the last 15 minutes of scalar samples in this tab. A long
// gap (sleep, suspended tab, lost connection) must break the line.
function draw(name, sample) {
  const track = tracks[name];
  const now = performance.now();
  if (track.length && now - track.at(-1).time < 900) track.pop();
  track.push({time: now, value: Number.isFinite(sample) ? sample : null});
  while (track.length && now - track[0].time > 900000) track.shift();
  paintTrend(name, now);
}

function paintTrend(name, now = performance.now(), detail = false) {
  if (!detail && name === openTrend) paintTrend(name, now, true);
  const canvas = byId(detail ? "plot" : name);
  const ctx = canvas.getContext("2d");
  if (!ctx || !canvas.clientWidth) return;
  const scale = Math.min(window.devicePixelRatio || 1, 3);
  const w = canvas.clientWidth, h = canvas.clientHeight;
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  ctx.scale(scale, scale);
  const start = now - trendSeconds * 1000;
  const samples = tracks[name].filter(point => point.time >= start);
  const valid = samples.filter(s => s.value !== null);
  const color = getComputedStyle(byId(name)).color;
  const values = valid.map(s => s.value);
  const [unit, digits, minSpan] = chartInfo[name];
  const low = Math.min(...values), high = Math.max(...values);
  const range = Math.max(minSpan, (high - low) * 1.3);
  let focus = null;
  if (detail) {
    const slider = byId("plot-slider");
    slider.disabled = valid.length < 2;
    slider.max = Math.max(0, valid.length - 1);
    const index = selectedTime == null ? valid.length - 1 : valid.findIndex(s => s.time >= selectedTime);
    slider.value = index < 0 ? valid.length - 1 : index;
    focus = valid[slider.valueAsNumber];
    byId("plot-empty").hidden = !!valid.length;
    byId("plot-window").textContent = "近 " + trendSeconds / 60 + " 分钟 · " + valid.length + " 个样本";
    const age = focus && Math.round((now - focus.time) / 1000);
    const label = focus ? (age ? age + " 秒前 · " : "当前 · ") + format(focus.value, unit, digits) : "—";
    byId("plot-value").textContent = label;
    slider.setAttribute("aria-valuetext", label);
    byId("plot-min").textContent = format(low, unit, digits);
    byId("plot-mean").textContent = format(values.reduce((sum, v) => sum + v, 0) / values.length, unit, digits);
    byId("plot-max").textContent = format(high, unit, digits);
  }
  if (!valid.length) return;
  const bottom = Math.max(0, (high + low - range) / 2);
  const left = detail ? 49 : 5;
  const base = h - (detail ? 28 : 6);
  const xOf = time => left + (w - left - 6) * ((time - start) / (trendSeconds * 1000));
  const yOf = value => base - ((value - bottom) / range) * (base - (detail ? 12 : 6));
  if (detail) {
    ctx.fillStyle = getComputedStyle(byId("plot-window")).color;
    ctx.strokeStyle = ctx.fillStyle;
    ctx.font = "12px system-ui";
    ctx.textAlign = "right";
    for (let i = 0; i <= 4; ++i) {
      const level = bottom + range * i / 4;
      const y = yOf(level);
      ctx.fillText(level.toFixed(digits), left - 9, y + 4);
      ctx.globalAlpha = .2;
      ctx.beginPath();
      ctx.moveTo(left, y);
      ctx.lineTo(w - 6, y);
      ctx.stroke();
      ctx.globalAlpha = 1;
    }
    ctx.fillText("现在", w - 4, h - 6);
    ctx.textAlign = "left";
    ctx.fillText(trendSeconds / 60 + " 分钟前", left, h - 6);
  }
  const fill = ctx.createLinearGradient(0, 0, 0, base);
  fill.addColorStop(0, color);
  fill.addColorStop(1, "transparent");
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.8;
  ctx.lineJoin = ctx.lineCap = "round";
  let prev;
  const close = () => {
    if (!prev) return;
    ctx.stroke();
    ctx.lineTo(prev.x, base);
    ctx.lineTo(prev.first, base);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.globalAlpha = .31;
    ctx.fill();
    ctx.globalAlpha = 1;
    prev = null;
  };
  for (const {time, value} of samples) {
    if (value === null || (prev && time - prev.time > 3000)) close();
    if (value === null) continue;
    const x = xOf(time), y = yOf(value);
    if (prev) ctx.lineTo(x, y);
    else { ctx.beginPath(); ctx.moveTo(x, y); }
    prev = {x, y, time, first:prev?.first ?? x};
  }
  const last = focus ? {x:xOf(focus.time), y:yOf(focus.value)} : prev;
  close();
  if (!last || (!focus && now - last.time > 3000)) return;
  if (focus) {
    ctx.setLineDash([3, 4]);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(last.x, 6);
    ctx.lineTo(last.x, base);
    ctx.stroke();
  }
  ctx.fillStyle = color;
  for (const r of [5, 2.6]) {
    ctx.globalAlpha = r === 5 ? .2 : 1;
    ctx.beginPath();
    ctx.arc(last.x, last.y, r, 0, 2 * Math.PI);
    ctx.fill();
  }
}

function repaintTrends() {
  Object.keys(tracks).forEach(name => paintTrend(name));
}

const active = ["starting", "running", "stopping", "recovering"];
const stateLabels = {idle: "待机", starting: "正在连接采集", running: "转码中", stopping: "正在停止", recovering: "等待恢复", error: "转码中断"};
const modeLabels = {software: "CPU 软解", hardware: "硬件解码", hybrid: "混合"};
const faultLabels = {
  vdec_wait: "硬件解码超时", vdec_rejected: "硬件解码拒绝输入", vdec_return: "硬件解码归还失败",
  decoder: "解码失败", direct_input: "直采输入中断", hcodec_wait: "硬件编码超时",
  hcodec_rejected: "硬件编码拒绝输入", encoder: "编码失败", scheduling: "调度权限不足",
  input_pipe: "输入管道中断", webrtc_socket: "播放服务端口失败", device_open: "打开视频设备失败",
  panic: "引擎内部错误", unclassified: "引擎未分类错误", engine_exit: "引擎异常退出",
  engine_signal: "引擎被信号终止", engine_start: "引擎启动失败", stalled: "输出停滞",
  camera_missing: "采集卡断开", camera_ambiguous: "发现多张采集卡", camera_busy: "采集卡被占用",
  device_mismatch: "采集设备不一致", source_stream: "MJPEG 输入中断", source_damaged: "输入持续残缺",
  source_changed: "输入尺寸变化", unsupported_input: "输入格式不支持", input_ended: "MJPEG 输入结束",
  no_signal: "没有输入信号", stream_mode: "串流模式变化", profile_mismatch: "输入与档位不符",
  memory: "连续内存不足", hardware: "未能取得硬件", hardware_busy: "硬件正被使用",
  broker_lost: "硬件服务断开", restore_unconfirmed: "驱动恢复未确认", login: "登录已失效",
  owner_gone: "控制页离线", internal: "控制服务内部错误",
};
let peer = null;
// Reconnect only a picture that this page has already shown.
let wantPlayback = false;
let reconnects = 0;
let reconnectAt = 0;
let connectedAt = 0;
let stalledSamples = 0;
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
const assist = byId("assist");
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
  if (sourcePhase === "login") return "登录后请重新检测。";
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
  panel.parentElement.classList.toggle("brief", !hold && (sourcePhase === "login" ||
    (!issue && !mismatch && mode && !direct.checked && !tuned.checked)));
  login.hidden = !login.hasAttribute("href") || (sourcePhase !== "login" && (!inputInfo || inputInfo.stream_mode === "mjpeg"));
  suggest.hidden = busy || !!issue || !mode || hold || direct.checked || (mode === selected && tuned.checked);
  suggest.disabled = commandBusy || !statusOnline;
  suggest.textContent = "选用 " + recommend;
  panel.textContent = hold ? "上次归还驱动未确认，请检查硬件服务，暂时不能启动。"
    : issue || (mismatch ? "输入已变化。请取消增强或重新选择匹配的档位，避免误用普通档。"
      : direct.checked ? "直连会独占采集卡，请先关闭 OneKVM 预览。"
      : tuned.checked ? "已选 " + recommend + "，启动前检查 MJPEG 4:2:2。"
      : mode ? "MJPEG 已就绪"
      : "输入就绪 · 增强需 1080p30 或 60 MJPEG 4:2:2。");
  start.disabled = watch.disabled = commandBusy || !statusOnline || !status.enabled || busy || hold || !!issue || mismatch;
}

function updateTuned(status, usePreset) {
  const busy = active.includes(status.state);
  const mode = busy ? status.mode : byId("controls").elements.mode.value;
  const hardware = mode === "hardware";
  const supported = hardware ? status.hardware30_enabled : mode === "hybrid" && status.hybrid60_enabled;
  const available = matchingMode(status) === mode;
  const enabled = status.hardware30_active || status.hybrid60_active;
  const exclusive = hardware && direct.checked &&
    (shared.checked || status.fixed_import_seconds > 0 || status.viewer_trial_seconds > 0);
  byId("tuned-row").hidden = !supported;
  byId("tuned-name").textContent = hardware ? "1080p30 硬解增强" : "1080p60 混合增强";
  if (busy) tuned.checked = !!enabled;
  else if (usePreset) tuned.checked = true;
  else if (exclusive || !supported || lastStatus?.hybrid60_active || lastStatus?.hardware30_active ||
           tuned.dataset.mode !== mode) tuned.checked = false;
  // An input change must never turn a manual enhanced start into a legacy start.
  tuned.disabled = busy || exclusive || !supported || (!available && !tuned.checked);
  tuned.dataset.mode = mode;
  const need = hardware ? "29.97 或 30" : "59.94 或 60";
  byId("tuned-note").textContent = exclusive
    ? "限时直采试验不能与增强档同时使用。"
    : !available && !enabled ? "需已登录并使用 1920 × 1080、" + need + " fps 的纯 MJPEG 输入。控制台不会修改 OneKVM。"
    : (hardware ? (assist.checked ? "硬解优先，忙时由 CPU 辅助，按实际帧数分配码率。" : "全硬件编解码，按实际帧数分配码率。")
                : "VDEC 与两路 CPU 共享工作，使用三槽软解缓冲。") +
      (enabled ? "增强驱动使用中，停止后恢复原驱动。" : "仅本次启用，停止后恢复原驱动。");
}

function updateAssist(status) {
  const busy = active.includes(status.state);
  const hardware = (busy ? status.mode : byId("controls").elements.mode.value) === "hardware";
  byId("assist-row").hidden = !(status.assist30_enabled && hardware);
  assist.disabled = busy || !status.assist30_enabled || !hardware || !tuned.checked;
  if (busy) assist.checked = !!status.assist30_active;
  else if (assist.disabled) assist.checked = false;
  byId("assist-caption").textContent = !busy && !tuned.checked ? "需先开启 1080p30 硬解增强"
    : "硬解忙时由一个 CPU 线程接手";
}

function stability(status) {
  const camera = status.camera, engine = status.engine || {}, recovery = status.recovery;
  const busy = active.includes(status.state), last = busy ? null : status.last_run;
  value("camera", !camera ? "—" : camera.present ? "已连接 · " + camera.node.replace("/dev/", "")
    : camera.problem === "camera_ambiguous" ? "发现多张" : "未识别", !!camera && !camera.present);
  value("camera-count", camera ? camera.losses + " / " + camera.returns : "—", camera?.losses > 0);
  const age = busy ? status.frame_age_ms : null;
  value("frame-age", age == null ? "—" : age < 1500 ? "正常" : format(age / 1000, "秒"), age >= 1500);
  const using = busy ? status.assist30_active : last?.assist;
  value("assist-state", !status.assist30_enabled ? "未开放" : !using ? "未启用"
    : !busy ? "上次已启用" : ["未启用", "等待内存", "就绪", "内存不足，仅硬解"][engine.assist] ?? "启动中", engine.assist === 3);
  const run = status.summary || last || {}, frames = run.p_hw + run.p_cpu;
  value("assist-share", frames > 0 ? run.p_hw + " / " + run.p_cpu +
    "（" + (100 * run.p_cpu / frames).toFixed(1) + "%）" : "—");
  const guard = busy ? status.idr_guard : last?.idr_guard;
  value("idr-guard", guard ? [guard.idr_stalls, guard.idr_retries, guard.guarded_idrs].join(" / ") : "未启用",
    guard?.idr_stalls > 0);
  const damaged = busy ? status.damaged_frames : last?.damaged;
  value("damaged", damaged == null ? "—" : damaged + " / " + (engine.oversize ?? 0), damaged > 0);
  value("recoveries", status.auto_recover ? (status.recoveries ?? 0) + " 次" : "已关闭", status.recoveries > 0);
  value("recovery-state", !status.auto_recover ? "自动恢复已关闭" : status.state === "recovering"
    ? recoveryText(recovery) : "自动恢复已开启", status.state === "recovering");
  const faults = status.faults || [];
  byId("fault-detail").hidden = !faults.length;
  const list = byId("fault-list");
  list.replaceChildren(...faults.slice(-8).reverse().map(fault => {
    const item = document.createElement("li");
    const exit = fault.signal ? "信号 " + fault.signal : fault.exit_code != null ? "退出码 " + fault.exit_code : "";
    item.textContent = [new Date(fault.at * 1000).toLocaleString("zh-CN", {hour12:false}),
      (faultLabels[fault.code] || "未知故障") + " (" + fault.code + ")", exit, fault.detail,
      "已运行 " + format(fault.ran_s, "秒"), fault.action === "restart" ? "自动恢复" : "已停止"]
      .filter(Boolean).join(" · ");
    return item;
  }));
}

function recoveryText(recovery) {
  if (!recovery) return "正在恢复";
  const reason = faultLabels[recovery.fault] || recovery.fault;
  return recovery.waiting === "camera" ? "采集卡已断开，重新接入后自动恢复"
    : reason + " · 第 " + recovery.attempt + "/" + recovery.limit + " 次恢复" +
      (recovery.retry_in_s > 0 ? "，" + Math.ceil(recovery.retry_in_s) + " 秒后重启" : "，正在重启");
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
  value("profile", status.assist30_active ? (status.direct_active ? "直采增强 + CPU 辅助" : "硬解增强 + CPU 辅助") : status.hardware30_active ? (status.direct_active ? "直采增强 · 30 fps 目标" : "硬解增强 · 30 fps 目标") : status.hybrid60_active ? "混合增强 · 60 fps 目标" :
    (status.direct_active ? "USB 直采" : "独立按需转码"));
  meterValue("temperature", host.temperature_c, "°C", 1, host.temperature_c >= 70);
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
    value("recap-text", [last.tuned ? ((last.direct ? "直采增强" : last.mode === "hardware" ? "硬解增强" : "混合增强") + (last.assist ? " + CPU 辅助" : "")) : modeLabels[last.mode],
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
// Only preselect controls. The form submit remains the sole start action.
let presetPending = true;
function updateRoute(status) {
  const busy = active.includes(status.state);
  const modes = byId("controls").elements.mode;
  if (busy) presetPending = true;
  const usePreset = presetPending && statusOnline && status.state === "idle" &&
    status.enabled && status.lease !== "unconfirmed" && status.kbps === 3000 &&
    status.direct_enabled && status.assist30_enabled && matchingMode(status) === "hardware" &&
    !status.shared_trial_seconds && !status.fixed_import_seconds && !status.viewer_trial_seconds;
  if (usePreset) {
    presetPending = false;
    modes.value = "hardware";
    shared.checked = false;
    direct.checked = assist.checked = true;
  }
  const hardware = (busy ? status.mode : modes.value) === "hardware";
  byId("direct-row").hidden = !status.direct_enabled;
  direct.disabled = busy || !hardware || !status.direct_enabled;
  if (busy) direct.checked = !!status.direct_active;
  else if (!usePreset && (direct.disabled || lastStatus?.direct_active)) direct.checked = false;
  updateTuned(status, usePreset);
  updateAssist(status);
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
    message.textContent = selected ? "只使用空闲采集卡，停止后释放。"
      : tuned.checked ? "本次使用增强驱动，停止后恢复原驱动。"
      : hardware && inputPoint()?.fps > 30 ? "硬解上限 30 fps，当前输入将抽帧。"
      : "仅在手动启动后取流";
  for (const radio of byId("controls").elements.mode) {
    if (busy) radio.checked = radio.value === status.mode;
    radio.disabled = busy;
  }
  lastStatus = status;
  guide(status);
  studioControls(status);
}

function render(status) {
  const {host, engine, transport, state, mode, source_label: sourceLabel} = status;
  statusOnline = true;
  connection.textContent = "服务在线";
  connection.classList.add("online");
  if (localViewer && localViewer.generation !== status.generation) localViewer = null;
  updateRoute(status);
  diagnostics(status);
  stability(status);
  const proc = status.process || {};
  byId("process-cpu").textContent = format(proc.cpu_percent, "%");
  byId("process-pss").textContent = format(proc.pss_bytes == null ? NaN : proc.pss_bytes / 1048576, "MiB", 2);
  // Idle samples have fewer encoded frames than captured frames.
  byId("reduction").textContent = !(status.direct_active && status.viewer_trial_seconds) && engine.source_mbps > 0
    ? format(100 * (1 - engine.h264_mbps / engine.source_mbps), "%") : "—";
  byId("arrivals").textContent = format(engine.arrival_fps ?? engine.source_fps, "fps");
  byId("run-state").textContent = sourceLabel ?? (stateLabels[state] + (active.includes(state) ? ` · ${modeLabels[mode]}` : ""));
  stop.disabled = commandBusy || !status.enabled || !["running", "starting", "recovering"].includes(state);
  if (!active.includes(state) || state === "stopping") wantPlayback = false;
  if (peer && state !== "running")
    closePlayback(state === "recovering" || state === "starting" ? "转码恢复后自动重新播放" : "独立转码已停止");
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
    "离开控制页约 90 秒后自动停止转码。";
  else if (state === "stopping") message.textContent = "正在释放设备并检查原驱动。";
  else if (state === "recovering") message.textContent = recoveryText(status.recovery) + "。可随时停止。";
  meterValue("cpu", host.cpu_percent, "%", 0);
  meterValue("memory", host.memory_bytes / 1073741824, "GiB", 2);
  byId("memory-total").textContent = host.memory_total_bytes
    ? `总内存 ${format(host.memory_total_bytes / 1073741824, "GiB", 2)}` : "整机已用内存";
  meterValue("encoded", engine.encoded_fps, "fps", 1);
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
  draw("cpu-trend", host.cpu_percent);
  draw("temperature-trend", host.temperature_c);
  draw("memory-trend", host.memory_bytes / 1073741824);
  if (Number.isFinite(engine.encode_errors_per_second)) {
    byId("drops").textContent += ` · 其中编码错误 ${format(engine.encode_errors_per_second, "帧/秒")}`;
  }
  if (Number.isInteger(status.startup_skipped)) {
    byId("drops").textContent += ` · 启动期跳过 ${status.startup_skipped} 帧`;
  }
  draw("encoded-trend", engine.encoded_fps);
  syncPlayer();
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
    if (connection.connectionState === "connected") {
      byId("playback-state").textContent = "WebRTC 已连接";
      wantPlayback = true;
      connectedAt = performance.now();
      stalledSamples = 0;
    }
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

// At most three tries in a row, spaced out. A picture that has held for
// 30 seconds earns new ones. The engine itself recovers on the server.
function resumePlayback(status) {
  const now = performance.now();
  if (peer?.connectionState === "connected" && now - connectedAt > 30000) reconnects = 0;
  if (peer || pendingWatch || !wantPlayback || status.state !== "running" || sourcePhase === "login"
      || reconnects >= 3 || now < reconnectAt) return;
  reconnects++;
  reconnectAt = now + 5000 * reconnects;
  connectPlayback();
}

// Chrome does not count a picture that stops for good as a freeze.
function watchStall(decoded) {
  const encoding = lastStatus?.engine?.encoded_fps > 1;
  stalledSamples = decoded === 0 && encoding && !document.hidden ? stalledSamples + 1 : 0;
  if (stalledSamples < 6) return;
  stalledSamples = 0;
  closePlayback("画面停滞，正在重新连接");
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
      watchStall(rates.decoded);
      if (peer !== connection) return;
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
        if (!peer && sourcePhase !== "login") connectPlayback();
      }
    }
    await refreshPlayback().catch(() => {});
    resumePlayback(status);
  } catch {
    statusOnline = false;
    byId("suggest").disabled = true;
    connection.textContent = "服务断开";
    connection.classList.remove("online");
    start.disabled = watch.disabled = stop.disabled = true;
    if (!peer) play.disabled = true;
    byId("run-state").textContent = "数据已暂停更新";
    if (lastStatus) studioControls(lastStatus);
    else showOffline();
    for (const name of Object.keys(tracks)) draw(name, null);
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
    ...(!tuned.disabled && tuned.checked ? {[mode === "hardware" ? "hardware30" : "hybrid60"]:true} : {}),
    ...(!assist.disabled && assist.checked ? {assist30:true} : {})});
  if (accepted && !peer) {
    pendingWatch = intent;
    if (intent && window.matchMedia("(max-width: 880px)").matches)
      byId("workspace").scrollIntoView({block:"start"});
  }
});
byId("controls").addEventListener("change", () => {
  presetPending = false;
  if (lastStatus) updateRoute(lastStatus);
});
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
  presetPending = false;
  byId("controls").elements.mode.value = mode;
  updateRoute(lastStatus);
  if (!tuned.disabled) {
    tuned.checked = true;
    updateRoute(lastStatus);
    watch.focus({preventScroll:true});
    byId("modes-title").scrollIntoView({block:"nearest"});
  }
});
byId("export").addEventListener("click", exportSummary);
stop.addEventListener("click", () => { pendingWatch = null; wantPlayback = false; submit("stop", {}); });
play.addEventListener("click", () => { pendingWatch = null; wantPlayback = false; reconnects = 0; connectPlayback(); });

// Draw the idle artwork once. No video data is read, copied or overlaid.
function drawSignal() {
  const canvas = byId("signal-art");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = canvas.width = 1600, h = canvas.height = 900;
  const fade = (x, y, rx, ry, color) => {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(rx, ry);
    const glow = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
    glow.addColorStop(0, color);
    glow.addColorStop(1, "transparent");
    ctx.fillStyle = glow;
    ctx.fillRect(-1, -1, 2, 2);
    ctx.restore();
  };
  ctx.fillStyle = "#080a1a";
  ctx.fillRect(0, 0, w, h);
  fade(130, 520, 820, 600, "#4320919e");
  fade(1440, 445, 810, 615, "#132c8799");
  fade(855, 495, 590, 620, "#281963ad");
  for (let y = 2; y < h; y += 36) {
    for (let x = 8; x < w; x += 36) {
      ctx.fillStyle = "rgba(191,188,255," + (.12 * Math.sin(y * Math.PI / h)) + ")";
      ctx.fillRect(x, y, 2, 2);
    }
  }
  let seed = 781;
  function random() {
    seed = (1664525 * seed + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  ctx.globalCompositeOperation = "lighter";
  for (let i = 0; i < 460; i++) {
    const x = random() * w, y = random() * h, r = .5 + random() ** 4 * 2;
    ctx.fillStyle = "rgba(166,168,255," + (.12 + random() ** 2 * .62) + ")";
    ctx.beginPath();
    ctx.arc(x, y, r, 0, 2 * Math.PI);
    ctx.fill();
    if (r > 2.1) fade(x, y, 10, 10, "#8e82ff70");
  }
  const light = ctx.createLinearGradient(0, 0, w, 0);
  ["#8348ff","#a358ff","#795aff","#543eff","#3c60ff","#368bff","#3ab3ff"].forEach(
    (color, index) => light.addColorStop(index / 6, color));
  // A fan of cubic splines, with a second soft edge and sparse filaments.
  function ribbon(a, b, count, alpha) {
    for (let i = 0; i <= count; i++) {
      const u = i / count;
      const p = a.map((v, j) => v + (b[j] - v) * u);
      ctx.beginPath();
      ctx.moveTo(-10, p[0]);
      for (let j = 1; j < p.length; j += 6) ctx.bezierCurveTo(...p.slice(j, j + 6));
      ctx.strokeStyle = light;
      ctx.globalAlpha = alpha * (.23 + .55 * (1 - u) ** 2 + .12 * Math.cos(u * 14) + random() * .12);
      ctx.lineWidth = i % 5 ? 1.15 : 1.9;
      ctx.stroke();
      if (i % 5 === 0) {
        ctx.globalAlpha *= .07;
        ctx.lineWidth = 26;
        ctx.stroke();
      }
    }
  }
  fade(130, 470, 475, 208, "#6a24df66");
  fade(1275, 490, 430, 215, "#184cff43");
  ribbon([235, 280,330, 505,875, 895,654, 1150,504, 1310,187, 1610,331],
    [742, 490,810, 640,312, 999,567, 1150,690, 1530,657, 1610,545], 57, .20);
  ribbon([346, 332,692, 483,417, 805,643, 1144,886, 1280,248, 1610,349],
    [840, 281,777, 432,732, 821,656, 1228,591, 1280,822, 1610,733], 53, .36);
  ribbon([440, 353,261, 478,724, 826,674, 1130,630, 1263,305, 1610,535],
    [645, 426,194, 484,884, 837,726, 1189,569, 1320,829, 1610,194], 69, .54);
  ribbon([499, 285,262, 593,812, 868,701, 1120,605, 1330,403, 1610,471],
    [256, 207,324, 502,763, 876,701, 1190,661, 1272,294, 1610,537], 25, .36);
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = "source-over";
  fade(790, 433, 360, 300, "#100d2c8f");
}

function studioControls(status) {
  const busy = active.includes(status.state);
  const running = status.state === "running";
  const before = document.body.dataset.state;
  document.body.dataset.state = statusOnline ? status.state : "offline";
  byId("input-name").textContent = direct.checked ? "USB 直采" : "OneKVM";
  byId("input-info").title = "查看输入信号";
  byId("viewer").hidden = byId("receiver").hidden = !running && !peer;
  byId("live-bitrate").textContent = Number.isFinite(status.engine?.h264_mbps)
    ? "H.264 · " + format(status.engine.h264_mbps, "Mbps", 2) : "";
  const hw = tuned.dataset.mode === "hardware";
  byId("tuned-caption").textContent = direct.checked && tuned.checked ? "直采增强 · 1080p30 · 目标 3 Mbps"
    : !tuned.checked && tuned.disabled && !busy ? "需要 " + (hw ? "1080p30" : "1080p60") + " 纯 MJPEG 输入"
    : hw ? (assist.checked ? "硬解优先，忙时由 CPU 辅助" : "全硬件编解码，按实际帧数分配码率") : "VDEC 搭配两路 CPU，共享三槽缓冲";
  byId("direct-caption").textContent = direct.checked ? "请先关闭 OneKVM 预览，停止后释放设备"
    : hw ? "绕过 OneKVM 取流，独占采集卡" : "仅支持 1080p30 硬件解码";
  watch.hidden = start.hidden = busy;
  stop.hidden = !busy;
  const note = byId("playback-state");
  if (!peer && (before !== status.state || !statusOnline)) {
    note.textContent = !statusOnline ? "服务已断开" : ({
      idle: "等待转码", starting: "正在启动转码…", running: "点击连接播放",
      recovering: "等待自动恢复", stopping: "正在停止转码…", error: "转码已中断",
    }[status.state] || "等待转码");
  }
  byId("enhanced").title = byId("tuned-note").textContent;
  direct.title = byId("direct-note").textContent;
  if (!statusOnline) showOffline();
  syncPlayer();
}

// The last measurements are useful while diagnosing a disconnect, but are
// stale until a successful poll. Never offer the previous recommendation.
function showOffline() {
  document.body.dataset.state = "offline";
  const guide = byId("source-guide");
  guide.parentElement.hidden = false;
  guide.classList.add("warn");
  guide.parentElement.classList.remove("brief");
  guide.textContent = lastStatus ? "正在重连，保留断开前的读数。" : "暂时无法连接控制台，正在自动重试。";
  byId("suggest").hidden = byId("one-login").hidden = true;
  if (!peer) byId("playback-state").textContent = "服务已断开";
  byId("live-bitrate").textContent = "";
  if (!lastStatus) syncPlayer();
}

function syncPlayer() {
  const running = lastStatus?.state === "running";
  play.disabled = !peer && (!running || !statusOnline || sourcePhase === "login");
  const action = byId("preview-action");
  const label = running ? "连接播放" : "启动并播放";
  action.disabled = !statusOnline || commandBusy || !!peer || (running ? play.disabled : watch.disabled);
  action.title = running || !watch.disabled ? label : byId("source-guide").textContent;
  action.setAttribute("aria-label", label);
  byId("player-status").textContent = peer ? byId("playback-state").textContent : "WebRTC 未连接";
}

function initStudio() {
  const root = document.documentElement;
  const theme = byId("theme");
  function applyTheme(mode) {
    root.dataset.theme = mode;
    const label = mode === "dark" ? "切换浅色主题" : "切换深色主题";
    theme.title = label;
    theme.setAttribute("aria-label", label);
    document.querySelector('meta[name="theme-color"]').content = mode === "dark" ? "#0c0d13" : "#f3f4fa";
    repaintTrends();
  }
  let initial;
  try { initial = localStorage.getItem("n1-studio-theme"); } catch { /* private browsing */ }
  applyTheme(initial === "light" ? "light" : "dark");
  theme.addEventListener("click", () => {
    applyTheme(root.dataset.theme === "dark" ? "light" : "dark");
    try { localStorage.setItem("n1-studio-theme", root.dataset.theme); } catch { /* session only */ }
  });
  for (const [trigger, id] of [["help", "help-dialog"], ["input-info", "input-dialog"]]) {
    const dialog = byId(id);
    byId(trigger).addEventListener("click", () => dialog.showModal());
    dialog.querySelector("button").addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", event => {
      if (event.target !== dialog) return;
      const r = dialog.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right ||
          event.clientY < r.top || event.clientY > r.bottom) dialog.close();
    });
  }
  const plot = byId("trend-dialog");
  for (const trigger of document.querySelectorAll("[data-plot]")) {
    trigger.addEventListener("click", () => {
      openTrend = trigger.dataset.plot;
      selectedTime = null;
      byId("plot-name").textContent = trigger.textContent.trim();
      plot.dataset.metric = openTrend;
      plot.showModal();
      paintTrend(openTrend);
    });
  }
  plot.querySelector("button").addEventListener("click", () => plot.close());
  plot.addEventListener("close", () => { openTrend = null; });
  byId("plot-slider").addEventListener("input", event => {
    if (!openTrend) return;
    const now = performance.now();
    const samples = tracks[openTrend].filter(s => s.time >= now - trendSeconds * 1000 && s.value !== null);
    const index = event.currentTarget.valueAsNumber;
    selectedTime = index >= samples.length - 1 ? null : samples[index]?.time;
    paintTrend(openTrend, now, true);
  });
  const intervals = document.querySelectorAll("[data-seconds]");
  for (const button of intervals) {
    button.addEventListener("click", () => {
      trendSeconds = Number(button.dataset.seconds);
      for (const item of intervals) item.setAttribute("aria-pressed", String(item === button));
      repaintTrends();
    });
  }
  const links = [...document.querySelectorAll("nav a")];
  const sections = links.map(link => byId(link.hash.slice(1)));
  let current = 0;
  function highlight() {
    const offset = document.querySelector(".top").offsetHeight + 42;
    let active = 0;
    sections.forEach((section, i) => { if (section.getBoundingClientRect().top <= offset) active = i; });
    if (innerHeight + scrollY >= root.scrollHeight - 2 && scrollY > 0) active = sections.length - 1;
    if (current === active) return;
    links[current].removeAttribute("aria-current");
    links[active].setAttribute("aria-current", "location");
    current = active;
  }
  window.addEventListener("scroll", highlight, {passive:true});
  window.addEventListener("resize", () => { highlight(); repaintTrends(); });
  highlight();

  const stage = byId("viewport"), full = byId("fullscreen");
  function expanded(fallback) {
    stage.classList.toggle("expanded", fallback);
    const large = fallback || document.fullscreenElement === stage;
    const label = large ? "退出全屏" : "全屏预览";
    full.title = label;
    full.setAttribute("aria-label", label);
  }
  document.addEventListener("fullscreenchange", () => expanded(false));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && stage.classList.contains("expanded")) expanded(false);
  });
  full.addEventListener("click", async () => {
    if (stage.classList.contains("expanded")) return expanded(false);
    if (document.fullscreenElement === stage) return document.exitFullscreen();
    try { await stage.requestFullscreen(); }
    catch { expanded(true); } // Embedded and mobile browsers can deny native fullscreen.
  });
  let fade;
  function showOverlay() {
    stage.classList.add("controls-visible");
    clearTimeout(fade);
    fade = setTimeout(() => stage.classList.remove("controls-visible"), 2200);
  }
  stage.addEventListener("pointermove", showOverlay, {passive:true});
  stage.addEventListener("pointerdown", showOverlay, {passive:true});
  byId("preview-action").addEventListener("click", () => {
    if (!statusOnline || peer || commandBusy) return;
    if (lastStatus?.state === "running") play.click();
    else if (!watch.disabled) watch.click();
  });
  new MutationObserver(syncPlayer).observe(byId("playback-state"), {childList:true});
  new MutationObserver(syncPlayer).observe(video, {attributes:true, attributeFilter:["hidden"]});
  new MutationObserver(syncPlayer).observe(watch, {attributes:true, attributeFilter:["disabled"]});
  drawSignal();
}

initStudio();
refresh();
refreshSource();

window.addEventListener("pagehide", () => { pendingWatch = null; if (peer) closePlayback(""); });
