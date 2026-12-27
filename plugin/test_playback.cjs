"use strict";
// Exercise the actual player without a network, a browser session or video.
const {strict: assert} = require("node:assert");
const fs = require("node:fs");
const vm = require("node:vm");
const script = fs.readFileSync(__dirname + "/web/app.js", "utf8").split('byId("controls").addEventListener')[0];

async function run(candidate, state, ready, expected) {
  const els = {};
  let deadline, closed = false;
  let detach = 0;
  const playback_id = "a".repeat(32);
  class MockPeer {
    constructor() { this.connectionState = state; this.iceGatheringState = "complete"; }
    addTransceiver() { return {}; }
    async createOffer() { return {}; }
    async setLocalDescription() {}
    async setRemoteDescription() { this.onconnectionstatechange(); }
    close() { closed = true; }
  }
  const context = {
    document: {addEventListener() {}, getElementById(id) { return els[id] ??= {readyState: ready}; }},
    window: {RTCPeerConnection: MockPeer}, RTCPeerConnection: MockPeer,
    RTCRtpReceiver: {getCapabilities() {return {codecs: []};}}, AbortSignal,
    setTimeout(fn, timeout) { assert.equal(timeout, 12000); deadline = fn; return 1; },
    clearTimeout() { deadline = null; },
    fetch: async (url, opts) => {
      if (url === "/api/disconnect") {
        assert.equal(opts.method, "POST");
        assert.equal(opts.keepalive, true);
        assert.deepEqual(JSON.parse(opts.body), {playback_id});
        detach++;
        return {ok: true};
      }
      assert.equal(url, "/api/offer");
      return {ok: true, json: async () => ({
        playback_id, answer: {sdp: candidate ? "v=0\r\na=candidate:1" : "v=0\r\n"}
      })};
    },
  };
  await vm.runInNewContext(script + "\nconnectPlayback()", context);
  if (candidate) { assert.ok(deadline); deadline(); }
  assert.match(els["playback-state"].textContent, expected);
  assert.equal(closed, ready < 2);
  assert.equal(detach, ready < 2 ? 1 : 0);
  vm.runInNewContext('closePlayback("done"); closePlayback("again"); detachViewer("invalid")', context);
  assert.equal(detach, 1);
}
(async () => {
  const {newCadence, observePresentation, describeCadence} = vm.runInNewContext(
    script + "\n({newCadence, observePresentation, describeCadence})",
    {document: {addEventListener() {}, getElementById() {return {};}}});
  const s = newCadence();
  for (let i = 0; i <= 60; i++) observePresentation(s, 1000 * i / 30, i);
  assert.match(describeCadence(s), /30.00 fps .*P95 33 ms/);
  observePresentation(s, 2100, 63);
  assert.equal(s.missed, 2);
  assert.equal(s.n, 60);
  s.prev = null;
  observePresentation(s, 9000, 210);
  observePresentation(s, 9100, 211);
  assert.equal(s.longest, 100);
  assert.equal(s.n, 61);
  await run(false, "new", 0, /网卡枚举/);
  await run(true, "connecting", 0, /连接超时/);
  await run(true, "connected", 0, /首帧/);
  await run(true, "connected", 4, /已连接/);
  console.log("4 playback checks and presentation cadence passed");
})().catch(err => { console.error(err); process.exitCode = 1; });
