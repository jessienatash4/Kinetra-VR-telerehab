/* webnet.js - pengganti net.js dan server untuk versi web.
   Halaman laptop (index.html): menjalankan mesin di browser, menampilkan layar mulai, dan melayani HP lewat WebRTC (PeerJS).
   Halaman HP (phone.html): tersambung ke laptop dengan kode di tautan.
   Halaman laporan (report.html): membaca data sesi dari localStorage browser yang sama. */
(function () {
  "use strict";
  var PEERJS = "https://unpkg.com/peerjs@1.5.4/dist/peerjs.min.js";
  var isLaptop = !!document.getElementById("cameraFeed");
  var isPhone = !!document.getElementById("txtConn");
  var code = null, peer = null, conns = [];
  var laptopHandlers = null;
  var realFetch = window.fetch.bind(window);

  function jsonResp(obj) { return new Response(JSON.stringify(obj), { headers: { "Content-Type": "application/json" } }); }
  function ls(k, d) { try { return localStorage.getItem(k) || d; } catch (e) { return d; } }

  function loadScript(src) {
    return new Promise(function (ok, bad) {
      if (window.Peer) return ok();
      var s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = function () { bad(new Error("PeerJS gagal dimuat")); };
      document.head.appendChild(s);
    });
  }

  function phoneUrl() {
    var base = location.href.replace(/[#?].*$/, "").replace(/[^/]*$/, "");
    return base + "phone.html?c=" + code;
  }

  // ------------------------------------------------------------ fetch pengganti API server
  window.fetch = function (url, opts) {
    var u = String(url).split("?")[0];
    if (u === "/info") {
      var E = window.KinetraEngine;
      return Promise.resolve(jsonResp({
        ip: "", phone_url: code ? phoneUrl() : "Menyiapkan tautan HP...", phones: conns.filter(function (c) { return c.open; }).length, laptops: 1,
        demo: E ? E.state.demo : false, https: location.protocol === "https:", error: E ? E.state.error : null, fps: E ? E.state.fps : 0
      }));
    }
    if (u === "/api/activities") return window.KinetraEngine.ready.then(function () { return new Response(window.KinetraEngine.activities(), { headers: { "Content-Type": "application/json" } }); });
    if (u === "/api/sessions") return Promise.resolve(new Response(ls("kinetra_sessions", '{"sessions":[]}'), { headers: { "Content-Type": "application/json" } }));
    if (u === "/api/sessions.csv") return Promise.resolve(new Response(ls("kinetra_sessions_csv", ""), { headers: { "Content-Type": "text/csv; charset=utf-8" } }));
    return realFetch(url, opts);
  };

  // ------------------------------------------------------------ Net pengganti
  window.Net = {
    connect: function (role, h) {
      if (role === "laptop") {
        laptopHandlers = h;
        var E = window.KinetraEngine;
        h.onStatus && h.onStatus("wait", "Menyiapkan mesin");
        E.on("frame", function (m) { h.onMessage(m); send(m); });
        E.on("event", function (e) { h.onMessage(e); send(e); });
        E.on("error", function () {});
        if (E.state.ready) h.onStatus("ok", "Mesin siap (di browser)");
        return { send: function (c) { E.command(c); }, close: function () {} };
      }
      // peran HP
      var dead = false, conn = null;
      function status(s, l) { h.onStatus && h.onStatus(s, l); }
      var c = new URLSearchParams(location.search).get("c");
      if (!c) { status("wait", "Kode laptop tidak ada di tautan"); return { send: function () {}, close: function () {} }; }
      status("wait", "Menghubungkan");
      loadScript(PEERJS).then(function () {
        var p = new Peer();
        function connect() {
          if (dead) return;
          conn = p.connect("kinetra-" + c, { reliable: false });
          conn.on("open", function () { status("ok", "Terhubung ke laptop"); });
          conn.on("data", function (d) { h.onMessage(typeof d === "string" ? JSON.parse(d) : d); });
          conn.on("close", function () { status("wait", "Terputus, mencoba lagi"); setTimeout(connect, 1500); });
          conn.on("error", function () { status("wait", "Terputus, mencoba lagi"); });
        }
        p.on("open", connect);
        p.on("error", function (e) { status("wait", "Gagal menyambung (" + e.type + ")"); if (!dead) setTimeout(connect, 2500); });
      }).catch(function () { status("wait", "Tidak bisa memuat PeerJS (perlu internet)"); });
      return {
        send: function (cmd) { if (conn && conn.open) conn.send({ __cmd: cmd }); },
        close: function () { dead = true; try { conn && conn.close(); } catch (e) {} }
      };
    }
  };

  function send(obj) {
    for (var i = 0; i < conns.length; i++) if (conns[i].open) { try { conns[i].send(obj); } catch (e) {} }
  }

  // ------------------------------------------------------------ halaman laptop: layar mulai + sambungan HP
  function startPeerHost() {
    code = new URLSearchParams(location.search).get("code") || Math.random().toString(36).slice(2, 8);
    loadScript(PEERJS).then(function () {
      peer = new Peer("kinetra-" + code);
      peer.on("connection", function (c) {
        conns.push(c);
        c.on("data", function (d) { if (d && d.__cmd) window.KinetraEngine.command(d.__cmd); });
        c.on("close", function () { conns = conns.filter(function (x) { return x !== c; }); });
      });
      peer.on("error", function (e) { console.warn("PeerJS:", e.type); });
    }).catch(function () { window.KinetraEngine.state.error = "Tidak bisa memuat PeerJS: koneksi HP butuh internet."; });
  }

  var gateBuilt = false;
  function buildGate() {
    if (gateBuilt) return;
    gateBuilt = true;
    var img = document.getElementById("cameraFeed");
    var cv = document.createElement("canvas");
    cv.id = "cameraFeed"; cv.className = img.className; cv.width = 640; cv.height = 480; cv.setAttribute("aria-label", img.alt || "Video webcam");
    cv.style.cssText = img.style.cssText; cv.style.width = "100%";
    img.parentNode.replaceChild(cv, img);
    window.KinetraEngine.setView(cv);
    var g = document.createElement("div");
    g.id = "gate";
    g.style.cssText = "position:fixed;inset:0;background:rgba(15,42,67,.96);color:#fff;display:flex;align-items:center;justify-content:center;z-index:99;font-family:Mulish,sans-serif";
    g.innerHTML = '<div style="max-width:520px;padding:28px;text-align:left"><h1 style="margin:0 0 8px;font-size:34px">Kinetra</h1>' +
      '<p style="font-size:17px;line-height:1.5;margin:0 0 18px">Latihan tangan pascastroke dengan VR. Berjalan sepenuhnya di browser ini: video kamera tidak dikirim ke mana pun.</p>' +
      '<p id="gateMsg" style="color:#9FB3C4;margin:0 0 18px">Menyiapkan mesin...</p>' +
      '<button id="gateCam" class="btn primary" disabled style="font-size:18px;padding:12px 20px;margin-right:10px">Mulai dengan kamera</button>' +
      '<button id="gateDemo" class="btn" disabled style="font-size:18px;padding:12px 20px">Mode demo (tanpa kamera)</button>' +
      '<p style="color:#9FB3C4;font-size:14px;margin-top:18px">Pertama kali butuh internet sekitar 1 menit untuk memuat mesin. Gunakan Chrome atau Edge di laptop.</p></div>';
    document.body.appendChild(g);
    var E = window.KinetraEngine, msg = document.getElementById("gateMsg");
    E.on("error", function (m) { msg.textContent = m; msg.style.color = "#ffb4a8"; });
    E.init(function (s) { msg.textContent = s; }).then(function () {
      msg.textContent = "Siap. Pilih cara mulai:";
      document.getElementById("gateCam").disabled = false; document.getElementById("gateDemo").disabled = false;
      if (laptopHandlers) laptopHandlers.onStatus("ok", "Mesin siap (di browser)");
      startPeerHost();
    }).catch(function (e) { msg.textContent = "Gagal memuat mesin: " + e.message + ". Periksa internet lalu muat ulang."; msg.style.color = "#ffb4a8"; });
    document.getElementById("gateCam").onclick = function () {
      msg.textContent = "Memuat pelacak tangan dan meminta izin kamera...";
      E.startCamera().then(function () { g.remove(); }).catch(function () {});
    };
    document.getElementById("gateDemo").onclick = function () { E.startDemo(); g.remove(); };
  }

  if (document.getElementById("csvLink") || document.querySelector('a[href="#csv"]')) {
    document.querySelector('a[href="#csv"]').addEventListener("click", function (e) {
      e.preventDefault();
      var b = new Blob([ls("kinetra_sessions_csv", "")], { type: "text/csv;charset=utf-8" });
      var a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "kinetra-sesi.csv"; a.click();
    });
  }

  if (isLaptop) {
    // mesin harus ada sebelum laptop.js memanggil Net.connect: gerbang dibangun segera
    document.addEventListener("DOMContentLoaded", buildGate);
    if (document.readyState !== "loading") buildGate();
  }
})();
