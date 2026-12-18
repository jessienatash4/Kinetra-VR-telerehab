/* vr.js - dunia 3D di HP: tangan virtual, 4 aktivitas (melukis, terapi cermin, balok, koin ke celengan), mode stereo untuk holder cardboard.
   Pemetaan landmark -> dunia:  x=(lx-0.5)*SCALE*aspek, y=-(ly-0.5)*SCALE, z=-lz*SCALE*aspek
   Kamera berada di z=0.52 menghadap titik asal. Memerlukan three.min.js (r149, global THREE). */
window.VRWorld = (function () {
  "use strict";
  var TIPS = { 4: 1, 8: 1, 12: 1, 16: 1, 20: 1 };
  var opt = { scale: 0.5, eye: 0.02, lens: false, k1: 0.22, k2: 0.06, flipAvatar: false }; // flipAvatar: true bila avatar cermin tampak seperti tangan sisi yang sama
  var BASE = new THREE.Vector3(0, 0, 0.52);

  var renderer, scene, camera, rt, postScene, postCam, postMat;
  var hand, hand2, P = [], P2 = [];
  var vr = false, asp = 1.78, sid = null, act = null, last = null, info = null, hudKey = "";
  var hud = { mesh: null, cv: null, ctx: null, tex: null };
  var props = {}, tmp = new THREE.Vector3(), UP = new THREE.Vector3(0, 1, 0);
  var gyro = { on: false, got: false, yawOff: 0, dev: new THREE.Quaternion() }, drag = { yaw: 0, pitch: 0, down: false, x: 0, y: 0 };
  var headQ = new THREE.Quaternion(), tgtQ = new THREE.Quaternion(), size = new THREE.Vector2(), clockT = 0;
  var STATUS_BG = { ideal: "#137333", stiff: "#9A5B00", jerky: "#9A5B00", unstable: "#BA1A1A", idle: "#1E293B", ready: "#0F3D6E", paused: "#0F3D6E" };
  var paintColor = new THREE.Color(0xef5b62);
  var modelLoader = null;

  function mapPt(p, out) { out.set((p[0] - 0.5) * opt.scale * asp, -(p[1] - 0.5) * opt.scale, -p[2] * opt.scale * asp); return out; }

  // ------------------------------------------------------------------ init
  function init(canvas) {
    try { renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true }); } catch (e) { return false; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    scene = new THREE.Scene();
    scene.background = new THREE.Color(0xdce8ef);
    scene.fog = null;
    camera = new THREE.PerspectiveCamera(60, 1, 0.01, 50);
    camera.position.copy(BASE);
    scene.add(camera);
    scene.add(new THREE.AmbientLight(0xffffff, 0.8));
    var sun = new THREE.DirectionalLight(0xffffff, 0.9); sun.position.set(0.3, 0.6, 0.8); scene.add(sun);
    buildHand(); buildProps(); buildHud(); buildPost(); loadModels();
    resize();
    window.addEventListener("resize", resize);
    canvas.addEventListener("pointerdown", function (e) { drag.down = true; drag.x = e.clientX; drag.y = e.clientY; });
    window.addEventListener("pointerup", function () { drag.down = false; });
    window.addEventListener("pointermove", function (e) {
      if (!drag.down || gyro.on) return;
      drag.yaw = clamp(drag.yaw - (e.clientX - drag.x) * 0.004, -0.7, 0.7);
      drag.pitch = clamp(drag.pitch - (e.clientY - drag.y) * 0.004, -0.5, 0.5);
      drag.x = e.clientX; drag.y = e.clientY;
    });
    var prev = performance.now();
    (function loop(now) { requestAnimationFrame(loop); var dt = Math.min((now - prev) / 1000, 0.1); prev = now; clockT += dt; tick(dt); render(); })(prev);
    return true;
  }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  function normalizeModel(root, targetSize) {
    var box = new THREE.Box3().setFromObject(root);
    var size = box.getSize(new THREE.Vector3());
    var largest = Math.max(size.x, size.y, size.z) || 1;
    root.scale.multiplyScalar(targetSize / largest);
    box.setFromObject(root);
    var center = box.getCenter(new THREE.Vector3());
    root.position.sub(center);
  }

  function loadModels() {
    if (!THREE.GLTFLoader) return;
    modelLoader = new THREE.GLTFLoader();
    modelLoader.load("/static/models/View.glb", function (gltf) {
      var room = gltf.scene;
      var sky = null;
      room.updateMatrixWorld(true);
      room.traverse(function (child) {
        if (child.isMesh && child.name.indexOf("Sphere002") === 0) sky = child;
      });
      if (sky && sky.parent) sky.parent.remove(sky);
      var bounds = new THREE.Box3().setFromObject(room);
      var center = bounds.getCenter(new THREE.Vector3());
      var roomScale = 0.2;
      room.scale.setScalar(roomScale);
      room.position.set(
        -center.x * roomScale,
        -0.75 - bounds.min.y * roomScale,
        -center.z * roomScale
      );
      room.traverse(function (child) {
        if (!child.isMesh || !child.material) return;
        child.frustumCulled = false;
        var materials = Array.isArray(child.material) ? child.material : [child.material];
        materials.forEach(function (material) {
          material.side = THREE.DoubleSide;
        });
      });
      scene.add(room);
    }, undefined, function (error) { console.error("View.glb failed:", error); });
    modelLoader.load("/static/models/Easel.glb", function (gltf) {
      var easel = gltf.scene;
      normalizeModel(easel, 1.2);
      easel.position.set(0, -0.48, -0.45);
      easel.traverse(function (child) {
        if (child.isMesh) child.castShadow = false;
      });
      props.melukis.add(easel);
    }, undefined, function (error) { console.error("Easel.glb failed:", error); });
    modelLoader.load("/static/models/hand.glb", function (gltf) {
      gltf.scene.updateMatrixWorld(true);
      var source = null;
      gltf.scene.traverse(function (child) {
        if (!source && child.isMesh) source = child;
      });
      if (!source) {
        console.error("hand.glb contains no hand mesh.");
        return;
      }
      var geometry = source.geometry.clone().applyMatrix4(source.matrixWorld);
      geometry.applyMatrix4(new THREE.Matrix4().makeRotationX(Math.PI / 2));
      var bounds = new THREE.Box3().setFromBufferAttribute(geometry.attributes.position);
      var length = bounds.max.z - bounds.min.z;
      var center = bounds.getCenter(new THREE.Vector3());
      geometry.translate(-center.x, -center.y, -bounds.min.z);
      var material = source.material.clone();
      material.side = THREE.DoubleSide;
      var model = new THREE.Mesh(geometry, material);
      hand.add(model);
      hand.userData.model = model;
      var model2 = model.clone(true);
      hand2.add(model2);
      hand2.userData.model = model2;
      hand.userData.modelLength = hand2.userData.modelLength = length;
    });
  }

  function buildHand() {
    hand = new THREE.Group(); hand.visible = false; scene.add(hand);
    hand2 = new THREE.Group(); hand2.visible = false; scene.add(hand2);
    for (var i = 0; i < 21; i++) {
      P.push(new THREE.Vector3());
      P2.push(new THREE.Vector3());
    }
  }
  function updateHand(lm, second) {
    var ps = second ? P2 : P;
    for (var i = 0; i < 21; i++) mapPt(lm[i], ps[i]);
    var modelGroup = second ? hand2 : hand;
    var model = modelGroup.userData.model;
    if (!model) return;
    var forward = ps[12].clone().sub(ps[0]);
    var width = ps[5].clone().sub(ps[17]);
    if (forward.lengthSq() < 1e-8 || width.lengthSq() < 1e-8) return;
    var handLength = forward.length();
    forward.normalize();
    width.addScaledVector(forward, -width.dot(forward)).normalize();
    var normal = new THREE.Vector3().crossVectors(forward, width).normalize();
    width.crossVectors(normal, forward).normalize();
    var basis = new THREE.Matrix4().makeBasis(width, normal, forward);
    modelGroup.position.copy(ps[0]);
    model.quaternion.setFromRotationMatrix(basis);
    var modelScale = handLength / (modelGroup.userData.modelLength || 1);
    model.scale.setScalar(modelScale);
  }

  // ------------------------------------------------------------ aktivitas
  function mat(c, o) { o = o || {}; return new THREE.MeshStandardMaterial({ color: c, roughness: o.r == null ? 0.7 : o.r, metalness: o.m || 0, emissive: o.e || 0x000000 }); }

  function drawLandscape(g) {
    var sky = g.createLinearGradient(0, 0, 0, 384); sky.addColorStop(0, "#cfe8ff"); sky.addColorStop(1, "#fff4dc"); g.fillStyle = sky; g.fillRect(0, 0, 512, 384);
    g.fillStyle = "#ffe29a"; g.beginPath(); g.arc(400, 90, 34, 0, 6.3); g.fill();
    g.fillStyle = "#b9d7b0"; g.beginPath(); g.moveTo(0, 300); g.quadraticCurveTo(130, 210, 260, 290); g.quadraticCurveTo(380, 230, 512, 300); g.lineTo(512, 384); g.lineTo(0, 384); g.fill();
    g.fillStyle = "#8fbf8a"; g.beginPath(); g.moveTo(0, 340); g.quadraticCurveTo(200, 290, 512, 345); g.lineTo(512, 384); g.lineTo(0, 384); g.fill();
  }
  function landscapeTexture() {
    var c = document.createElement("canvas"); c.width = 512; c.height = 384; drawLandscape(c.getContext("2d"));
    return new THREE.CanvasTexture(c);
  }

  function buildProps() {
    // --- melukis
    var p = new THREE.Group(); props.melukis = p; scene.add(p);
    var paintTexture = landscapeTexture();
    var canvasMat = new THREE.MeshBasicMaterial({ map: paintTexture });
    p.userData.plane = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), canvasMat); p.userData.plane.position.set(0, 0.075, -0.012); p.userData.plane.renderOrder = -1; p.add(p.userData.plane);
    p.userData.paintTexture = paintTexture;
    p.userData.paintCanvas = paintTexture.image;
    p.userData.paintCtx = p.userData.paintCanvas.getContext("2d");
    p.userData.lastPaint = null;
    p.userData.guideKey = ""; p.userData.guide = null;
    var N = 900, pos = new Float32Array(N * 3), col = new Float32Array(N * 3), geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3)); geo.setAttribute("color", new THREE.BufferAttribute(col, 3)); geo.setDrawRange(0, 0);
    p.userData.trail = new THREE.Points(geo, new THREE.PointsMaterial({ size: 0.011, vertexColors: true, sizeAttenuation: true }));
    p.userData.trail.frustumCulled = false; p.userData.n = 0; p.add(p.userData.trail);
    var brush = new THREE.Group();
    var handle = new THREE.Mesh(new THREE.CylinderGeometry(0.004, 0.0055, 0.16, 10), mat(0x8a5a2b)); handle.position.y = -0.09; brush.add(handle);
    var tip = new THREE.Mesh(new THREE.ConeGeometry(0.0075, 0.03, 10), mat(0xef5b62)); tip.position.y = 0.012; brush.add(tip);
    p.userData.brush = brush; p.userData.brushTip = tip; p.add(brush);

    // --- balok: kotak bersekat, lima balok. Posisi dan skor dari server (balok.py); VR hanya menggambar.
    var b = new THREE.Group(); props.balok = b; scene.add(b);
    var bu = b.userData; bu.blocks = [];
    bu.floor = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), mat(0x334155)); b.add(bu.floor);
    bu.divider = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), mat(0xe2e8f0, { r: 0.5 })); b.add(bu.divider);
    var colors = [0xef6b5e, 0xf0b34a, 0x3cc8c0, 0x6aa9ff, 0xb68cff];
    for (var k = 0; k < 5; k++) {
      var bl = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), mat(colors[k], { r: 0.45 })); bl.visible = false; b.add(bl); bu.blocks.push(bl);
    }
    // --- koin ke celengan: nampan, celengan bersaku slot, koin. Posisi dan skor dari server (koin.py).
    var kg = new THREE.Group(); props.koin = kg; scene.add(kg);
    var ku = kg.userData; ku.coins = []; ku.fxAt = 0;
    ku.tray = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), mat(0x8a6a4a)); kg.add(ku.tray);
    ku.bank = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), mat(0xf29aa8, { r: 0.5 })); kg.add(ku.bank);
    ku.slot = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial({ color: 0x3a1f26 })); kg.add(ku.slot);
    for (var q = 0; q < 10; q++) {
      var cn = new THREE.Mesh(new THREE.CylinderGeometry(0.5, 0.5, 0.18, 28), mat(0xf5c542, { r: 0.3, m: 0.6 })); cn.rotation.x = Math.PI / 2;
      var cg = new THREE.Group(); cg.add(cn); cg.visible = false; cg.userData.mesh = cn; kg.add(cg); ku.coins.push(cg);
    }
    // --- terapi cermin: meja, garis cermin, dua avatar (hand/hand2), titik target, kenop, bola
    var mg = new THREE.Group(); props.mirror = mg; scene.add(mg);
    var mtable = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.02, 0.3), mat(0x8a6a4a)); mtable.position.set(0, -0.21, 0); mg.add(mtable);
    var mline = new THREE.Mesh(new THREE.BoxGeometry(0.004, 0.012, 0.3), mat(0xffffff, { e: 0x335577 })); mline.position.set(0, -0.198, 0); mg.add(mline);
    var mu = mg.userData; mu.targets = []; mu.knobs = []; mu.balls = []; mu.goals = []; mu.cardT = -1;
    var cc = document.createElement("canvas"); cc.width = 640; cc.height = 240; mu.cardCtx = cc.getContext("2d");
    mu.cardTex = new THREE.CanvasTexture(cc);
    mu.card = new THREE.Mesh(new THREE.PlaneGeometry(0.32, 0.12), new THREE.MeshBasicMaterial({ map: mu.cardTex, transparent: true, depthWrite: false }));
    mu.card.position.set(0, 0.18, -0.03); mu.card.renderOrder = 5; mg.add(mu.card);
    for (var mi = 0; mi < 2; mi++) {
      var tg = new THREE.Group();
      tg.add(new THREE.Mesh(new THREE.SphereGeometry(0.026, 20, 20), new THREE.MeshBasicMaterial({ color: 0xe4474b })));
      var ring = new THREE.Mesh(new THREE.RingGeometry(0.034, 0.04, 28), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.85, side: THREE.DoubleSide })); tg.add(ring);
      tg.visible = false; mg.add(tg); mu.targets.push(tg);
      var kn = new THREE.Group();
      var kb = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.026, 28), mat(0x1f2a44, { r: 0.5 })); kb.rotation.x = Math.PI / 2; kn.add(kb);
      var kt = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.042, 0.008), mat(0xffffff)); kt.position.set(0, 0.026, 0.016); kn.add(kt);
      kn.visible = false; mg.add(kn); mu.knobs.push(kn);
      var bl2 = new THREE.Mesh(new THREE.SphereGeometry(0.035, 20, 20), new THREE.MeshStandardMaterial({ color: 0xef6b5e, roughness: 0.6, transparent: true, opacity: 0.8 })); bl2.visible = false; mg.add(bl2); mu.balls.push(bl2);
      var gl2 = new THREE.Group();
      gl2.add(new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.006, 0.006), new THREE.MeshBasicMaterial({ color: 0x3cc8c0 })));
      var cone = new THREE.Mesh(new THREE.ConeGeometry(0.014, 0.03, 16), new THREE.MeshBasicMaterial({ color: 0x3cc8c0 })); cone.position.set(0, -0.026, 0); cone.rotation.x = Math.PI; gl2.add(cone);
      gl2.visible = false; mg.add(gl2); mu.goals.push(gl2);
    }
    Object.keys(props).forEach(function (k2) { props[k2].visible = false; });
  }

  function showActivity(a) {
    act = a;
    Object.keys(props).forEach(function (k) { props[k].visible = k === a; });
  }
  function clearPaint() {
    var u = props.melukis.userData;
    u.n = 0; u.trail.geometry.setDrawRange(0, 0); u.lastPaint = null;
    drawLandscape(u.paintCtx); u.paintTexture.needsUpdate = true;
  }
  function resetActivity() {
    clearPaint();
  }

  var C_GOOD = new THREE.Color(0x3cc8c0), C_WARN = new THREE.Color(0xf0b34a), C_BAD = new THREE.Color(0xef6b5e);
  function updateMelukis(d) {
    var p = props.melukis, u = p.userData;
    u.brushTip.material.color.copy(paintColor);
    var rg = d.paint && d.paint.region;
    if (rg) {   // kanvas mengikuti wilayah lukis dari server (sama dengan garis panduan)
      u.plane.scale.set(rg[2] * opt.scale * asp, rg[3] * opt.scale, 1);
      u.plane.position.set((rg[0] - 0.5) * opt.scale * asp, -(rg[1] - 0.5) * opt.scale, -0.012);
    } else {
      u.plane.scale.set(opt.scale * 0.46, opt.scale * 0.58, 1);
      u.plane.position.set(0, 0.075, -0.012);
    }
    if (d.paint && d.paint.stage !== u.stage) { u.stage = d.paint.stage; clearPaint(); }
    var gl = d.guide ? d.guide.length : 0;
    var key = d.guide ? (u.stage || "") + "|" + gl + "|" + d.guide[0].join(",") + "|" + d.guide[gl >> 2].join(",") + "|" + asp.toFixed(2) + "|" + opt.scale : "";
    if (key !== u.guideKey) {
      u.guideKey = key;
      if (u.guide) { p.remove(u.guide); u.guide.geometry.dispose(); u.guide = null; }
      if (d.guide) {
        var pts = d.guide.map(function (q) { return new THREE.Vector3((q[0] - 0.5) * opt.scale * asp, -(q[1] - 0.5) * opt.scale, 0.001); });
        u.guide = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts, false, "centripetal"), gl * 4, 0.0032, 6), new THREE.MeshBasicMaterial({ color: 0x0284c7 }));
        p.add(u.guide);
      }
    }
    if (!d.tracking) { u.brush.visible = false; u.lastPaint = null; return; }
    u.brush.visible = true;
    var tip = P[8], dir = tmp.subVectors(P[8], P[7]).normalize();
    u.brush.position.copy(tip); u.brush.quaternion.setFromUnitVectors(UP, dir);
    var running = d.session && d.session.state === "running";
    if (running) {
      var n = u.n, pos = u.trail.geometry.attributes.position, col = u.trail.geometry.attributes.color;
      var x = tip.x, y = tip.y;
      if (n === 0 || Math.hypot(x - pos.array[(n - 1) * 3], y - pos.array[(n - 1) * 3 + 1]) > 0.004) {
        if (n >= 900) { n = 0; }
        var c = paintColor;
        pos.setXYZ(n, x, y, 0.003); col.setXYZ(n, c.r, c.g, c.b); u.n = n + 1;
        pos.needsUpdate = true; col.needsUpdate = true; u.trail.geometry.setDrawRange(0, u.n);
        var canvas = u.paintCanvas, ctx = u.paintCtx;
        var px = ((x - u.plane.position.x) / u.plane.scale.x + 0.5) * canvas.width;
        var py = (0.5 - (y - u.plane.position.y) / u.plane.scale.y) * canvas.height;
        ctx.strokeStyle = "#" + paintColor.getHexString();
        ctx.fillStyle = ctx.strokeStyle;
        ctx.lineWidth = Math.max(3, 0.012 / u.plane.scale.x * canvas.width);
        ctx.lineCap = "round"; ctx.lineJoin = "round";
        if (u.lastPaint) {
          ctx.beginPath(); ctx.moveTo(u.lastPaint.x, u.lastPaint.y); ctx.lineTo(px, py); ctx.stroke();
        } else {
          ctx.beginPath(); ctx.arc(px, py, ctx.lineWidth / 2, 0, Math.PI * 2); ctx.fill();
        }
        u.lastPaint = { x: px, y: py };
        u.paintTexture.needsUpdate = true;
      }
    } else { u.lastPaint = null; }
  }

  // posisi server (0-1 gambar) -> dunia VR; ukuran server (lebar gambar) -> dunia VR
  function vx(nx) { return (nx - 0.5) * opt.scale * asp; }
  function vy(ny) { return -(ny - 0.5) * opt.scale; }
  function vs(w) { return w * opt.scale * asp; }
  function beep() {
    try {
      var A = window.AudioContext || window.webkitAudioContext; if (!A) return;
      if (!beep.ctx) beep.ctx = new A();
      var c = beep.ctx, o = c.createOscillator(), g = c.createGain(); o.type = "triangle"; o.frequency.value = 1320;
      g.gain.setValueAtTime(0.0001, c.currentTime); g.gain.exponentialRampToValueAtTime(0.25, c.currentTime + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, c.currentTime + 0.25);
      o.connect(g); g.connect(c.destination); o.start(); o.stop(c.currentTime + 0.3);
    } catch (e) { /* bunyi opsional */ }
  }

  function updateBalok(d) {
    var u = props.balok.userData, bk = d.balok;
    if (!bk) { u.blocks.forEach(function (m) { m.visible = false; }); return; }
    var S = vs(bk.size), bx = bk.box, W = vs(2 * bx.half_w), D = S * 1.3;
    u.floor.scale.set(W, S * 0.25, D); u.floor.position.set(vx(bx.cx), vy(bx.floor) - S * 0.125, 0);
    var dh = Math.max(0.001, (bx.floor - bx.top) * opt.scale);
    u.divider.scale.set(vs(bx.div_w), dh, D); u.divider.position.set(vx(bx.cx), vy(bx.floor) + dh / 2, 0);
    u.blocks.forEach(function (m, i) {
      var b = bk.blocks[i]; if (!b) { m.visible = false; return; }
      m.visible = true; m.scale.setScalar(S * 0.98);
      m.position.set(vx(b.x), vy(b.y), b.held ? 0.02 : 0);
      m.material.emissive.setHex(b.held ? 0x444444 : 0x000000);
    });
  }

  function updateKoin(d) {
    var u = props.koin.userData, kn = d.koin;
    if (!kn) { u.coins.forEach(function (g) { g.visible = false; }); return; }
    var S = vs(kn.size), bk = kn.bank, tr = kn.tray, D = S * 1.6;
    u.tray.scale.set(vs(2 * tr.half_w), S * 0.2, D); u.tray.position.set(vx(tr.cx), vy(tr.floor) - S * 0.1, 0);
    var bh = Math.max(0.001, (bk.floor - bk.top) * opt.scale), bw = vs(2 * bk.half_w);
    u.bank.scale.set(bw, bh, D); u.bank.position.set(vx(bk.cx), vy(bk.floor) + bh / 2, 0);
    u.slot.scale.set(vs(bk.slot_w), S * 0.12, D * 1.02); u.slot.position.set(vx(bk.cx), vy(bk.top) + 0.002, 0);
    u.coins.forEach(function (g, i) {
      var c = kn.coins[i]; if (!c) { g.visible = false; return; }
      g.visible = true; g.scale.setScalar(S);
      g.position.set(vx(c.x), vy(c.y), c.held ? 0.03 : 0);
      g.userData.mesh.material.emissive.setHex(c.held ? 0x554400 : 0x000000);
    });
    if (kn.fx && kn.fx.length && clockT - u.fxAt > 0.15) { u.fxAt = clockT; beep(); }
  }

  function rrect(g, x, y, w, h, r) { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
  function wrapText(g, text, x, y, maxW, lh) {
    var words = String(text).split(" "), line = "";
    words.forEach(function (w) { var t2 = line ? line + " " + w : w; if (g.measureText(t2).width > maxW && line) { g.fillText(line, x, y); y += lh; line = w; } else line = t2; });
    if (line) g.fillText(line, x, y);
  }
  var SKIN = "#f3c7a4", SKIN_S = "#b07a55";
  var BL = "#2563eb";
  function skinStyle(g) { var gr = g.createLinearGradient(0, 10, 0, 100); gr.addColorStop(0, "#fadbc2"); gr.addColorStop(1, "#edb48e"); g.fillStyle = gr; g.strokeStyle = "#c58b6a"; g.lineWidth = 1.6; }
  function fs(g) { g.fill(); g.stroke(); }
  function rotAt(g, a, x, y) { g.translate(x, y); g.rotate(a * Math.PI / 180); g.translate(-x, -y); }
  function poly(g, pts, col) { g.fillStyle = col; g.strokeStyle = col; g.lineWidth = 1.5; g.beginPath(); g.moveTo(pts[0], pts[1]); g.lineTo(pts[2], pts[3]); g.lineTo(pts[4], pts[5]); g.closePath(); g.fill(); g.stroke(); }
  function tickL(g, x1, y1, x2, y2, col) { g.strokeStyle = col || BL; g.lineWidth = 2.6; g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); }
  function curveArrow(g, d) { g.strokeStyle = BL; g.lineWidth = 5; g.beginPath(); g.moveTo(d[0], d[1]); g.quadraticCurveTo(d[2], d[3], d[4], d[5]); g.stroke(); }
  // sama dengan kartu SVG di halaman laptop (koordinat viewBox 160x120)
  function drawGlyph(g, t, T) {
    var s = 0.5 - 0.5 * Math.cos(T * 2.0944), p = (T % 3) / 3, i;
    var rg = g.createRadialGradient(80, 64, 4, 80, 64, 54); rg.addColorStop(0, "rgba(201,220,247,.95)"); rg.addColorStop(0.75, "rgba(221,233,250,.6)"); rg.addColorStop(1, "rgba(221,233,250,0)");
    g.fillStyle = rg; g.beginPath(); g.arc(80, 64, 54, 0, 6.3); g.fill();
    if (t === "buka_tutup") {
      var ao = p < 0.4 ? 1 : p < 0.5 ? 1 - (p - 0.4) / 0.1 : p < 0.9 ? 0 : (p - 0.9) / 0.1;
      g.globalAlpha = ao; skinStyle(g);
      var fr = [[57, 22, 11, 42, -9, 62], [69, 15, 11, 48, 0, 0], [81, 19, 11, 44, 7, 86], [93, 29, 10, 36, 15, 98]];
      fr.forEach(function (f) { g.save(); if (f[4]) rotAt(g, f[4], f[5], 62); rrect(g, f[0], f[1], f[2], f[3], f[2] / 2); fs(g); g.restore(); });
      g.save(); rotAt(g, -38, 66, 68); rrect(g, 39, 58, 30, 12, 6); fs(g); g.restore(); rrect(g, 57, 48, 46, 42, 17); fs(g);
      g.globalAlpha = 1 - ao; skinStyle(g); rrect(g, 55, 46, 50, 46, 19); fs(g);
      [[64, 49], [76, 46], [88, 46], [98, 50]].forEach(function (k) { g.beginPath(); g.arc(k[0], k[1], 8, 0, 6.3); fs(g); });
      rrect(g, 58, 68, 32, 13, 6.5); fs(g); g.globalAlpha = 1;
      tickL(g, 36, 40, 43, 44); tickL(g, 32, 52, 40, 53); tickL(g, 40, 29, 44, 36);
      curveArrow(g, [123, 40, 139, 64, 123, 88]); poly(g, [115, 46, 129, 45, 121, 33], BL); poly(g, [115, 84, 129, 85, 121, 96], BL);
    } else if (t === "angkat") {
      g.save(); rotAt(g, 18 - 36 * s, 32, 72); skinStyle(g);
      g.beginPath(); g.moveTo(38, 62); g.lineTo(108, 56); g.quadraticCurveTo(122, 57, 124, 67); g.quadraticCurveTo(122, 78, 108, 79); g.lineTo(38, 84); g.closePath(); fs(g);
      g.beginPath(); g.moveTo(104, 58); g.quadraticCurveTo(132, 56, 136, 66); g.quadraticCurveTo(132, 74, 108, 76); fs(g);
      g.fillStyle = "#3b5ba9"; g.strokeStyle = "#2a428a"; rrect(g, 12, 58, 26, 30, 5); fs(g); g.restore();
      g.strokeStyle = BL; g.lineWidth = 5; g.beginPath(); g.moveTo(146, 30); g.lineTo(146, 100); g.stroke();
      poly(g, [137, 38, 155, 38, 146, 22], BL); poly(g, [137, 92, 155, 92, 146, 108], BL);
    } else if (t === "titik") {
      g.fillStyle = "#e4474b"; g.beginPath(); g.arc(58, 36, p > 0.4 && p < 0.6 ? 19 : 15, 0, 6.3); g.fill();
      tickL(g, 80, 22, 85, 17, "#e4474b"); tickL(g, 84, 32, 91, 30, "#e4474b"); tickL(g, 76, 14, 78, 7, "#e4474b");
      g.save(); g.translate(16 * (1 - s), 24 * (1 - s)); skinStyle(g);
      g.save(); rotAt(g, -24, 72, 98); rrect(g, 66, 52, 13, 46, 6.5); fs(g); g.restore();
      rrect(g, 62, 82, 46, 40, 16); fs(g); rrect(g, 76, 76, 12, 22, 6); fs(g); rrect(g, 86, 78, 12, 22, 6); fs(g); g.restore();
    } else {
      g.fillStyle = "#16224a"; g.beginPath(); g.ellipse(80, 96, 36, 13, 0, 0, 6.3); g.fill();
      g.fillStyle = "#1e2f57"; g.fillRect(44, 68, 72, 28);
      g.fillStyle = "#3e56a8"; g.beginPath(); g.ellipse(80, 68, 36, 13, 0, 0, 6.3); g.fill();
      g.save(); g.translate(80, 68); g.scale(1, 0.36); g.rotate((-40 + 80 * s) * Math.PI / 180); g.fillStyle = "#fff"; rrect(g, -3.5, -34, 7, 30, 3); g.fill(); g.restore();
      curveArrow(g, [42, 50, 80, 12, 118, 50]); poly(g, [33, 54, 49, 57, 40, 40], BL); poly(g, [127, 54, 111, 57, 120, 40], BL);
    }
  }
  function drawTaskCard(m) {   // kartu contoh gerakan (a)-(d), animasi memeragakan gerakan yang diminta
    var u = props.mirror.userData, g = u.cardCtx, s = 0.5 + 0.5 * Math.sin(clockT * 2.2), t = m ? m.task : "buka_tutup", i;
    g.clearRect(0, 0, 640, 240);
    g.fillStyle = "rgba(15,23,42,0.88)"; rrect(g, 4, 4, 632, 232, 22); g.fill();
    g.fillStyle = "#1d4ed8"; rrect(g, 80, 12, 480, 46, 23); g.fill();
    g.fillStyle = "#fff"; g.font = "700 28px sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
    g.fillText(m ? "(" + m.task_letter + ") " + m.task_nama : "Terapi cermin", 320, 36);
    g.save(); g.translate(128, 152); g.scale(1.2, 1.2); g.translate(-80, -62); g.lineCap = "round"; g.lineJoin = "round";
    drawGlyph(g, t, clockT);
    g.restore();
    g.fillStyle = "#e2e8f0"; g.font = "500 22px sans-serif"; g.textAlign = "left"; g.textBaseline = "alphabetic";
    wrapText(g, m ? m.instruksi : "Gerakkan sisi sehat; avatar cermin menirukan.", 250, 96, 366, 28);
    g.font = "600 19px sans-serif";
    if (m && m.notice) { g.fillStyle = "#fbbf24"; g.fillText(m.notice, 250, 214); }
    else if (m) { g.fillStyle = "#94a3b8"; g.fillText("Tugas " + m.task_reps + "/" + m.reps_per_task + "  ·  Poin " + m.points + "  ·  Bintang " + m.stars, 250, 214); }
    u.cardTex.needsUpdate = true;
  }
  var lastMirror = null;
  function updateMirror(d) {
    var u = props.mirror.userData, m = d.mirror; lastMirror = m;
    if (clockT - u.cardT > 0.1) { u.cardT = clockT; drawTaskCard(m); }
    var show = !!(d.tracking && m && m.healthy_found);
    hand.visible = show; hand2.visible = show;
    ["targets", "knobs", "balls", "goals"].forEach(function (k) { u[k].forEach(function (o) { o.visible = false; }); });
    if (!show) return;
    // d.landmarks = tangan sisi sehat (server). Avatar = bayangan cermin terhadap garis tengah m.mid.
    updateHand(d.landmarks, false);
    var mid = m.mid == null ? 0.5 : m.mid;
    updateHand(d.landmarks.map(function (q) { return [2 * mid - q[0], q[1], q[2]]; }), true);
    var model2 = hand2.userData.model; if (model2 && opt.flipAvatar) model2.scale.x *= -1;
    var sides = [P, P2], t = m.task, i, c;
    if (t === "buka_tutup") {
      for (i = 0; i < 2; i++) { c = sides[i][9]; u.balls[i].position.set(c.x, c.y, c.z + 0.02); u.balls[i].scale.setScalar(1 - 0.4 * (m.closure || 0)); u.balls[i].visible = true; }
    } else if (t === "angkat" && m.goal_y != null) {
      for (i = 0; i < 2; i++) { u.goals[i].position.set(sides[i][0].x, -(m.goal_y - 0.5) * opt.scale, 0); u.goals[i].visible = true; }
    } else if (t === "titik" && m.target) {
      var pulse = 1 + 0.12 * Math.sin(clockT * 5), tp = [m.target, m.target_m || m.target];
      for (i = 0; i < 2; i++) { u.targets[i].position.set((tp[i][0] - 0.5) * opt.scale * asp, -(tp[i][1] - 0.5) * opt.scale, 0.01); u.targets[i].scale.setScalar(pulse); u.targets[i].visible = true; }
    } else if (t === "kenop") {
      for (i = 0; i < 2; i++) { c = sides[i][9]; u.knobs[i].position.set(c.x, c.y, c.z + 0.025); u.knobs[i].rotation.z = (i ? 1 : -1) * (m.knob_deg || 0) * Math.PI / 180; u.knobs[i].visible = true; }
    }
  }

  // ------------------------------------------------------------------ HUD 3D
  function buildHud() {
    hud.cv = document.createElement("canvas"); hud.cv.width = 640; hud.cv.height = 280; hud.ctx = hud.cv.getContext("2d");
    hud.tex = new THREE.CanvasTexture(hud.cv);
    hud.mesh = new THREE.Mesh(new THREE.PlaneGeometry(0.4, 0.175), new THREE.MeshBasicMaterial({ map: hud.tex, transparent: true, depthTest: false }));
    hud.mesh.position.set(0, 0.17, -0.55); hud.mesh.renderOrder = 10; hud.mesh.visible = false; camera.add(hud.mesh);
  }
  function fmt(s) { s = Math.round(s); var m = Math.floor(s / 60), r = s % 60; return (m < 10 ? "0" : "") + m + ":" + (r < 10 ? "0" : "") + r; }
  function drawHud() {
    if (!info) return;
    var key = [info.status, info.title, info.sub, info.reps, info.target, Math.round(info.elapsed || 0), info.state, info.message].join("|");
    if (key === hudKey) return; hudKey = key;
    var g = hud.ctx, W = 640, H = 280;
    g.clearRect(0, 0, W, H);
    g.fillStyle = STATUS_BG[info.status] || "#1E293B"; g.globalAlpha = 0.9;
    g.beginPath(); (g.roundRect ? g.roundRect(0, 0, W, H, 36) : g.rect(0, 0, W, H)); g.fill(); g.globalAlpha = 1;
    g.fillStyle = "#fff"; g.textAlign = "center"; g.textBaseline = "middle";
    var title = info.message || info.title || "", fs = 44; g.font = "800 " + fs + "px Mulish, system-ui, sans-serif";
    while (g.measureText(title).width > W - 50 && fs > 24) { fs -= 2; g.font = "800 " + fs + "px Mulish, system-ui, sans-serif"; }
    g.fillText(title, W / 2, 78);
    g.font = "500 26px 'Instrument Sans', system-ui, sans-serif"; g.globalAlpha = 0.92;
    var sub = info.message ? "" : (info.sub || ""); g.fillText(sub.length > 52 ? sub.slice(0, 50) + "…" : sub, W / 2, 140); g.globalAlpha = 1;
    g.font = "600 32px 'Source Code Pro', monospace";
    if (info.target) g.fillText("Rep " + info.reps + "/" + info.target + "   " + fmt(info.elapsed || 0), W / 2, 214);
    hud.tex.needsUpdate = true;
  }

  // ------------------------------------------------------------- post (lensa)
  function buildPost() {
    rt = new THREE.WebGLRenderTarget(2, 2, { minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter });
    postScene = new THREE.Scene(); postCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    postMat = new THREE.ShaderMaterial({
      uniforms: { tex: { value: rt.texture }, k1: { value: opt.k1 }, k2: { value: opt.k2 } },
      vertexShader: "varying vec2 vUv; void main(){ vUv=uv; gl_Position=vec4(position.xy,0.0,1.0); }",
      fragmentShader: "uniform sampler2D tex; uniform float k1; uniform float k2; varying vec2 vUv;" +
        "void main(){ vec2 p=(vUv-0.5)*2.0; float r2=dot(p,p); vec2 q=p*(1.0+k1*r2+k2*r2*r2); vec2 uv=q*0.5+0.5;" +
        "if(uv.x<0.0||uv.x>1.0||uv.y<0.0||uv.y>1.0){ gl_FragColor=vec4(0.0,0.0,0.0,1.0); } else { gl_FragColor=texture2D(tex,uv); } }",
      depthTest: false, depthWrite: false
    });
    postScene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), postMat));
  }

  // -------------------------------------------------------------- render
  function resize() {
    renderer.setSize(window.innerWidth, window.innerHeight, false);
    var db = renderer.getDrawingBufferSize(size);
    rt.setSize(Math.max(2, Math.floor(db.x / 2)), Math.max(2, db.y));
  }

  function headTarget() {
    if (gyro.on && gyro.got) {
      var yaw = new THREE.Quaternion().setFromAxisAngle(UP, gyro.yawOff);
      return tgtQ.copy(yaw).multiply(gyro.dev);
    }
    return tgtQ.setFromEuler(new THREE.Euler(drag.pitch, drag.yaw, 0, "YXZ"));
  }

  function tick(dt) {
    headQ.slerp(headTarget(), gyro.on ? 0.4 : 0.25);
    if (act === "mirror" && props.mirror.visible) { var mu2 = props.mirror.userData; if (clockT - mu2.cardT > 0.1) { mu2.cardT = clockT; drawTaskCard(lastMirror); } }
    if (info && vr) drawHud();
  }

  function renderEye(x, w, h, offset) {
    camera.quaternion.copy(headQ);
    var right = tmp.set(1, 0, 0).applyQuaternion(headQ);
    camera.position.copy(BASE).addScaledVector(right, offset);
    camera.aspect = w / h; camera.updateProjectionMatrix();
    if (opt.lens) {
      renderer.setRenderTarget(rt); renderer.setScissorTest(false); renderer.clear(); renderer.render(scene, camera); renderer.setRenderTarget(null);
      postMat.uniforms.k1.value = opt.k1; postMat.uniforms.k2.value = opt.k2;
      renderer.setViewport(x, 0, w, h); renderer.setScissor(x, 0, w, h); renderer.setScissorTest(true);
      renderer.render(postScene, postCam);
    } else {
      renderer.setViewport(x, 0, w, h); renderer.setScissor(x, 0, w, h); renderer.setScissorTest(true);
      renderer.render(scene, camera);
    }
  }

  function render() {
    renderer.getSize(size);
    var w = size.x, h = size.y;
    hud.mesh.visible = vr;
    renderer.setScissorTest(false); renderer.setViewport(0, 0, w, h); renderer.clear();
    if (!vr) {
      camera.quaternion.copy(headQ); camera.position.copy(BASE);
      camera.aspect = w / h; camera.updateProjectionMatrix(); renderer.setScissorTest(false);
      renderer.render(scene, camera);
    } else {
      renderEye(0, w / 2, h, -opt.eye);
      renderEye(w / 2, w / 2, h, opt.eye);
    }
  }

  // --------------------------------------------------------------- publik
  function update(d) {
    last = d;
    var s = d.session || {};
    if (s.sid !== sid) { sid = s.sid; resetActivity(); }
    if (s.activity && s.activity !== act) showActivity(s.activity);
    asp = d.aspect || 1.78;
    var ev = d.eval || {};
    info = { status: ev.status || "idle", title: ev.title, sub: ev.sub, reps: s.reps || 0, target: s.target_rep, elapsed: s.elapsed || 0, state: s.state,
      message: d.tracking ? "" : (ev.title || "Tangan belum terdeteksi") };
    if (act === "mirror") { updateMirror(d); return; }
    if (d.tracking) {
      var detectedHands = d.hands && d.hands.length ? d.hands : [d];
      hand.visible = detectedHands.length > 0;
      hand2.visible = detectedHands.length > 1;
      if (detectedHands[0]) updateHand(detectedHands[0].landmarks, false);
      if (detectedHands[1]) updateHand(detectedHands[1].landmarks, true);
      if (act === "melukis") updateMelukis(d);
      if (act === "balok") updateBalok(d);
      if (act === "koin") updateKoin(d);
    } else {
      hand.visible = false;
      hand2.visible = false;
      if (act === "melukis") updateMelukis(d);
      if (act === "balok") updateBalok(d);
      if (act === "koin") updateKoin(d);
    }
  }

  function onOri(e) {
    if (e.alpha == null || e.beta == null) return;
    var orient = ((screen.orientation && screen.orientation.angle) || window.orientation || 0) * Math.PI / 180, d2r = Math.PI / 180;
    var eu = new THREE.Euler(e.beta * d2r, e.alpha * d2r, -e.gamma * d2r, "YXZ"), q = new THREE.Quaternion().setFromEuler(eu);
    q.multiply(new THREE.Quaternion(-Math.SQRT1_2, 0, 0, Math.SQRT1_2));
    q.multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), -orient));
    gyro.dev.copy(q);
    if (!gyro.got) { gyro.got = true; recenter(); }
  }
  function recenter() {
    if (!gyro.got) { drag.yaw = 0; drag.pitch = 0; return; }
    var e = new THREE.Euler().setFromQuaternion(gyro.dev, "YXZ"); gyro.yawOff = -e.y;
  }
  function enableGyro() {
    return new Promise(function (res) {
      if (!window.isSecureContext) { res("insecure"); return; }
      if (!("DeviceOrientationEvent" in window)) { res("unsupported"); return; }
      function go() { window.addEventListener("deviceorientation", onOri, true); gyro.on = true; res("ok"); }
      if (typeof DeviceOrientationEvent.requestPermission === "function") {
        DeviceOrientationEvent.requestPermission().then(function (s) { if (s === "granted") go(); else res("denied"); }).catch(function () { res("denied"); });
      } else go();
    });
  }
  function disableGyro() { window.removeEventListener("deviceorientation", onOri, true); gyro.on = false; gyro.got = false; }

  return {
    init: init,
    update: update,
    setPaintColor: function (color) { paintColor.set(color); },
    setVR: function (on) { vr = !!on; hudKey = ""; },
    isVR: function () { return vr; },
    enableGyro: enableGyro, disableGyro: disableGyro, recenter: recenter,
    gyroActive: function () { return gyro.on && gyro.got; },
    setOptions: function (o) { for (var k in o) if (k in opt) opt[k] = o[k]; if (postMat) { postMat.uniforms.k1.value = opt.k1; postMat.uniforms.k2.value = opt.k2; } },
    getOptions: function () { return JSON.parse(JSON.stringify(opt)); }
  };
})();
