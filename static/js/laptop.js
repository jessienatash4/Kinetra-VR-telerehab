(function () {
  "use strict";
  var $ = GP.$, NAMES = ["Jempol", "Telunjuk", "Tengah", "Manis", "Kelingking"];
  var ACT = {}, curAct = null, last = null, hist = { f: [], s: [] }, lastPush = 0, tolTimer = null;
  GP.initTheme($("theme"));

  var cameraFeed = $("cameraFeed");
  function refreshCamera() { cameraFeed.src = "/frame?t=" + Date.now(); }
  refreshCamera();
  setInterval(refreshCamera, 100);

  // ---- jari
  NAMES.forEach(function (n, i) {
    var r = document.createElement("div"); r.className = "finger";
    r.innerHTML = "<span>" + n + '</span><div class="bar"><div id="b' + i + '"></div></div><small id="t' + i + '">-</small>';
    $("fingers").appendChild(r);
  });

  // ---- koneksi
  var net = Net.connect("laptop", {
    onStatus: function (s, label) { $("dot").className = "dot " + s; $("conn").textContent = label; },
    onMessage: function (d) { if (d.type === "event") onEvent(d); else onFrame(d); }
  });
  function cmd(o) { net.send(o); }

  // ---- aktivitas
  fetch("/api/activities").then(function (r) { return r.json(); }).then(function (j) {
    ACT = j.activities;
    var box = $("acts");
    Object.keys(ACT).forEach(function (k) {
      var a = ACT[k], b = document.createElement("button");
      b.className = "act"; b.type = "button"; b.dataset.k = k; b.setAttribute("aria-pressed", "false");
      b.innerHTML = '<span class="ms">' + a.ikon + "</span><span>" + a.nama + "<small>" + a.durasi_menit + " menit · " + a.target_rep + " repetisi</small></span>";
      b.addEventListener("click", function () { cmd({ cmd: "set_activity", activity: k }); });
      box.appendChild(b);
    });
    if (last) renderSession(last.session);
  });

  function renderActInfo(k) {
    var a = ACT[k]; if (!a) return;
    $("actInfo").innerHTML = "<b>Fokus</b>" + a.fokus + "<b>Instruksi</b>" + a.instruksi + "<b>Keamanan</b>" + a.keamanan;
  }

  // ---- sesi
  var STATE_TXT = { ready: "Siap", running: "Berjalan", paused: "Dijeda", finished: "Selesai" };
  function renderSession(s) {
    if (!s) return;
    $("stateBadge").textContent = STATE_TXT[s.state] || s.state;
    var live = s.state === "running" || s.state === "paused";
    document.querySelectorAll(".act").forEach(function (b) {
      b.setAttribute("aria-pressed", b.dataset.k === s.activity ? "true" : "false");
      b.disabled = live;
    });
    var isMir = s.activity === "mirror";
    var isPnt = s.activity === "melukis";
    var isBlk = s.activity === "balok", isKoi = s.activity === "koin";
    $("balokCard").style.display = isBlk ? "block" : "none";
    $("koinCard").style.display = isKoi ? "block" : "none";
    if (isBlk && s.balok_cfg) {
      [["blkSize", "size"], ["blkDiv", "divider"]].forEach(function (p) { if (document.activeElement !== $(p[0])) $(p[0]).value = s.balok_cfg[p[1]]; $(p[0]).disabled = s.state === "running"; });
    }
    if (isKoi && s.koin_cfg) {
      [["koiSize", "size"], ["koiSlot", "slot"]].forEach(function (p) { if (document.activeElement !== $(p[0])) $(p[0]).value = s.koin_cfg[p[1]]; $(p[0]).disabled = s.state === "running"; });
    }
    $("paintCard").style.display = isPnt ? "block" : "none";
    if (isPnt && s.paint_cfg) {
      if (document.activeElement !== $("pntSel")) $("pntSel").value = s.paint_cfg.stage;
      $("pntSel").disabled = s.state === "running";
    }
    $("mirrorCard").style.display = isMir ? "block" : "none";
    $("repLabel").textContent = isMir ? "Repetisi (semua tugas)" : isBlk ? "Balok pindah" : isKoi ? "Koin masuk celengan" : "Repetisi buka-tutup";
    if (isMir && s.mirror_cfg) {
      [["mirSide", "side"], ["mirTempo", "tempo"], ["mirTaskSel", "task"]].forEach(function (p) { if (document.activeElement !== $(p[0])) $(p[0]).value = s.mirror_cfg[p[1]]; });
      $("mirSide").disabled = live;
      if (s.mirror_cfg.task !== "auto") markTask(s.mirror_cfg.task);
    }
    if (curAct !== s.activity) { curAct = s.activity; renderActInfo(s.activity); $("kAcc").textContent = s.activity === "melukis" ? "Akurasi garis" : s.activity === "koin" ? "Akurasi penempatan" : "Akurasi (melukis dan koin)"; }
    $("bStart").disabled = live;
    $("bPause").disabled = !live;
    $("bPause").innerHTML = s.state === "paused" ? '<span class="ms">play_arrow</span>Lanjutkan' : '<span class="ms">pause</span>Jeda';
    $("bStop").disabled = !live;
    $("patient").disabled = live;
    $("timeTxt").textContent = GP.fmtTime(s.elapsed) + " / " + GP.fmtTime(s.duration);
    $("timeBar").style.width = Math.min(100, s.elapsed / s.duration * 100) + "%";
    $("reps").textContent = s.reps; $("repT").textContent = s.target_rep;
    $("repBar").style.width = Math.min(100, s.reps / s.target_rep * 100) + "%";
    $("repProg").className = "prog" + (s.reps >= s.target_rep ? " ok" : "");
    if (document.activeElement !== $("tol")) { $("tol").value = s.tolerance; $("tolV").textContent = Math.round(s.tolerance); }
    $("recBadge").textContent = s.recording ? "merekam: " + s.recording : "tidak merekam";
    $("bRec").innerHTML = s.recording ? '<span class="ms">stop</span>Berhenti rekam' : '<span class="ms">fiber_manual_record</span>Mulai rekam';
    $("demoBox").style.display = s.demo ? "flex" : "none";
    if (s.demo && s.demo_mode && document.activeElement !== $("demoMode")) $("demoMode").value = s.demo_mode;
  }

  // ---- bingkai data
  function pct(el, v) { el.style.width = (v == null ? 0 : Math.max(0, Math.min(100, v))) + "%"; }
  function onFrame(d) {
    last = d;
    $("fps").textContent = (d.fps != null ? d.fps.toFixed(0) : "-") + " fps";
    renderSession(d.session);
    var ev = d.eval || {}, st = ev.status || "idle";
    $("fb").className = "fb " + st;
    $("fbIcon").textContent = GP.STATUS_ICON[st] || "back_hand";
    $("fbTitle").textContent = ev.title || "";
    $("fbSub").textContent = ev.sub || "";
    var pn = d.paint;
    if (pn) {
      $("pntStage").textContent = pn.stage_nama;
      $("pntAcc").textContent = pn.accuracy == null ? "-" : Math.round(pn.accuracy);
      $("pntRmse").textContent = pn.rmse_mm == null ? "-" : pn.rmse_mm;
      $("pntTime").textContent = Math.round(pn.active_s); $("pntArea").textContent = Math.round(pn.area_pct);
    }
    var bk = d.balok;
    if (bk) {
      $("blkRound").textContent = "putaran " + (bk.rounds + 1);
      $("blkMoved").textContent = bk.moved; $("blkRate").textContent = bk.per_min == null ? "-" : bk.per_min;
      $("blkDrop").textContent = bk.dropped; $("blkTime").textContent = Math.round(bk.active_s);
    }
    var kn = d.koin;
    if (kn) {
      $("koiProg").textContent = kn.saved + " / " + kn.target;
      $("koiSaved").textContent = kn.saved; $("koiRate").textContent = kn.per_min == null ? "-" : kn.per_min;
      $("koiAcc").textContent = kn.accuracy == null ? "-" : Math.round(kn.accuracy); $("koiDrop").textContent = kn.dropped;
    }
    var mi = d.mirror;
    if (mi) {
      $("mirTask").textContent = "(" + mi.task_letter + ") " + mi.task_nama + " " + mi.task_reps + "/" + mi.reps_per_task;
      markTask(mi.task);
      $("mirPts").textContent = mi.points; $("mirStars").textContent = mi.stars;
      $("mirLat").textContent = mi.latency_s == null ? "-" : mi.latency_s;
      $("mirSym").textContent = mi.symmetry == null ? "-" : Math.round(mi.symmetry);
      $("mirNote").textContent = (mi.healthy_found ? "Sisi sehat terdeteksi" : "Sisi sehat belum terdeteksi") + " · " +
        (mi.affected_found ? "sisi terdampak terlihat" : "sisi terdampak tidak terlihat") + " · ikut bergerak " + mi.followed + "/" + mi.eligible;
    }
    if (!d.tracking) {
      ["vFlex", "vSmooth", "vSpeed", "vAcc", "vJit"].forEach(function (i) { $(i).textContent = "-"; });
      $("vJitMm").textContent = "-"; $("vCoords").textContent = "x - y - z -";
      $("chipGesture").textContent = "Gestur: -"; $("chipHand").textContent = "Tangan: -";
      pct($("mFlex"), 0); pct($("mSmooth"), 0); pct($("mAcc"), 0);
      return;
    }
    var m = d.metrics;
    $("chipGesture").textContent = "Gestur: " + (GP.GESTURE[d.gesture] || "-");
    var hands = d.hands || [d];
    $("chipHand").textContent = "Tangan: " + hands.map(function (h) {
      return (h.hand === "Left" ? "kiri" : "kanan");
    }).join(" + ");
    $("vFlex").textContent = ev.flex_pct != null ? ev.flex_pct.toFixed(0) : "-"; pct($("mFlex"), ev.flex_pct);
    $("vSmooth").textContent = ev.smooth_pct != null ? ev.smooth_pct.toFixed(0) : "-"; pct($("mSmooth"), ev.smooth_pct);
    $("vSpeed").textContent = ev.speed_cms != null ? ev.speed_cms.toFixed(1) : "-";
    $("vAcc").textContent = ev.accuracy != null ? ev.accuracy.toFixed(0) : "-"; pct($("mAcc"), ev.accuracy);
    $("vJit").textContent = ev.jitter_label || "-";
    $("vJitMm").textContent = ev.jitter_mm != null ? ev.jitter_mm.toFixed(2) + " mm  (" + m.jitter.toFixed(4) + ")" : "-";
    if (ev.coords_mm) $("vCoords").textContent = "x " + ev.coords_mm[0] + "  y " + ev.coords_mm[1] + "  z " + ev.coords_mm[2];
    for (var i = 0; i < 5; i++) {
      $("b" + i).style.width = Math.max(0, Math.min(m.angles[i] / 180 * 100, 100)) + "%";
      $("t" + i).textContent = m.angles[i].toFixed(0) + "° / " + m.rom[i].toFixed(0) + "°";
    }
    var now = performance.now();
    if (now - lastPush > 250) {
      lastPush = now;
      hist.f.push(ev.flex_pct == null ? 0 : ev.flex_pct); hist.s.push(ev.smooth_pct == null ? 0 : ev.smooth_pct);
      if (hist.f.length > 240) { hist.f.shift(); hist.s.shift(); }
      drawChart();
    }
  }
  function drawChart() {
    var tol = last && last.session ? last.session.tolerance : 80;
    GP.lineChart($("chart"), [{ data: hist.f, color: GP.css("--primary-2") }, { data: hist.s, color: GP.css("--coral") }], { min: 0, max: 100, band: [tol, 100] });
  }
  window.addEventListener("resize", drawChart); window.addEventListener("gp-theme", drawChart);

  // ---- ringkasan sesi
  function tile(k, v, u) { return '<div class="tile"><div class="k">' + k + '</div><div><span class="v">' + (v == null ? "-" : v) + '</span><span class="u">' + (u || "") + "</span></div></div>"; }
  function onEvent(e) {
    if (e.event === "session_end") {
      var h;
      if (!e.ok) h = '<h2 id="dlgTitle">Sesi tidak disimpan</h2><p>' + e.message + '</p><div class="ctrls"><button class="btn primary" id="dOk">Tutup</button></div>';
      else {
        var r = e.record;
        h = '<h2 id="dlgTitle">Sesi selesai: ' + r.nama_aktivitas + '</h2><p class="muted">' + (r.pasien || "-") + " · " + GP.fmtTime(r.durasi_detik) + ' · <span class="badge ' + (r.baik ? "ok" : "warn") + '">' + (r.baik ? "hasil baik" : "perlu penyesuaian") + "</span></p>" +
          '<div class="tiles">' + tile("Repetisi", r.repetisi + " / " + r.target_repetisi) + tile("Fleksibilitas", r.fleksibilitas_pct, "%") + tile("Kelancaran", r.kelancaran_pct, "%") +
          tile("Kecepatan", r.kecepatan_cms, "cm/dtk") + tile("Rentang gerak", r.rom_deg, "°") + tile("Akurasi", r.akurasi_pct, "%") + "</div>" +
          (r.melukis ? '<div class="tiles" style="margin-top:8px">' + tile("Tahap", r.melukis.tahap_nama) + tile("Simpangan (RMSE)", r.melukis.rmse_mm, "mm") +
            tile("Waktu aktif", r.melukis.waktu_aktif_s, "dtk") + tile("Kanvas terlukis", r.melukis.luas_pct, "%") + "</div>" : "") +
          (r.balok ? '<div class="tiles" style="margin-top:8px">' + tile("Balok pindah", r.balok.balok_pindah) + tile("Balok per menit", r.balok.balok_per_menit) +
            tile("Dilepas dari tinggi", r.balok.dilepas_dari_tinggi) + tile("Waktu angkut", r.balok.waktu_angkut_median_s, "dtk") + "</div>" : "") +
          (r.koin ? '<div class="tiles" style="margin-top:8px">' + tile("Koin masuk", r.koin.koin_masuk + " / " + r.koin.target_koin) + tile("Koin per menit", r.koin.koin_per_menit) +
            tile("Akurasi penempatan", r.koin.akurasi_penempatan_pct, "%") + tile("Koin jatuh", r.koin.koin_jatuh) + "</div>" : "") +
          (r.mirror ? '<div class="tiles" style="margin-top:8px">' + tile("Poin", r.mirror.poin) + tile("Bintang", r.mirror.bintang) +
            tile("Sisi terdampak ikut", r.mirror.ikut_bergerak + " / " + r.mirror.kesempatan_ikut) +
            tile("Latensi onset", r.mirror.latensi_onset_median_s, "dtk") + tile("Simetri", r.mirror.simetri_pct, "%") + "</div>" : "") +
          "<h3>Rekomendasi otomatis</h3><ul class=\"plain\">" + r.rekomendasi.map(function (x) { return "<li>" + x + "</li>"; }).join("") + "</ul>" +
          '<div class="ctrls"><a class="btn" href="/report">Buka laporan</a><button class="btn primary" id="dOk">Tutup</button></div>';
      }
      $("dlgBody").innerHTML = h;
      var dlg = $("dlg"); if (dlg.showModal && !dlg.open) dlg.showModal();
      $("dOk").addEventListener("click", function () { dlg.close(); cmd({ cmd: "dismiss" }); });
    } else if (e.event === "raw_saved") {
      $("rawNote").textContent = "Tersimpan: data/raw/" + e.nama + " (" + e.frames + " frame). Analisis: python tools/analyze_baseline.py";
    }
  }

  // ---- tombol
  var pat = GP.store("gp-patient"); if (pat) { $("patient").value = pat; cmd({ cmd: "set_patient", value: pat }); }
  $("patient").addEventListener("input", function () { GP.store("gp-patient", this.value); cmd({ cmd: "set_patient", value: this.value }); });
  $("bStart").addEventListener("click", function () { cmd({ cmd: "set_patient", value: $("patient").value }); cmd({ cmd: "start" }); });
  $("bPause").addEventListener("click", function () { cmd({ cmd: last && last.session.state === "paused" ? "resume" : "pause" }); });
  $("bStop").addEventListener("click", function () { cmd({ cmd: "stop" }); });
  $("bCal").addEventListener("click", function () { cmd({ cmd: "recalibrate" }); });
  $("pntSel").addEventListener("change", function () { cmd({ cmd: "paint_cfg", stage: $("pntSel").value }); });
  function blkCfg() { cmd({ cmd: "balok_cfg", size: $("blkSize").value, divider: $("blkDiv").value }); }
  function koiCfg() { cmd({ cmd: "koin_cfg", size: $("koiSize").value, slot: $("koiSlot").value }); }
  function mirCfg() { cmd({ cmd: "mirror_cfg", side: $("mirSide").value, tempo: $("mirTempo").value, task: $("mirTaskSel").value }); }
  var TASK_TXT = { buka_tutup: "Buka lalu genggam tangan sisi sehat perlahan; ikuti dengan sisi satunya tanpa dipaksa.", angkat: "Angkat lalu turunkan lengan sisi sehat perlahan sampai garis hijau.", titik: "Sentuhkan ujung telunjuk sisi sehat ke titik merah.", kenop: "Putar lengan bawah sisi sehat seperti memutar kenop, lalu kembali." };
  function markTask(t) {
    document.querySelectorAll(".mt-grid .mt").forEach(function (b) { b.classList.toggle("on", b.dataset.task === t); });
    if (t && $("mirInstr")) $("mirInstr").textContent = TASK_TXT[t] || "-";
  }
  document.querySelectorAll(".mt-grid .mt").forEach(function (b) {
    b.addEventListener("click", function () { $("mirTaskSel").value = b.dataset.task; markTask(b.dataset.task); mirCfg(); });
  });
  var mtScene = false, mtPaused = false;
  $("mtStyle").addEventListener("click", function () {
    mtScene = !mtScene; $("mtGrid").style.display = mtScene ? "none" : ""; $("mtGrid2").style.display = mtScene ? "" : "none";
    $("mtStyle").textContent = "Gaya: " + (mtScene ? "Adegan" : "Ikon"); $("mtStyle").setAttribute("aria-pressed", mtScene);
  });
  $("mtPause").addEventListener("click", function () {
    mtPaused = !mtPaused;
    document.querySelectorAll(".mt-grid svg").forEach(function (sv) { try { mtPaused ? sv.pauseAnimations() : sv.unpauseAnimations(); } catch (e) {} });
    $("mtPause").textContent = mtPaused ? "Putar animasi" : "Jeda animasi"; $("mtPause").setAttribute("aria-pressed", mtPaused);
  });
  ["mirSide", "mirTempo", "mirTaskSel"].forEach(function (id) { $(id).addEventListener("change", mirCfg); });
  ["blkSize", "blkDiv"].forEach(function (id) { $(id).addEventListener("change", blkCfg); });
  ["koiSize", "koiSlot"].forEach(function (id) { $(id).addEventListener("change", koiCfg); });
  $("bReps").addEventListener("click", function () { cmd({ cmd: "reset_reps" }); });
  $("tol").addEventListener("input", function () {
    $("tolV").textContent = this.value; var v = +this.value;
    clearTimeout(tolTimer); tolTimer = setTimeout(function () { cmd({ cmd: "set_tolerance", value: v }); }, 150);
  });
  $("bRec").addEventListener("click", function () {
    if (last && last.session.recording) cmd({ cmd: "raw_stop" }); else cmd({ cmd: "raw_start", label: $("recLabel").value });
  });
  $("demoMode").addEventListener("change", function () { cmd({ cmd: "demo_mode", value: this.value }); });
  $("copy").addEventListener("click", function () {
    var b = this, t = $("phoneUrl").textContent;
    if (navigator.clipboard) navigator.clipboard.writeText(t).catch(function () {});
    b.textContent = "Tersalin"; setTimeout(function () { b.textContent = "Salin"; }, 1500);
  });

  // ---- info server
  function poll() {
    fetch("/info").then(function (r) { return r.json(); }).then(function (i) {
      $("phoneUrl").textContent = i.phone_url;
      $("phones").textContent = i.phones > 0 ? "HP terhubung: " + i.phones : "Belum ada HP";
      $("phoneHint").textContent = "HP dan laptop harus di jaringan yang sama. " + (i.https
        ? "Di HP pilih Lanjutkan jika muncul peringatan sertifikat (HTTPS buatan sendiri), lalu ketuk Mode VR."
        : "Giroskop HP butuh HTTPS: jalankan server dengan python server.py --https. Tanpa itu, mode VR tetap jalan dengan geser jari.");
      var e = $("err"); if (i.error) { e.style.display = "block"; e.textContent = i.error; } else e.style.display = "none";
    }).catch(function () {});
  }
  poll(); setInterval(poll, 2000);
})();
