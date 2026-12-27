"""Render the local UI against a mock API in a disposable Chrome profile."""
from pathlib import Path
import sys, subprocess, tempfile, shutil

stub = """
const fixture = {state:'idle', generation:0,hardware30_enabled:true,hybrid60_enabled:true, enabled:true, direct_enabled:true, direct_active:false,
  engine:{},host:{},process:{},transport:{},capture:{width:1920,height:1080,fps:60}};
const requests = [];
const input = {configured:{format:'MJPEG',width:1920,height:1080,fps:30},input:{},stream_mode:'mjpeg'};
let authCode = 200;
window.fetch = async (url,opts) => {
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
  check(!card.disabled && !card.checked && !byId("direct-row").hidden);
  check(!byId("watch").disabled && !tuned.checked && !tuned.disabled && !byId("tuned-row").hidden);
  check(!byId("suggest").hidden && byId("suggest").textContent.includes("1080p30"));
  byId("suggest").click();
  check(tuned.checked && modes.value==="hardware" && !byId("watch").disabled && requests.length===0);
  input.configured.fps=59.94;
  await refreshSource();
  check(tuned.checked && !tuned.disabled && byId("watch").disabled && byId("source-guide").textContent.includes("变化"));
  byId("watch").click();
  check(!commandBusy && requests.length===0);
  byId("suggest").click();
  check(modes.value==="hybrid" && tuned.checked && !byId("watch").disabled && requests.length===0);
  authCode=401;
  await refreshSource();
  check(!byId("recheck").disabled && byId("watch").disabled && byId("start").disabled);
  check(tuned.checked && byId("suggest").hidden && byId("source-note").textContent.includes("未登录"));
  authCode=503;
  await refreshSource();
  check(byId("start").disabled && byId("source-guide").textContent.includes("重新检测"));
  authCode=200;
  input.input={state:"no_signal"};
  await refreshSource();
  check(byId("start").disabled && byId("source-guide").textContent.includes("没有信号"));
  input.input={state:"locked",width:1920,height:1080,format:"MJPEG",fps:null};
  input.stream_mode="h264";
  await refreshSource();
  check(byId("start").disabled && byId("source-guide").textContent.includes("纯 MJPEG"));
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
  check(tuned.disabled && !tuned.checked);
  check(card.checked && byId("capture").textContent.endsWith("30 fps"));
  check(byId("shared-row").hidden && share.disabled);
  check(byId("fixed-trial").hidden);
  fixture.fixed_import_seconds = 45;
  fixture.shared_trial_seconds = 30;
  render(fixture);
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
  render(running);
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
  render({...fixture,last_run:detailRun});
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
  render({...fixture,direct_enabled:false});
  check(byId('direct-row').hidden);
  render(fixture);
  card.click();
  share.click();
  gated.viewer_stats.viewer_connected = false;
  Object.assign(fixture, gated);
  render(fixture);
  byId("connection").textContent="模拟数据 · 未连接设备";
  check(document.documentElement.scrollWidth<=window.innerWidth);
  document.body.dataset.passed = "yes";
  if (window!==parent && innerWidth===390) parent.postMessage("ok","*");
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
        # Chromium enforces a minimum top-level window size. Use an actual 390px viewport.
        (d/"mobile.html").write_text("""<!doctype html><style>body{margin:0}iframe{border:0}</style>
        <script>addEventListener("message",e=>{if(e.data==="ok")document.body.dataset.passed="yes";else if(Number.isInteger(e.data))document.body.dataset.step=e.data})</script>
        <iframe src="index.html" width="390" height="1700"></iframe>""", encoding="utf8")
        for width,height in [(1400,1080),(390,1700)]:
            cmd=[chrome,'--headless=new','--user-data-dir='+str(d/'profile'),'--no-first-run',
                 '--disable-extensions','--disable-sync','--disable-background-networking',
                 '--no-default-browser-check',f'--window-size={width},{height}','--force-device-scale-factor=1',
                 '--hide-scrollbars','--virtual-time-budget=500','--dump-dom','--screenshot='+str(Path(f"ui-{width}.png").resolve()),
                 (d/('index.html' if width>390 else 'mobile.html')).as_uri()]
            r=subprocess.run(cmd,capture_output=True,timeout=25,check=True)
            if b'data-passed="yes"' not in r.stdout:
                import re
                raise RuntimeError(f"UI assertions failed at {width} {re.findall(b'data-step=.([0-9]+)',r.stdout)}")
            print("UI checks passed",width,height)
