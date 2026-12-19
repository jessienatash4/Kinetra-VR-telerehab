/* engine.js - mesin Kinetra versi web (jalan seluruhnya di browser laptop).
   Kamera -> MediaPipe Hand Landmarker (JavaScript) -> 21 titik -> mesin Python (Pyodide, kode yang SAMA dengan versi laptop).
   Tidak ada video atau data kesehatan yang dikirim ke server. Satu-satunya yang keluar adalah sinyal penyambung
   WebRTC ke HP (lihat webnet.js). */
window.KinetraEngine = (function () {
  "use strict";
  var PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.2/full/";
  var MP_BASE = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.21";
  var MP_MODEL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task";
  var BONES = [[0,1],[1,2],[2,3],[3,4],[0,5],[5,6],[6,7],[7,8],[5,9],[9,10],[10,11],[11,12],[9,13],[13,14],[14,15],[15,16],[13,17],[17,18],[18,19],[19,20],[0,17]];
  var TIPS = [4, 8, 12, 16, 20];

  var py = null, eng = null, landmarker = null, video = null, stream = null;
  var off = document.createElement("canvas"), offCtx = off.getContext("2d");
  var view = null, viewCtx = null;
  var listeners = { frame: [], event: [], finished: [], error: [] };
  var state = { running: false, demo: false, fps: 0, error: null, ready: false };
  var lastVideoTime = -1;
  var readyResolve, readyP = new Promise(function (r) { readyResolve = r; });

  function on(name, fn) { listeners[name].push(fn); }
  function emit(name, a) { listeners[name].forEach(function (f) { try { f(a); } catch (e) { console.error(e); } }); }
  function fail(msg) { state.error = msg; emit("error", msg); }

  function loadScript(src) {
    return new Promise(function (ok, bad) {
      var s = document.createElement("script"); s.src = src; s.onload = ok;
      s.onerror = function () { bad(new Error("Gagal memuat " + src)); }; document.head.appendChild(s);
    });
  }

  async function init(progress) {
    progress = progress || function () {};
    progress("Memuat mesin Python (Pyodide)...");
    await loadScript(PYODIDE + "pyodide.js");
    py = await loadPyodide({ indexURL: PYODIDE });
    progress("Memuat NumPy...");
    await py.loadPackage("numpy");
    // data sesi disimpan di IndexedDB browser (lokal, tidak dikirim ke mana pun)
    py.FS.mkdirTree("/data");
    py.FS.mount(py.FS.filesystems.IDBFS, {}, "/data");
    await new Promise(function (ok) { py.FS.syncfs(true, function () { ok(); }); });
    progress("Memuat kode Kinetra...");
    var files = await (await fetch("py/files.json")).json();
    py.FS.mkdirTree("/app");
    for (var i = 0; i < files.length; i++) {
      var txt = await (await fetch("py/" + files[i])).text();
      py.FS.writeFile("/app/" + files[i], txt);
    }
    var cfg = "{}";
    try { cfg = await (await fetch("py/config.json")).text(); } catch (e) {}
    py.runPython("import sys; sys.path.insert(0, '/app')");
    py.globals.set("_cfg_json", cfg);
    py.runPython("import webengine\n_eng = webengine.Engine(_cfg_json)");
    eng = py.globals.get("_eng");
    state.ready = true;
    readyResolve();
    progress("Siap");
  }

  function persist() { try { py.FS.syncfs(false, function () {}); } catch (e) {} }

  function handle(res) {
    var r = JSON.parse(res);
    state.fps = r.fps;
    if (state.demo && r.msg.tracking && r.msg.landmarks) drawHands([r.msg.landmarks.map(function (p) { return { x: p[0], y: p[1] }; })]);
    emit("frame", r.msg);
    r.events.forEach(function (e) { emit("event", JSON.parse(e)); });
    if (r.finished) {
      try {
        localStorage.setItem("kinetra_sessions", eng.sessions());
        localStorage.setItem("kinetra_sessions_csv", eng.sessions_csv());
      } catch (e) {}
      persist();
      emit("finished");
    }
  }

  function command(c) { if (eng) eng.command(JSON.stringify(c)); }

  async function loadLandmarker() {
    if (landmarker) return;
    var mod = await import(MP_BASE + "/vision_bundle.mjs");
    var fileset = await mod.FilesetResolver.forVisionTasks(MP_BASE + "/wasm");
    var opts = function (delegate) {
      return { baseOptions: { modelAssetPath: MP_MODEL, delegate: delegate }, runningMode: "VIDEO", numHands: 2,
               minHandDetectionConfidence: 0.5, minHandPresenceConfidence: 0.5, minTrackingConfidence: 0.5 };
    };
    try { landmarker = await mod.HandLandmarker.createFromOptions(fileset, opts("GPU")); }
    catch (e) { landmarker = await mod.HandLandmarker.createFromOptions(fileset, opts("CPU")); }
  }

  function setView(canvas) { view = canvas; viewCtx = canvas.getContext("2d"); }

  function drawHands(hands, w, h) {
    if (!viewCtx) return;
    viewCtx.lineWidth = 3; viewCtx.strokeStyle = "rgb(120,220,90)"; viewCtx.fillStyle = "rgb(255,190,0)";
    hands.forEach(function (lm) {
      BONES.forEach(function (b) {
        viewCtx.beginPath(); viewCtx.moveTo(lm[b[0]].x * view.width, lm[b[0]].y * view.height);
        viewCtx.lineTo(lm[b[1]].x * view.width, lm[b[1]].y * view.height); viewCtx.stroke();
      });
      lm.forEach(function (p, i) {
        viewCtx.beginPath(); viewCtx.arc(p.x * view.width, p.y * view.height, TIPS.indexOf(i) >= 0 ? 5 : 3, 0, 6.3); viewCtx.fill();
      });
    });
  }

  function drawBackdrop(text) {
    if (!viewCtx) return;
    viewCtx.fillStyle = "#241b14"; viewCtx.fillRect(0, 0, view.width, view.height);
    viewCtx.fillStyle = "rgba(160,200,200,0.9)"; viewCtx.font = "16px sans-serif"; viewCtx.fillText(text, 12, view.height - 14);
  }

  function tick() {
    if (!state.running) return;
    var t = Date.now() / 1000;
    try {
      if (state.demo) {
        if (view) { view.width = 640; view.height = 480; }
        drawBackdrop("MODE DEMO (tanpa kamera)");
        handle(eng.demo_step(640, 480, t));
        setTimeout(tick, 1000 / 30);
        return;
      }
      if (video.readyState >= 2 && video.currentTime !== lastVideoTime) {
        lastVideoTime = video.currentTime;
        var w = video.videoWidth, h = video.videoHeight;
        if (off.width !== w) { off.width = w; off.height = h; }
        offCtx.setTransform(-1, 0, 0, 1, w, 0);            // cermin, sama seperti versi laptop
        offCtx.drawImage(video, 0, 0, w, h);
        offCtx.setTransform(1, 0, 0, 1, 0, 0);
        if (view) { view.width = 640; view.height = Math.round(640 * h / w); viewCtx.drawImage(off, 0, 0, view.width, view.height); }
        var res = landmarker.detectForVideo(off, performance.now());
        var dets = [];
        for (var i = 0; i < res.landmarks.length; i++) {
          var side = res.handedness[i][0];
          dets.push({
            lm: res.landmarks[i].map(function (p) { return [p.x, p.y, p.z]; }),
            world: res.worldLandmarks && res.worldLandmarks[i] ? res.worldLandmarks[i].map(function (p) { return [p.x, p.y, p.z]; }) : null,
            label: side.categoryName, score: side.score
          });
        }
        drawHands(res.landmarks, w, h);
        handle(eng.step(JSON.stringify(dets), w, h, t));
      }
    } catch (e) { console.error(e); fail("Kesalahan mesin: " + e.message); state.running = false; return; }
    requestAnimationFrame(tick);
  }

  async function startCamera() {
    if (!eng) throw new Error("Mesin belum siap");
    state.demo = false; eng.set_demo(false);
    await loadLandmarker();
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: "user" }, audio: false });
    } catch (e) {
      fail("Kamera tidak bisa dibuka (" + (e.name || "error") + "). Izinkan akses kamera di browser, atau coba Mode demo.");
      throw e;
    }
    video = document.createElement("video"); video.playsInline = true; video.muted = true; video.srcObject = stream;
    await video.play();
    state.error = null; state.running = true; requestAnimationFrame(tick);
  }

  function startDemo() {
    if (!eng) throw new Error("Mesin belum siap");
    state.demo = true; eng.set_demo(true); state.error = null; state.running = true; tick();
  }

  function stop() {
    state.running = false;
    if (stream) stream.getTracks().forEach(function (t) { t.stop(); }); stream = null;
  }

  return {
    init: init, ready: readyP, on: on, command: command, startCamera: startCamera, startDemo: startDemo, stop: stop, setView: setView, state: state,
    activities: function () { return eng.activities(); },
    sessions: function () { return eng.sessions(); }
  };
})();
