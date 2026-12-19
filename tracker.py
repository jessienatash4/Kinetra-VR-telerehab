"""
tracker.py - modul tracking tangan (dipakai oleh server.py)

HandTracker.step(frame, t) -> (payload dict, frame beranotasi)
Mode demo (demo=True) membuat tangan palsu yang membuka-menutup, jadi koneksi
laptop-HP bisa diuji tanpa webcam.
"""
import collections
import time

try:
    import cv2  # tidak ada di versi web (Pyodide); hanya dipakai untuk menggambar dan mengolah frame
except ImportError:  # pragma: no cover
    cv2 = None
import numpy as np

from gestures import classify as classify_gesture
from rom_norms import joint_flexion

TIPS = [4, 8, 12, 16, 20]
FINGERS = {
    "Jempol": (2, 3, 4),
    "Telunjuk": (5, 6, 7),
    "Tengah": (9, 10, 11),
    "Manis": (13, 14, 15),
    "Kelingking": (17, 18, 19),
}
CONN = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17),
]
WINDOW = 30
CLOSE_TH, OPEN_TH = 110.0, 150.0  # ambang repetisi buka-tutup (perlu dikalibrasi)


class OneEuro:
    def __init__(self, mincutoff=1.0, beta=8.0, dcutoff=1.0):
        self.mincutoff, self.beta, self.dcutoff = mincutoff, beta, dcutoff
        self.reset()

    def reset(self):
        self.x_prev = self.dx_prev = self.t_prev = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * np.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x, t):
        if self.t_prev is None:
            self.x_prev, self.dx_prev, self.t_prev = x, np.zeros_like(x), t
            return x
        dt = max(t - self.t_prev, 1e-3)
        dx = (x - self.x_prev) / dt
        a_d = self._alpha(self.dcutoff, dt)
        dx_hat = a_d * dx + (1 - a_d) * self.dx_prev
        cutoff = self.mincutoff + self.beta * np.abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * x + (1 - a) * self.x_prev
        self.x_prev, self.dx_prev, self.t_prev = x_hat, dx_hat, t
        return x_hat


def angle_deg(a, b, c):
    v1, v2 = a - b, c - b
    cos = np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-9)
    return float(np.degrees(np.arccos(np.clip(cos, -1, 1))))


def jitter_score(raw_hist, hs_hist):
    if len(raw_hist) < 5:
        return 0.0
    a = np.array(raw_hist)
    d2 = a[2:] - 2 * a[1:-1] + a[:-2]
    return float(np.linalg.norm(d2, axis=2).mean() / (np.mean(hs_hist) + 1e-9))


def jerk_score(tip_hist, hs_hist):
    if len(tip_hist) < 6:
        return 0.0
    a = np.array(tip_hist)
    d3 = np.diff(a, n=3, axis=0)
    return float(np.linalg.norm(d3, axis=2).mean() / (np.mean(hs_hist) + 1e-9))


# ---------------------------------------------------------------- demo hand
_DEMO_FINGERS = [
    # base (x, y), sudut dari atas (derajat), panjang 3 ruas, indeks landmark awal, arah tekuk
    ((0.43, 0.70), -55, [0.07, 0.05, 0.04], 1, +1),   # jempol
    ((0.44, 0.55), -6, [0.08, 0.045, 0.035], 5, +1),  # telunjuk
    ((0.50, 0.53), 0, [0.09, 0.05, 0.037], 9, +1),    # tengah
    ((0.56, 0.55), 6, [0.082, 0.047, 0.035], 13, -1),  # manis
    ((0.61, 0.60), 14, [0.065, 0.037, 0.03], 17, -1),  # kelingking
]


def demo_landmarks(t, rng, mode="ideal"):
    """Tangan sintetis: membuka-menutup tiap 4 detik, sedikit bergoyang, ada noise kecil.
    mode="patah": gerakan terputus-putus, rentang kecil, noise lebih besar (untuk demo)."""
    if mode == "patah":
        t = np.floor(t / 0.45) * 0.45          # posisi hanya berubah tiap 0.45 dtk
        c = 0.25 + 0.30 * (0.5 + 0.5 * np.sin(2 * np.pi * t / 4.0))
    else:
        c = 0.5 + 0.5 * np.sin(2 * np.pi * t / 4.0)
    sway = np.array([0.03 * np.sin(t * 0.7), 0.02 * np.sin(t * 0.5)])
    lm = np.zeros((21, 3))
    lm[0, :2] = (0.52, 0.82)
    for base, ang, lens, idx, sgn in _DEMO_FINGERS:
        p = np.array(base, float)
        theta = np.radians(ang)
        lm[idx, :2] = p
        bends = [30, 100, 60]
        for i, ln in enumerate(lens):
            theta += sgn * np.radians(bends[i]) * c
            p = p + ln * np.array([np.sin(theta), -np.cos(theta)])
            lm[idx + 1 + i, :2] = p
    lm[:, :2] += sway
    lm[:, :2] += rng.normal(0, 0.004 if mode == "patah" else 0.0015, (21, 2))
    return lm


# ------------------------------------------------------------------ tracker
DEFAULT_TRACK = {
    "model_complexity": 1,   # 0 = cepat, 1 = lebih akurat
    "det_conf": 0.5,         # ambang deteksi awal; turunkan bila tangan pasien (claw/spastik) sering tidak terdeteksi
    "track_conf": 0.5,       # ambang pelacakan antar-frame
    "max_hands": 2,
    "use_world": True,       # sudut sendi dari world landmarks 3D metrik (lebih akurat daripada koordinat gambar)
    "enhance": True,         # CLAHE/gamma otomatis bila gambar gelap
    "grace_s": 0.3,          # tahan hasil terakhir bila deteksi putus sesaat (filter tidak di-reset)
    "match_dist": 0.25,      # jarak maks (0-1) untuk menyamakan tangan antar-frame
}


class HandTracker:
    def __init__(self, demo=False, cfg=None):
        self.demo = demo
        self.tc = dict(DEFAULT_TRACK)
        self.tc.update((cfg or {}).get("tracking", {}))
        self.hands = None
        if not demo:
            import mediapipe as mp  # impor di sini agar mode demo tidak butuh mediapipe

            self.hands = mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=int(self.tc["max_hands"]),
                model_complexity=int(self.tc["model_complexity"]),
                min_detection_confidence=float(self.tc["det_conf"]),
                min_tracking_confidence=float(self.tc["track_conf"]),
            )
        self.rng = np.random.default_rng(1)
        self.filters, self.wfilters, self.histories = {}, {}, {}
        self.slots = {}                 # id tangan stabil -> {"wrist", "t", "p_right"}
        self.last_payload, self.last_seen = None, -1e9
        self.reps, self.state = 0, "open"
        self.fps, self.prev_t = 0.0, None
        self.demo_mode = "ideal"
        self._clahe = None

    def reset_reps(self):
        self.reps, self.state = 0, "open"

    def _clear(self):
        for filt in list(self.filters.values()) + list(self.wfilters.values()):
            filt.reset()
        self.filters.clear()
        self.wfilters.clear()
        self.histories.clear()
        self.slots.clear()

    # --------------------------------------------------------- bantu deteksi
    def _enhance(self, bgr):
        """Perbaiki gambar gelap/kontras rendah sebelum MediaPipe (ruang klinik sering redup)."""
        small = cv2.resize(bgr, (160, 90))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        mean, std = float(gray.mean()), float(gray.std())
        if mean >= 110 and std >= 35:
            return bgr
        if self._clahe is None:
            self._clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
        lab[:, :, 0] = self._clahe.apply(lab[:, :, 0])
        out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
        if mean < 70:
            lut = (np.linspace(0, 1, 256) ** 0.7 * 255).astype(np.uint8)
            out = cv2.LUT(out, lut)
        return out

    def _assign(self, dets, t):
        """Beri tiap tangan id stabil (pencocokan jarak pergelangan) dan label kiri/kanan yang dihaluskan.
        Label per-frame dari MediaPipe bisa berkedip atau kembar (dua tangan 'Right'); id dan voting
        mencegah filter dua tangan tercampur."""
        md = float(self.tc["match_dist"])
        for sid in [k for k, v in self.slots.items() if t - v["t"] > 1.0]:
            del self.slots[sid]
        order = sorted(range(len(dets)), key=lambda i: -dets[i]["score"])
        taken, assign = set(), {}
        for i in order:
            w = dets[i]["lm"][0, :2]
            best, bd = None, md
            for sid, v in self.slots.items():
                if sid in taken:
                    continue
                d = float(np.linalg.norm(w - v["wrist"]))
                if d < bd:
                    best, bd = sid, d
            if best is None:
                best = next(k for k in range(8) if k not in self.slots and k not in taken)
                self.slots[best] = {"wrist": w, "t": t, "p_right": None}
            taken.add(best)
            assign[i] = best
        for i, sid in assign.items():
            d, v = dets[i], self.slots[sid]
            p = d["score"] if d["label"] == "Right" else 1.0 - d["score"]
            v["p_right"] = p if v["p_right"] is None else 0.8 * v["p_right"] + 0.2 * p
            v["wrist"], v["t"] = d["lm"][0, :2], t
        labels = {sid: ("Right" if self.slots[sid]["p_right"] >= 0.5 else "Left") for sid in assign.values()}
        if len(assign) == 2:
            (i1, s1), (i2, s2) = list(assign.items())
            if labels[s1] == labels[s2]:    # kembar: pakai posisi (gambar sudah dicerminkan: tangan kanan di sisi kanan layar)
                right_is_1 = dets[i1]["lm"][0, 0] > dets[i2]["lm"][0, 0]
                labels[s1], labels[s2] = ("Right", "Left") if right_is_1 else ("Left", "Right")
        return [(assign[i], labels[assign[i]]) for i in range(len(dets))]

    def _hand_payload(self, lm, world, slot, label, score, w, h, t):
        filt = self.filters.setdefault(slot, OneEuro())
        raw_hist = self.histories.setdefault((slot, "raw"), collections.deque(maxlen=WINDOW))
        tip_hist = self.histories.setdefault((slot, "tip"), collections.deque(maxlen=WINDOW))
        hs_hist = self.histories.setdefault((slot, "hs"), collections.deque(maxlen=WINDOW))
        ang_hist = self.histories.setdefault((slot, "ang"), collections.deque(maxlen=WINDOW * 3))

        sm = filt(lm, t)
        scale = np.array([w, h, w])
        raw_px, sm_px = lm * scale, sm * scale
        hs = float(np.linalg.norm(sm_px[0, :2] - sm_px[9, :2]))

        # sudut sendi: world landmarks (meter, 3D metrik) bila ada, jika tidak koordinat gambar
        if world is not None and self.tc["use_world"]:
            wf = self.wfilters.setdefault(slot, OneEuro(mincutoff=1.0, beta=2.0))
            geo = wf(world * 10.0, t)
        else:
            geo = sm_px

        raw_hist.append(raw_px[:, :2])
        tip_hist.append(sm_px[TIPS, :2])
        hs_hist.append(hs)

        angles = [angle_deg(geo[a], geo[b], geo[c]) for (a, b, c) in FINGERS.values()]
        ang_hist.append(angles)

        mean_flex = float(np.mean(angles[1:]))
        gesture, pinch = classify_gesture(sm_px[:, :2])
        jit = jitter_score(raw_hist, hs_hist)
        jerk = jerk_score(tip_hist, hs_hist)
        rom = (np.max(ang_hist, axis=0) - np.min(ang_hist, axis=0)) if len(ang_hist) > 5 else np.zeros(5)
        edge = bool((sm[:, 0] < 0.01).any() or (sm[:, 0] > 0.99).any() or (sm[:, 1] < 0.01).any() or (sm[:, 1] > 0.99).any())

        return {
            "hand": label,
            "slot": slot,
            "conf": round(score, 3),
            "gesture": gesture,
            "landmarks": np.round(sm, 4).tolist(),
            "metrics": {
                "jitter": round(jit, 5),
                "jerk": round(jerk, 5),
                "mean_flex": round(mean_flex, 1),
                "state": self.state,
                "reps": self.reps,
                "hand_size": round(hs, 1),
                "wrist_px": [round(float(sm_px[0, 0]), 1), round(float(sm_px[0, 1]), 1)],
                "index_tip": [round(float(sm[8, 0]), 4), round(float(sm[8, 1]), 4)],
                "pinch": round(pinch, 3),
                "angles": [round(a, 1) for a in angles],
                "joints": joint_flexion(geo),
                "rom": [round(float(r), 1) for r in rom],
                "edge": edge,
                "small": bool(hs / h < 0.06),
            },
        }

    def _count_reps(self, primary):
        mean_flex = primary["metrics"]["mean_flex"]
        if self.state == "open" and mean_flex < CLOSE_TH:
            self.state = "closed"
        elif self.state == "closed" and mean_flex > OPEN_TH:
            self.state = "open"
            self.reps += 1

    @staticmethod
    def _draw(annotated, hand, w, h):
        sm_px = np.array(hand["landmarks"]) * np.array([w, h, w])
        for a, b in CONN:
            cv2.line(annotated, tuple(sm_px[a, :2].astype(int)), tuple(sm_px[b, :2].astype(int)), (120, 220, 90), 2)
        for i, p in enumerate(sm_px):
            cv2.circle(annotated, tuple(p[:2].astype(int)), 5 if i in TIPS else 3, (0, 190, 255), -1)
        cv2.putText(annotated, "Kanan" if hand["hand"] == "Right" else "Kiri",
                    (int(sm_px[0, 0]) - 20, int(sm_px[0, 1]) + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)

    def _result(self, hands, t, w, h):
        primary = hands[0]
        self._count_reps(primary)
        warn = []
        if any(x["metrics"]["edge"] for x in hands):
            warn.append("Tangan terpotong di tepi gambar")
        if any(x["metrics"]["small"] for x in hands):
            warn.append("Tangan terlalu jauh dari kamera")
        payload = dict(primary)
        payload.update({"tracking": True, "t": round(t, 3), "fps": round(self.fps, 1), "aspect": round(w / h, 4),
                        "frame": [w, h], "hands": hands, "warnings": warn, "held": False})
        return payload, warn

    def process_detections(self, detections, w, h, t):
        """Inti step() tanpa OpenCV: dipakai versi web, di mana MediaPipe berjalan di JavaScript.
        detections: [{"lm": array 21x3 (x,y,z ternormalisasi, gambar sudah dicerminkan), "world": array 21x3 atau None,
                      "label": "Left"/"Right", "score": float}]. Mengembalikan payload seperti step()."""
        if self.prev_t is not None:
            self.fps = 0.9 * self.fps + 0.1 * (1.0 / max(t - self.prev_t, 1e-3))
        self.prev_t = t
        if detections:
            ids = self._assign(detections, t)
            hands = [self._hand_payload(d["lm"], d["world"], sid, lab, d["score"], w, h, t)
                     for d, (sid, lab) in zip(detections, ids)]
            hands.sort(key=lambda x: x["slot"])
            payload, _ = self._result(hands, t, w, h)
            self.last_payload, self.last_seen = payload, t
            return payload
        if self.last_payload is not None and t - self.last_seen <= float(self.tc["grace_s"]):
            payload = dict(self.last_payload)
            payload.update({"t": round(t, 3), "fps": round(self.fps, 1), "held": True})
            return payload
        self._clear()
        self.last_payload = None
        return {"tracking": False, "fps": round(self.fps, 1), "aspect": w / h, "frame": [w, h], "hands": []}

    def step(self, frame, t):
        if self.prev_t is not None:
            self.fps = 0.9 * self.fps + 0.1 * (1.0 / max(t - self.prev_t, 1e-3))
        self.prev_t = t

        detections = []
        if self.demo:
            h, w = 480, 640
            annotated = np.full((h, w, 3), (36, 27, 20), np.uint8)
            cv2.putText(annotated, "MODE DEMO (tanpa webcam)", (12, h - 14),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (160, 200, 200), 1)
            detections.append({"lm": demo_landmarks(t, self.rng, self.demo_mode), "world": None, "label": "Right", "score": 1.0})
        else:
            annotated = cv2.flip(frame, 1)  # cermin agar natural (label MediaPipe mengasumsikan gambar cermin)
            h, w = annotated.shape[:2]
            src = self._enhance(annotated) if self.tc["enhance"] else annotated
            res = self.hands.process(cv2.cvtColor(src, cv2.COLOR_BGR2RGB))
            if res.multi_hand_landmarks:
                worlds = res.multi_hand_world_landmarks or [None] * len(res.multi_hand_landmarks)
                for landmarks, handedness, wl in zip(res.multi_hand_landmarks, res.multi_handedness, worlds):
                    side = handedness.classification[0]
                    detections.append({
                        "lm": np.array([[p.x, p.y, p.z] for p in landmarks.landmark]),
                        "world": np.array([[p.x, p.y, p.z] for p in wl.landmark]) if wl is not None else None,
                        "label": side.label, "score": float(side.score)})

        if detections:
            ids = self._assign(detections, t)
            hands = [self._hand_payload(d["lm"], d["world"], sid, lab, d["score"], w, h, t)
                     for d, (sid, lab) in zip(detections, ids)]
            hands.sort(key=lambda x: x["slot"])
            payload, warn = self._result(hands, t, w, h)
            if not self.demo:
                for hd in hands:
                    self._draw(annotated, hd, w, h)
            for i, msg in enumerate(warn):
                cv2.putText(annotated, msg, (12, 26 + 26 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 200, 255), 2)
            if self.demo:
                self._draw(annotated, hands[0], w, h)
            self.last_payload, self.last_seen = payload, t
            return payload, annotated

        # tidak terdeteksi: tahan hasil terakhir sebentar agar filter dan riwayat tidak di-reset
        if self.last_payload is not None and t - self.last_seen <= float(self.tc["grace_s"]):
            payload = dict(self.last_payload)
            payload.update({"t": round(t, 3), "fps": round(self.fps, 1), "held": True})
            for hd in payload["hands"]:
                self._draw(annotated, hd, w, h)
            return payload, annotated
        self._clear()
        self.last_payload = None
        cv2.putText(annotated, "Tangan tidak terdeteksi", (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (80, 80, 255), 2)
        return {"tracking": False, "fps": round(self.fps, 1), "aspect": w / h, "frame": [w, h], "hands": []}, annotated
