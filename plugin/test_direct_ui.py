"""Render the local UI against a mock API in a disposable Chrome profile."""
from pathlib import Path
import os, sys, subprocess, tempfile, shutil

stub = """
const fixture = {state:'idle', generation:0,hardware30_enabled:true,hybrid60_enabled:true, enabled:true, direct_enabled:true, direct_active:false,
  engine:{},host:{},process:{},transport:{},capture:{width:1920,height:1080,fps:60}};
const requests = [];
const posts = [];
const input = {configured:{format:'MJPEG',width:1920,height:1080,fps:30},input:{},stream_mode:'mjpeg'};
let authCode = 200;
let statusCode = 503;
// Drive the actual retry callbacks deterministically. Keep browser timeouts and
// the independent input refresh untouched.
let nextPoll;
const schedule = window.setTimeout.bind(window);
window.setTimeout = (callback, ...args) => {
  if(typeof refresh === "function" && callback === refresh) {
    nextPoll = callback;
    return 0;
  }
  return schedule(callback, ...args);
};
window.fetch = async (url,opts) => {
  if(opts?.method==='POST') posts.push(url);
  if(url==='/api/status' && statusCode!==200) return {ok:false,status:statusCode};
  if(url==='/api/source' && authCode!==200) return {ok:false,status:authCode,json:async()=>({message:"登录"})};
  if(url==='/api/start') requests.push(JSON.parse(opts.body));
  const value = url==='/api/status' ? fixture :
    url==='/api/source' ? input : {message:'本地演示 · 仅验证界面，未连接采集卡'};
  return {ok:true,json:async()=>value};
};
"""
checks = """
window.addEventListener('load', async () => {
  let step = 0;
  const check = (ok) => {
    document.body.dataset.step = ++step;
    if (!ok && window!==parent) parent.postMessage(step,"*");
    if (!ok) throw Error("fixture check failed at " + step)
  };
  const done = () => new Promise(resolve => setTimeout(resolve,0));
  const card = byId('direct');
  const share = byId("shared");
  const modes = byId('controls').elements.mode;
  const preview = byId("preview-action");
  const fits = () => document.documentElement.scrollWidth <= innerWidth;
  const visible = id => byId(id).getClientRects().length > 0;
  const blocked = () => {
    const count = posts.length;
    check(preview.disabled && watch.disabled && start.disabled);
    preview.click();
    check(!commandBusy && !pendingWatch && posts.length === count);
  };
  const poll = async code => {
    statusCode = code;
    const retry = nextPoll;
    nextPoll = null;
    check(typeof retry === "function");
    await retry();
  };
  // Offline at first load, then a disconnect after a successful status poll.
  check(document.body.dataset.state === "offline" && visible("source-guide") && !visible("suggest"));
  blocked();
  await poll(200);
  check(!preview.disabled && visible("suggest"));
  await poll(503);
  await refreshSource(); // A successful input lookup cannot unblock stale status.
  check(document.body.dataset.state === "offline" && !visible("suggest") && stop.disabled && play.disabled);
  blocked();
  await poll(200);
  check(document.body.dataset.state === "idle" && !watch.disabled && visible("suggest"));
  // A supported 30 fps input is preselected only once, including after login.
  const ready = {...fixture, kbps:3000, assist30_enabled:true, lease:"restored"};
  authCode = 401;
  await refreshSource();
  render(ready);
  blocked();
  check(!card.checked && !tuned.checked && !assist.checked);
  authCode = 200;
  input.configured.fps = 60;
  await refreshSource();
  check(!card.checked && !tuned.checked && !assist.checked);
  input.configured.fps = 30;
  await refreshSource();
  check(modes.value === "hardware" && card.checked && tuned.checked && assist.checked);
  check(!watch.disabled && !share.checked && posts.length === 0 && fits());
  watch.click();
  await done();
  const defaults = requests.pop();
  check(posts.pop() === "/api/start" && defaults.mode === "hardware" && defaults.direct &&
        defaults.hardware30 && defaults.assist30 && !defaults.shared && !defaults.hybrid60);
  pendingWatch = null;
  const playing = {...ready,state:"running",mode:"hardware",direct_active:true,
                   hardware30_active:true,assist30_active:true};
  render(playing);
  check(card.disabled && tuned.disabled && assist.disabled && watch.disabled);
  render(ready);
  check(card.checked && tuned.checked && assist.checked && !watch.disabled);
  assist.click();
  card.click();
  tuned.click();
  render(ready);
  await refreshSource();
  check(!card.checked && !tuned.checked && !assist.checked && posts.length === 0);
  render(fixture);
  // Display preferences and inspection must never submit a hardware command.
  check(fits() && !preview.disabled && visible("preview-action") && !visible("stop"));
  const root = document.documentElement;
  const theme = root.dataset.theme;
  const background = () => getComputedStyle(document.body).backgroundColor;
  const previous = background();
  byId("theme").click();
  check(root.dataset.theme !== theme && background() !== previous && fits());
  byId("theme").click();
  check(root.dataset.theme === theme && background() === previous);
  for (const seconds of [300,900,60]) {
    const button = document.querySelector('[data-seconds="' + seconds + '"]');
    button.click();
    check(trendSeconds === seconds && button.getAttribute("aria-pressed") === "true");
    check(document.querySelectorAll('[data-seconds][aria-pressed="true"]').length === 1);
  }
  const chart = byId("trend-dialog");
  const inspect = name => document.querySelector('[data-plot="' + name + '-trend"]').click();
  inspect("encoded");
  check(chart.open && visible("plot-empty") && byId("plot-slider").disabled && fits());
  chart.close();
  const now = performance.now();
  tracks["cpu-trend"] = [{time:now-63000,value:99}, {time:now-5000,value:20},
                         {time:now-2000,value:null}, {time:now-100,value:40}];
  inspect("cpu");
  check(chart.open && !visible("plot-empty") && !byId("plot-slider").disabled && fits());
  check(byId("plot-min").textContent==="20.0 %" && byId("plot-max").textContent==="40.0 %");
  check(byId("plot-mean").textContent==="30.0 %");
  byId("plot-slider").value = 0;
  byId("plot-slider").dispatchEvent(new Event("input"));
  check(byId("plot-value").textContent.includes("20.0 %"));
  chart.close();
  for (const id of ["help", "input-info"]) {
    byId(id).click();
    const dialog = document.querySelector("dialog[open]");
    check(dialog && dialog.scrollWidth <= dialog.clientWidth && fits());
    if (id === "input-info") check(dialog.contains(byId("configured")) && byId("configured").textContent.includes("30 fps"));
    dialog.querySelector("button").click();
    check(!dialog.open);
  }
  // Exercise the mobile fallback without asking the browser to enter native fullscreen.
  const stage = byId("viewport");
  stage.requestFullscreen = async () => { throw Error("blocked in test"); };
  byId("fullscreen").click();
  await done();
  check(stage.clientWidth === innerWidth && stage.clientHeight === innerHeight);
  document.dispatchEvent(new KeyboardEvent("keydown", {key:"Escape"}));
  check(stage.clientWidth < innerWidth && fits() && posts.length === 0);
  render({...fixture,lease:"unconfirmed"});
  blocked();
  render({...fixture,enabled:false});
  blocked();
  render(fixture);
  check(!card.disabled && !card.checked && !byId("direct-row").hidden);
  check(!byId("watch").disabled && !tuned.checked && !tuned.disabled && !byId("tuned-row").hidden);
  check(!byId("suggest").hidden && byId("suggest").textContent.includes("1080p30"));
  byId("suggest").click();
  check(tuned.checked && modes.value==="hardware" && !byId("watch").disabled && requests.length===0);
  input.configured.fps=59.94;
  await refreshSource();
  check(tuned.checked && !tuned.disabled && byId("watch").disabled && byId("source-guide").textContent.includes("变化"));
  blocked();
  byId("watch").click();
  check(!commandBusy && requests.length===0);
  byId("suggest").click();
  check(modes.value==="hybrid" && tuned.checked && !byId("watch").disabled && requests.length===0);
  authCode=401;
  await refreshSource();
  check(!byId("recheck").disabled && byId("watch").disabled && byId("start").disabled);
  check(tuned.checked && byId("suggest").hidden && byId("source-note").textContent.includes("未登录"));
  blocked();
  authCode=503;
  await refreshSource();
  check(byId("start").disabled && byId("source-guide").textContent.includes("重新检测"));
  authCode=200;
  input.input={state:"no_signal"};
  await refreshSource();
  check(byId("start").disabled && byId("source-guide").textContent.includes("没有信号"));
  blocked();
  input.input={state:"locked",width:1920,height:1080,format:"MJPEG",fps:null};
  input.stream_mode="h264";
  await refreshSource();
  check(byId("start").disabled && byId("source-guide").textContent.includes("纯 MJPEG"));
  blocked();
  input.stream_mode="mjpeg";
  input.switching=true;
  await refreshSource();
  check(byId("start").disabled && byId("suggest").hidden);
  input.switching=false;
  byId("recheck").click();
  await done();
  check(!byId("watch").disabled && byId("capture").textContent.endsWith("60 fps"));
  input.input={};
  input.configured.fps=29.97;
  await refreshSource();
  check(byId("watch").disabled && !byId("suggest").hidden && requests.length===0);
  byId("suggest").click();
  check(modes.value==="hardware" && tuned.checked && !byId("watch").disabled);
  tuned.click();
  input.configured.fps=30;
  await refreshSource();
  check(!tuned.checked && !byId("start").disabled && requests.length===0);
  tuned.click();
  check(tuned.checked);
  card.click();
  check(!tuned.disabled && tuned.checked);
  fixture.assist30_enabled = true;
  render(fixture);
  byId("assist").click();
  byId("start").click();
  await done();
  const combined = requests.pop();
  check(posts.pop() === '/api/start');
  check(combined.direct && combined.hardware30 && combined.assist30 && !combined.shared);
  fixture.assist30_enabled = false;
  check(card.checked && byId("capture").textContent.endsWith("30 fps"));
  check(byId("shared-row").hidden && share.disabled);
  check(byId("fixed-trial").hidden);
  fixture.fixed_import_seconds = 45;
  fixture.shared_trial_seconds = 30;
  render(fixture);
  check(tuned.disabled && !tuned.checked);
  check(!byId("shared-row").hidden && !share.disabled && !share.checked);
  share.click();
  check(share.checked);
  check(byId("fixed-trial").textContent.includes("30 秒"));
  modes[2].click();
  check(byId("fixed-trial").hidden);
  check(!share.checked && share.disabled && byId("shared-row").hidden);
  check(!card.checked && card.disabled);
  modes[1].click();
  check(!card.disabled && !card.checked);
  card.click();
  check(byId("fixed-trial").textContent.includes("45 秒"));
  share.click();
  byId('start').click();
  check(commandBusy && byId("watch").disabled);
  await done();
  check(!commandBusy && !pendingWatch);
  check(requests.length===1 && requests[0].shared===true && requests[0].direct===true && requests[0].mode==='hardware');
  const running = {...fixture,state:'running',mode:'hardware',direct_active:true,shared_active:true,
    hcodec_imports:{hcodec_indices:4,binds:4,changes:0,reuses:26,qbuf_ns:6000000},
    jpeg_input:{jpeg_shared:true,jpeg_copied:0,jpeg_submitted:1048576,jpeg_returns:30,jpeg_gaps:0},
    active_capture:{width:1920,height:1080,fps:30},process:{cpu_percent:12.5,pss_bytes:15728640},
    engine:{source_mbps:50,h264_mbps:2.5}};
  render({...running,state:"starting"});
  check(preview.disabled && !visible("watch") && !visible("start") && visible("stop") && !stop.disabled);
  render(running);
  check(fits() && visible("stop") && visible("play") && !play.disabled && !preview.disabled);
  check(!visible("start") && !visible("watch") && Array.from(modes).every(radio=>radio.disabled));
  authCode = 401;
  await refreshSource();
  check(preview.disabled && play.disabled && visible("stop"));
  preview.click();
  play.click();
  check(posts.join()==="/api/start");
  authCode = 200;
  await refreshSource();
  check(!preview.disabled && !play.disabled);
  check(share.disabled && share.checked && !byId("jpeg-input").hidden);
  check(byId("jpeg-input").textContent.includes("0.00 MiB"));
  check(byId("jpeg-input").textContent.includes("0.200 ms"));
  check(byId("jpeg-input").children.length===8);
  check(byId("jpeg-input").children[6].querySelector("strong").textContent==="26");
  check(card.disabled && card.checked && byId("stop").disabled===false);
  check(byId("process-cpu").textContent.includes('12.5') && byId("process-pss").textContent.includes('15.00'));
  check(byId("reduction").textContent.includes('95.0'));
  const gated = {...running, viewer_trial_seconds:20,
    viewer_stats:{viewer_connected:false, idle_omitted:25, idle_bytes:1048576}};
  render(gated);
  check(byId("fixed-trial").textContent.includes("20 秒"));
  const detail = byId("fixed-trial");
  check(detail.textContent.includes("25 帧") && detail.textContent.includes("1.00 MiB"));
  check(byId("reduction").textContent==="—");
  gated.viewer_stats.viewer_connected = true;
  render(gated);
  check(message.textContent.includes("全速转码"));
  const detailRun = {p95_upper_us:15100,p99_upper_us:15760,p_max_us:17991,held:3,resumed:2,
    max_hold_us:1000,p_worst_window:{qbuf_us:125,poll_us:17000,capture_dq_us:16,slow_cpu:true}};
  render({...running,summary:detailRun});
  check(!byId("slow-detail").hidden && byId("run-poll").textContent.includes("17.000"));
  check(byId("slow-note").textContent.includes("CPU") && !byId("hold-note").hidden);
  byId("stop").click();
  byId("stop").click();
  await done();
  check(posts.join() === "/api/start,/api/stop" && !pendingWatch);
  render({...running,state:"stopping"});
  check(preview.disabled && stop.disabled && !visible("watch") && !visible("start"));
  render({...fixture,last_run:detailRun});
  check(!visible("stop") && !visible("play") && visible("watch") && !preview.disabled);
  check(byId("slow-note").textContent.includes("上次"));
  check(byId("run-p95").textContent.includes("15.10"));
  render(fixture);
  check(!card.checked && !card.disabled);
  check(!share.checked && byId("shared-row").hidden && byId("jpeg-input").hidden);
  tuned.click();
  byId("watch").click();
  await done();
  check(requests.length===2 && requests[1].hardware30 && requests[1].mode==="hardware" && !requests[1].direct);
  check(pendingWatch.generation===1);
  window.dispatchEvent(new Event("pagehide"));
  check(!pendingWatch);
  render(fixture);
  // CPU assist stays hidden until the operator offers it, and is never implied.
  const assisted = byId("assist");
  check(!visible("assist-row"));
  fixture.assist30_enabled = true;
  fixture.auto_recover = true;
  modes[1].click();
  render(fixture);
  check(tuned.checked);
  tuned.click();
  check(visible("assist-row") && assisted.disabled && !assisted.checked);
  tuned.click();
  check(!assisted.disabled && !assisted.checked);
  assisted.click();
  check(assisted.checked && fits());
  start.click();
  await done();
  check(requests.length===3 && requests[2].assist30===true && requests[2].hardware30===true);
  requests.pop();
  tuned.click();
  check(assisted.disabled && !assisted.checked);
  const assistRun = {...fixture,state:"running",mode:"hardware",generation:1,hardware30_active:true,assist30_active:true,
    camera:{present:true,node:"/dev/video5",losses:1,returns:1},frame_age_ms:20,recoveries:1,damaged_frames:2,
    idr_guard:{idr_stalls:1,idr_retries:1,guarded_idrs:3},summary:{p_hw:900,p_cpu:100},
    engine:{assist:2,oversize:4,encoded_fps:30},faults:[{at:1,code:"vdec_wait",exit_code:1,ran_s:12.3,
      detail:"<b>completion timed out</b>",action:"restart"}]};
  render(assistRun);
  check(assisted.disabled && assisted.checked && byId("camera").textContent.includes("video5"));
  check(byId("assist-state").textContent==="就绪" && byId("assist-share").textContent.includes("10.0%"));
  check(byId("idr-guard").textContent==="1 / 1 / 3" && byId("damaged").textContent==="2 / 4");
  check(byId("fault-list").children.length===1 && byId("fault-list").textContent.includes("硬件解码超时"));
  check(!byId("fault-list").querySelector("b") && fits());
  // A watched picture reconnects after a recovery, at most three times in a row.
  let calls = 0;
  const realConnect = connectPlayback;
  window.connectPlayback = connectPlayback = () => { calls++; };
  wantPlayback = true;
  render({...assistRun,state:"recovering",lease:"restored",camera:{present:false,losses:2,returns:1},
    recovery:{attempt:1,limit:5,waiting:"camera",fault:"camera_missing",retry_in_s:0}});
  check(visible("stop") && !stop.disabled && !visible("start") && message.textContent.includes("重新接入"));
  check(wantPlayback && byId("camera").dataset.alert==="true");
  resumePlayback(lastStatus);
  check(calls===0);
  render({...assistRun,generation:2});
  for (let i=0;i<9;i++) { reconnectAt = 0; resumePlayback(lastStatus); }
  check(calls===3);
  reconnects = 0;
  render({...fixture,state:"stopping"});
  reconnectAt = 0;
  render({...assistRun,generation:3});
  resumePlayback(lastStatus);
  check(calls===3 && !wantPlayback);
  window.connectPlayback = connectPlayback = realConnect;
  render(fixture);
  modes[0].click();
  check(!visible("assist-row"));
  check(fits() && !tuned.checked && !preview.disabled);
  preview.click();
  preview.click();
  await done();
  check(requests.length === 3 && requests[2].mode === "software" && !requests[2].direct);
  check(pendingWatch?.mode === "software" && pendingWatch.generation === 1);
  window.dispatchEvent(new Event("pagehide"));
  modes[1].click();
  render({...fixture,direct_enabled:false});
  check(byId('direct-row').hidden);
  render(fixture);
  card.click();
  share.click();
  gated.viewer_stats.viewer_connected = false;
  Object.assign(fixture, gated);
  render(fixture);
  byId("connection").textContent="模拟数据 · 未连接设备";
  check(fits());
  document.body.dataset.passed = "yes";
  if (window!==parent) parent.postMessage("ok-" + innerWidth,"*");
});
"""
if __name__ == "__main__":
    chrome = sys.argv[1] if len(sys.argv)>1 else 'C:/Program Files/Google/Chrome/Application/chrome.exe'
    with tempfile.TemporaryDirectory(prefix="n1-direct-ui-") as tmp:
        d = Path(tmp)
        for name in ["style.css", "app.js"]:
            shutil.copyfile(Path("web")/name, d/name)
        html = Path("web/index.html").read_text("utf8").replace('"/style.css"', '"style.css"')
        html = html.replace('<script defer src="/app.js"></script>',
             '<script>'+stub+'</script><script defer src="app.js"></script><script>'+checks+'</script>')
        (d/"index.html").write_text(html,encoding='utf8')
        # Chromium enforces a minimum top-level size. Use exact-width mobile frames.
        for width,height in [(1400,1080),(768,1024),(390,1700),(320,720)]:
            page = d/"index.html"
            if width < 500:
                page = d/"mobile.html"
                page.write_text("""<!doctype html><style>body{margin:0}iframe{border:0}</style>
                <script>addEventListener("message",e=>{if(e.data==="ok-%d")document.body.dataset.passed="yes";else if(Number.isInteger(e.data))document.body.dataset.step=e.data})</script>
                <iframe src="index.html" width="%d" height="%d"></iframe>""" % (width,width,height), encoding="utf8")
            cmd=[chrome,'--headless=new','--user-data-dir='+str(d/'profile'),'--no-first-run',
                 '--disable-extensions','--disable-sync','--disable-background-networking',
                 '--no-default-browser-check',f'--window-size={width},{height}','--force-device-scale-factor=1',
                 '--hide-scrollbars','--virtual-time-budget=500','--dump-dom','--screenshot='+str(Path(f"ui-{width}.png").resolve()),
                 page.as_uri()]
            if hasattr(os, "geteuid") and os.geteuid() == 0:
                cmd.insert(1, "--no-sandbox")  # Containers. The page is local and trusted.
            r=subprocess.run(cmd,capture_output=True,timeout=25,check=True)
            if b'data-passed="yes"' not in r.stdout:
                import re
                raise RuntimeError(f"UI assertions failed at {width} {re.findall(b'data-step=.([0-9]+)',r.stdout)}")
            print("UI checks passed",width,height)
