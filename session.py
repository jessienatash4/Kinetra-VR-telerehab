"""
session.py - mesin status sesi latihan (siap -> berjalan -> jeda -> selesai) di sisi laptop.

Dipanggil dari thread pekerja di server.py: satu panggilan process() per frame kamera.
"""
import time

import reporting
from mirror import MirrorEngine
from paint import PaintEngine, guide_points
from balok import BalokEngine
from koin import KoinEngine
from evaluator import ACTIVITIES, GENERIC, LiveEvaluator, SessionRecorder

STATES = ("ready", "running", "paused", "finished")


class SessionManager:
    def __init__(self, cfg, tracker):
        self.cfg = cfg
        self.tracker = tracker
        self.ev = LiveEvaluator(cfg)
        self.mirror = MirrorEngine(cfg)
        self.paint = PaintEngine(cfg)
        self.balok = BalokEngine(cfg)
        self.koin = KoinEngine(cfg)
        self.activity = "melukis"
        self.patient = ""
        self.tolerance = float(cfg["targets"]["flex_pct"])
        self.state = "ready"
        self.sid = 0                # naik tiap sesi baru; dipakai tampilan HP untuk mereset adegan
        self.elapsed = 0.0
        self.calib = None
        self.rec = None
        self.started = None
        self.last_t = None
        self.last_record = None
        self.raw = None
        self.events = []            # pesan untuk semua klien (dikuras server)
        self.last_payload = None

    # ------------------------------------------------------------ perintah
    def command(self, c):
        name = c.get("cmd")
        if name == "set_activity" and self.state in ("ready", "finished") and c.get("activity") in ACTIVITIES:
            self.activity = c["activity"]
            self.state = "ready"
            self.sid += 1
        elif name == "set_tolerance":
            self.tolerance = max(10.0, min(100.0, float(c.get("value", self.tolerance))))
        elif name == "set_patient":
            self.patient = str(c.get("value", ""))[:60]
        elif name == "start" and self.state in ("ready", "finished"):
            self._start()
        elif name == "pause" and self.state == "running":
            self.state = "paused"
        elif name == "resume" and self.state == "paused":
            self.state = "running"
            self.last_t = None
        elif name == "stop" and self.state in ("running", "paused"):
            self._finish(auto=False)
        elif name == "recalibrate":
            self.calib = None
            self.mirror.recalibrate()
        elif name == "reset_reps":
            self.tracker.reset_reps()
            self.mirror.reset()
            self.paint.reset()
            self.balok.reset()
            self.koin.reset()
        elif name == "paint_cfg" and self.state != "running":
            self.paint.configure(stage=c.get("stage"))
        elif name == "balok_cfg" and self.state != "running":
            self.balok.configure(size=c.get("size"), divider=c.get("divider"))
        elif name == "koin_cfg" and self.state != "running":
            self.koin.configure(size=c.get("size"), slot=c.get("slot"))
        elif name == "mirror_cfg":
            live = self.state in ("running", "paused")
            self.mirror.configure(side=None if live else c.get("side"), tempo=c.get("tempo"), task=c.get("task"))
        elif name == "raw_start" and self.raw is None:
            self.raw = reporting.RawRecorder(c.get("label", "rekaman"))
        elif name == "raw_stop" and self.raw is not None:
            path = self.raw.close()
            self.events.append({"type": "event", "event": "raw_saved", "nama": path.name, "frames": self.raw.n})
            self.raw = None
        elif name == "demo_mode" and getattr(self.tracker, "demo", False):
            self.tracker.demo_mode = "patah" if c.get("value") == "patah" else "ideal"
        elif name == "dismiss":
            if self.state == "finished":
                self.state = "ready"

    def _start(self):
        self.ev.reset()
        self.tracker.reset_reps()
        self.mirror.reset()
        self.paint.reset()
        self.balok.reset()
        self.koin.reset()
        self.rec = SessionRecorder(self.activity)
        self.calib = None
        self.elapsed = 0.0
        self.started = time.time()
        self.last_t = None
        self.last_record = None
        self.sid += 1
        self.state = "running"

    def _finish(self, auto):
        a = ACTIVITIES[self.activity]
        summary = self.rec.summary(self.elapsed, self._reps()) if self.rec else None
        if summary is not None and self.activity == "mirror":
            summary["mirror"] = self.mirror.summary()
        if summary is not None and self.activity == "melukis":
            summary["melukis"] = self.paint.summary()
        if summary is not None and self.activity == "balok":
            summary["balok"] = self.balok.summary()
        if summary is not None and self.activity == "koin":
            summary["koin"] = self.koin.summary()
        self.state = "finished"
        if summary is None:
            self.events.append({"type": "event", "event": "session_end", "ok": False,
                                "message": "Sesi terlalu singkat atau tangan jarang terdeteksi, jadi tidak disimpan."})
            return
        meta = {"started": self.started, "patient": self.patient, "nama": a["nama"],
                "target_rep": a["target_rep"], "tolerance": self.tolerance, "auto": auto}
        self.last_record = reporting.save_session(summary, self.rec.rows, meta, self.cfg)
        self.events.append({"type": "event", "event": "session_end", "ok": True, "record": self.last_record})

    def _reps(self):
        if self.activity == "mirror":
            return self.mirror.reps
        if self.activity == "balok":
            return self.balok.moved       # skor dihitung mesin VR dari kontak virtual, bukan dari kamera
        if self.activity == "koin":
            return self.koin.saved
        return self.tracker.reps

    # ------------------------------------------------------------- per frame
    def _make_calib(self, p):
        if not p.get("tracking"):
            return None
        w = p["frame"][0]
        return {"origin": list(p["metrics"]["index_tip"]), "hs": max(p["metrics"]["hand_size"], 1.0) / w}

    def process(self, p, t):
        self.last_payload = p
        a = ACTIVITIES[self.activity]
        live = self.state in ("running", "paused")

        if live and self.calib is None:
            self.calib = self._make_calib(p)
        if self.state == "running":
            if self.last_t is not None:
                self.elapsed += min(t - self.last_t, 0.5)
            self.last_t = t
            if self.elapsed >= a["durasi_menit"] * 60 * float(self.cfg.get("session", {}).get("duration_scale", 1.0)):
                self._finish(auto=True)
        if self.raw is not None:
            self.raw.add(p)

        mir = None
        if self.activity == "mirror":
            # sisi sehat = sumber sinyal (P01); evaluator dan rekaman memakai tangan sehat saja
            mir = self.mirror.update(p.get("hands", []), t, p.get("aspect", 1.78), self.state == "running")
            hi = mir["healthy_idx"]
            if hi >= 0:
                p = dict(p)
                p.update(p["hands"][hi])
                p["tracking"] = True
            else:
                p = dict(p)
                p["tracking"] = False

        calib = self.calib or {"origin": (0.5, 0.5), "hs": 0.12}
        ev = self.ev.update(p, self.activity, self.tolerance, calib, t)
        if mir is not None:
            self._mirror_feedback(ev, mir)
        pnt = None
        if self.activity == "melukis":
            pnt = self.paint.update(p, self.calib, self.state == "running", t)
            ev["accuracy"] = pnt["accuracy"]
            if ev.get("status") == "ideal":
                ev["sub"] = pnt["instruksi"]
        blk = koi = None
        if self.activity in ("balok", "koin"):
            cb = self.calib or {"origin": (0.5, 0.5), "hs": 0.12}
            asp = p.get("aspect", 1.78)
            eng = self.balok if self.activity == "balok" else self.koin
            st = eng.update(p, cb, self.state == "running", t, asp)
            if self.activity == "balok":
                blk = st
            else:
                koi = st
            if koi is not None:
                ev["accuracy"] = koi["accuracy"]
            if ev.get("status") == "ideal":
                ev["sub"] = ACTIVITIES[self.activity]["instruksi"]
        if self.state == "running" and ev.get("status") not in (None, "idle"):
            hand = p.get("hand", "Right")
            self.rec.add(t, ev, hand, p["metrics"]["jitter"], self._reps())

        if ev.get("status") != "idle":
            if self.state == "ready":
                ev["status"], ev["title"], ev["sub"] = "ready", GENERIC["ready"][0], GENERIC["ready"][1]
            elif self.state == "paused":
                ev["status"], ev["title"], ev["sub"] = "paused", GENERIC["paused"][0], GENERIC["paused"][1]
            elif self.state == "finished":
                ev["status"], ev["title"], ev["sub"] = "ready", "Sesi Selesai", "Lihat ringkasan di layar laptop"
        if not live:
            ev["accuracy"] = None
        elif self.state == "paused" and ev.get("status") == "idle":
            ev["title"], ev["sub"] = GENERIC["paused"]

        guide = None
        if live and self.calib is not None and self.activity == "melukis":
            guide = guide_points(self.paint.stage, self.calib, p.get("aspect", 1.78))

        msg = dict(p)
        msg["mirror"] = mir
        msg["paint"] = pnt
        msg["balok"] = blk
        msg["koin"] = koi
        msg["type"] = "frame"
        msg["eval"] = ev
        msg["guide"] = guide
        msg["session"] = self.info()
        return msg

    def _mirror_feedback(self, ev, mir):
        """Umpan balik terapi cermin: berdasar tempo dan tugas, bukan sudut jari."""
        side_txt = "kanan" if mir["side"] == "Right" else "kiri"
        if ev.get("status") == "idle":
            ev["title"] = "Sisi Sehat Belum Terdeteksi"
            ev["sub"] = "Tampilkan tangan " + side_txt + " (sisi sehat) ke webcam"
            return
        if ev["status"] == "stiff":
            ev["status"] = "ideal"
        if mir["notice"]:
            if mir["notice"].startswith("Terlalu cepat"):
                ev["status"], ev["title"], ev["sub"] = "jerky", "Terlalu Cepat", "Perlambat gerakan mengikuti tempo"
            else:
                ev["title"], ev["sub"] = mir["notice"], mir["task_nama"]
        elif ev["status"] == "ideal":
            ev["title"], ev["sub"] = mir["task_nama"], mir["instruksi"]

    def info(self):
        a = ACTIVITIES[self.activity]
        scale = float(self.cfg.get("session", {}).get("duration_scale", 1.0))
        return {
            "sid": self.sid, "state": self.state, "activity": self.activity, "nama": a["nama"],
            "patient": self.patient, "elapsed": round(self.elapsed, 1),
            "duration": round(a["durasi_menit"] * 60 * scale, 1),
            "reps": self._reps(), "target_rep": a["target_rep"], "tolerance": self.tolerance,
            "mirror_cfg": self.mirror.cfg_dict(), "paint_cfg": self.paint.cfg_dict(),
            "balok_cfg": self.balok.cfg_dict(), "koin_cfg": self.koin.cfg_dict(),
            "recording": self.raw.label if self.raw else None,
            "demo": bool(getattr(self.tracker, "demo", False)),
            "demo_mode": getattr(self.tracker, "demo_mode", None),
        }

    def shutdown(self):
        if self.raw is not None:
            self.raw.close()
            self.raw = None
