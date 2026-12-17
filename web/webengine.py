"""
webengine.py - jembatan Python untuk versi web Kinetra (berjalan di browser lewat Pyodide).

Di versi laptop, server.py membaca webcam dan menjalankan MediaPipe di Python. Di versi web, MediaPipe berjalan
di JavaScript (engine.js) dan hanya mengirim 21 titik tangan ke sini. Seluruh penilaian (evaluator, mirror, paint,
balok, koin, laporan) memakai kode Python yang SAMA dengan versi laptop, jadi skornya identik.
Data tetap lokal di browser (IndexedDB dan localStorage); tidak ada yang dikirim ke server.
"""
import json
import os

os.environ.setdefault("KINETRA_DATA", "/data/kinetra")

import numpy as np  # noqa: E402

import reporting  # noqa: E402
from evaluator import ACTIVITIES, DEFAULT_CFG  # noqa: E402
from session import SessionManager  # noqa: E402
from tracker import HandTracker, demo_landmarks  # noqa: E402


def load_cfg(user_json):
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    cfg.setdefault("session", {"duration_scale": 1.0})
    try:
        user = json.loads(user_json) if user_json else {}
    except ValueError:
        user = {}
    for k, v in user.items():
        if isinstance(v, dict):
            cfg.setdefault(k, {}).update(v)
        else:
            cfg[k] = v
    return cfg


class Engine:
    def __init__(self, user_cfg_json="{}", demo=False):
        reporting.ensure_dirs()
        self.cfg = load_cfg(user_cfg_json)
        self.tracker = HandTracker(demo=True, cfg=self.cfg)   # demo=True hanya agar MediaPipe Python tidak dimuat
        self.tracker.demo = bool(demo)
        self.sm = SessionManager(self.cfg, self.tracker)
        self.prev_state = self.sm.state
        self.fps_t = None

    def set_demo(self, on):
        self.tracker.demo = bool(on)

    def command(self, c_json):
        try:
            self.sm.command(json.loads(c_json))
        except Exception as e:  # perintah rusak tidak boleh mematikan mesin
            print("perintah gagal:", e)

    def _pack(self, payload, t):
        msg = self.sm.process(payload, t)
        events = [json.dumps(e, ensure_ascii=False) for e in self.sm.events]
        self.sm.events.clear()
        finished = self.sm.state == "finished" and self.prev_state != "finished"
        self.prev_state = self.sm.state
        return json.dumps({"msg": msg, "events": events, "fps": payload.get("fps", 0.0), "finished": finished},
                          separators=(",", ":"))

    def step(self, dets_json, w, h, t):
        """dets_json: [{"lm": [[x,y,z]*21], "world": [[x,y,z]*21] | null, "label": "Right", "score": 0.9}]"""
        dets = []
        for d in json.loads(dets_json):
            dets.append({"lm": np.array(d["lm"], dtype=float),
                         "world": np.array(d["world"], dtype=float) if d.get("world") else None,
                         "label": d["label"], "score": float(d["score"])})
        return self._pack(self.tracker.process_detections(dets, w, h, t), t)

    def demo_step(self, w, h, t):
        det = {"lm": demo_landmarks(t, self.tracker.rng, self.tracker.demo_mode), "world": None, "label": "Right", "score": 1.0}
        return self._pack(self.tracker.process_detections([det], w, h, t), t)

    # ------------------------------------------------------------- data untuk halaman
    def activities(self):
        return json.dumps({"activities": ACTIVITIES, "targets": self.cfg["targets"], "calibration": self.cfg["calibration"]})

    def sessions(self):
        return json.dumps({"sessions": reporting.load_sessions()})

    def sessions_csv(self):
        return reporting.sessions_csv(reporting.load_sessions())
