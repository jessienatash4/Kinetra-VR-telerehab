"""
evaluator.py - mengubah metrik tracking menjadi penilaian latihan (fleksibilitas, kelancaran,
kecepatan, akurasi) dan teks umpan balik untuk pasien/pendamping.

PENTING: semua ambang (target fleksi, jerk, jitter, panjang telapak) adalah angka awal yang
harus dikalibrasi dengan rekaman tangan sehat dan arahan fisioterapis. Ubah di config.json.
"""
import math
from collections import deque

import numpy as np

import rom_norms

ACTIVITIES = {
    "melukis": {
        "nama": "Melukis", "durasi_menit": 15, "target_rep": 15,
        "fokus": "Genggam kuas, kontrol lintasan, dan koordinasi mata-tangan. Tiga tahap: garis berpandu, bentuk (lingkaran dan kotak), lalu lukis bebas.",
        "instruksi": "Pegang kuas virtual dan ikuti garis biru perlahan. Di tahap bebas, lukis sesuai idemu.",
        "keamanan": "Tanpa risiko tumpah. Duduk tegak dengan lengan bertumpu. Hentikan bila pusing, mual, atau nyeri.",
        "ikon": "brush",
    },
    "mirror": {
        "nama": "Mirror Therapy (Cermin Virtual)", "durasi_menit": 10, "target_rep": 20,
        "fokus": "Pelengkap (adjunct). Sisi sehat bergerak, avatar sisi terdampak menirukan sebagai bayangan cermin. Pasien berusaha ikut menggerakkan sisi terdampak tanpa dipaksa.",
        "instruksi": "Gerakkan tangan sisi sehat perlahan. Tugas bergantian: buka-tutup, angkat-turunkan lengan, sentuh titik, putar kenop.",
        "keamanan": "Terapis menyaring neglect atau gangguan visuospasial sebelum mulai. Hentikan bila pusing, mual, atau bingung. Sisi sehat tidak dilatih sampai lelah. Sisi terdampak tidak dipaksa bergerak.",
        "ikon": "flip",
    },
    "koin": {
        "nama": "Memasukkan Koin ke Celengan", "durasi_menit": 10, "target_rep": 20,
        "fokus": "Tingkat Enabling. Jangkauan, cubitan (pinch), dan melepas dengan akurat ke slot sempit. Target tabungan memberi tujuan dan motivasi.",
        "instruksi": "Raih satu koin, cubit dengan ibu jari dan telunjuk, angkat, arahkan ke slot celengan, lalu lepas sampai masuk.",
        "keamanan": "Sesi singkat; cubitan halus mudah melelahkan. Hentikan bila nyeri atau kram jari. Hanya koin virtual. Mulai dengan koin besar: koin kecil sulit dilacak webcam.",
        "ikon": "savings",
    },
    "balok": {
        "nama": "Memindahkan Balok", "durasi_menit": 12, "target_rep": 15,
        "fokus": "Tingkat Purposeful. Genggam, angkut melewati sekat, dan lepas balok; skor berupa balok per menit.",
        "instruksi": "Cubit satu balok, angkat melewati sekat, lalu lepas di sisi seberang. Ulangi sampai waktu habis.",
        "keamanan": "Sesi singkat; pantau kelelahan. Jangan memaksa genggam saat nyeri atau bengkak pada tangan. Duduk tegak dengan lengan bertumpu.",
        "ikon": "view_in_ar",
    },
}

# (judul, keterangan) per status dan aktivitas
FEEDBACK = {
    "melukis": {
        "ideal": ("Gerakan Tepat & Benar", "Arahkan kuas perlahan mengikuti garis biru"),
        "stiff": ("Rentangkan Jari Lebih Lebar", "PC mendeteksi gerakan sedikit kaku"),
        "jerky": ("Gerakan Patah-patah", "Perlambat gerakan kuas, ikuti garis dengan halus"),
    },
    "balok": {
        "ideal": ("Gerakan Tepat & Benar", "Cubit balok, angkat melewati sekat, lalu lepas"),
        "stiff": ("Kurang Fleksibel", "Buka jari lebih lebar sebelum meraih balok"),
        "jerky": ("Gerakan Patah-patah", "Gerakkan tangan lebih halus saat mengangkat balok"),
    },
    "koin": {
        "ideal": ("Gerakan Tepat & Benar", "Cubit koin, arahkan ke slot celengan, lalu lepas"),
        "stiff": ("Kurang Fleksibel", "Buka jari lebih lebar sebelum meraih koin"),
        "jerky": ("Gerakan Patah-patah", "Gerakkan tangan lebih halus saat membawa koin"),
    },
    "mirror": {
        "ideal": ("Gerakan Tepat & Benar", "Gerakkan sisi sehat perlahan, lihat avatar di cermin"),
        "stiff": ("Gerakan Tepat & Benar", "Gerakkan sisi sehat perlahan, lihat avatar di cermin"),
        "jerky": ("Gerakan Patah-patah", "Perlambat sisi sehat agar bayangan cermin terlihat mulus"),
    },
}
GENERIC = {
    "idle": ("Tangan Belum Terdeteksi", "Arahkan telapak tangan ke webcam laptop"),
    "unstable": ("Tangan Sulit Dibaca", "Perbaiki cahaya dan jarak tangan ke kamera"),
    "paused": ("Latihan Dijeda", "Tekan Lanjutkan untuk meneruskan"),
    "ready": ("Siap Berlatih", "Tekan Mulai Latihan di PC"),
}

DEFAULT_CFG = {
    "targets": {"flex_pct": 80, "ready_flex_pct": 85, "smooth_pct": 80, "ready_smooth_pct": 85,
                "rom_deg": 85, "speed_cms": 14.0},
    "rom": {"source": "reese_bandy_2002", "target_fraction": 0.85, "conservative": True},
    "mirror": {},
    "tracking": {},
    "calibration": {"palm_cm": 9.5, "hfov_deg": 70, "target_flexion_deg": None,
                    "jerk_bad": 0.08, "jitter_warn": 0.02, "jitter_bad": 0.04},
}


def feedback_text(activity, status):
    if status in GENERIC:
        return GENERIC[status]
    return FEEDBACK.get(activity, FEEDBACK["melukis"])[status]


class LiveEvaluator:
    def __init__(self, cfg=None):
        self.cfg = cfg or DEFAULT_CFG
        self.flex_hist = deque(maxlen=180)  # ~6 detik
        self.joint_hist = deque(maxlen=180)
        rc = {**DEFAULT_CFG["rom"], **self.cfg.get("rom", {})}
        self.rom_src, self.rom_cons = rc["source"], bool(rc["conservative"])
        # target fleksi PIP: dari tabel normatif x fraksi, kecuali diisi manual di calibration.target_flexion_deg
        manual = self.cfg["calibration"].get("target_flexion_deg")
        self.target_flex = float(manual) if manual else rom_norms.pip_target(
            self.rom_src, rc["target_fraction"], self.rom_cons)
        self.prev = None
        self.speed = 0.0

    def reset(self):
        self.flex_hist.clear()
        self.joint_hist.clear()
        self.prev = None
        self.speed = 0.0

    def update(self, p, activity, tolerance, calib, t):
        cal, tg = self.cfg["calibration"], self.cfg["targets"]
        if not p.get("tracking"):
            self.prev = None
            return {"status": "idle", "title": GENERIC["idle"][0], "sub": GENERIC["idle"][1]}

        m = p["metrics"]
        w, h = p["frame"]
        hs = max(m["hand_size"], 1.0)
        cm_px = cal["palm_cm"] / hs

        flexion = 180.0 - m["mean_flex"]
        self.flex_hist.append(flexion)
        peak = max(self.flex_hist) if len(self.flex_hist) >= 15 else flexion
        flex_pct = max(0.0, min(100.0, peak / self.target_flex * 100.0))
        smooth = 100.0 * (1.0 - min(1.0, m["jerk"] / cal["jerk_bad"]))

        joint_rom = self._joint_rom(m.get("joints"))

        wx, wy = m["wrist_px"]
        if self.prev is not None:
            dt = max(t - self.prev[2], 1e-3)
            v = math.hypot(wx - self.prev[0], wy - self.prev[1]) * cm_px / dt
            self.speed = 0.85 * self.speed + 0.15 * min(v, 200.0)
        self.prev = (wx, wy, t)

        f_px = w / (2 * math.tan(math.radians(cal["hfov_deg"] / 2)))
        coords = [round((wx - w / 2) * cm_px * 10, 1), round((h / 2 - wy) * cm_px * 10, 1),
                  round(f_px * cal["palm_cm"] * 10 / hs, 1)]

        accuracy = None  # diisi session.py dari paint.py (melukis)

        jit = m["jitter"]
        if jit >= cal["jitter_bad"]:
            jl, status = "Bergetar", "unstable"
        else:
            jl = "Agak bergetar" if jit >= cal["jitter_warn"] else "Stabil"
            if smooth < tg["smooth_pct"]:
                status = "jerky"
            elif flex_pct < tolerance:
                status = "stiff"
            else:
                status = "ideal"
        title, sub = feedback_text(activity, status)
        return {
            "status": status, "title": title, "sub": sub,
            "flex_pct": round(flex_pct, 1), "peak_flexion": round(peak, 1),
            "smooth_pct": round(smooth, 1), "speed_cms": round(self.speed, 1),
            "coords_mm": coords, "accuracy": accuracy,
            "jitter_label": jl, "jitter_mm": round(jit * cal["palm_cm"] * 10, 2),
            "target_flexion_deg": round(self.target_flex, 1), "joint_rom": joint_rom,
        }

    def _joint_rom(self, joints):
        """Puncak fleksi tiap sendi (jendela ~6 dtk) dibanding batas normatif. {'Telunjuk.pip': {...}}"""
        if not joints:
            return {}
        self.joint_hist.append(joints)
        out = {}
        for finger, js in joints.items():
            for j in js:
                nid = rom_norms.norm_id(finger, j)
                lim = rom_norms.limit(nid, self.rom_src, self.rom_cons)
                peak = max(h[finger][j] for h in self.joint_hist)
                out[f"{finger}.{j}"] = {"peak_deg": peak, "limit_deg": lim,
                                        "pct": round(max(0.0, peak) / lim * 100.0, 1) if lim else None}
        return out


class SessionRecorder:
    """Mengumpulkan sampel 2 Hz selama sesi berjalan, lalu merangkumnya."""

    def __init__(self, activity):
        self.activity = activity
        self.rows = []
        self.last_t = 0.0
        self.hands = []
        self.joints = {}

    def add(self, t, ev, hand, jitter, reps):
        if ev.get("status") in (None, "idle") or t - self.last_t < 0.5:
            return
        self.last_t = t
        self.hands.append(hand)
        for k, v in (ev.get("joint_rom") or {}).items():
            self.joints.setdefault(k, {"peaks": [], "limit": v["limit_deg"]})["peaks"].append(v["peak_deg"])
        self.rows.append([t, ev["flex_pct"], ev["smooth_pct"], jitter, ev["speed_cms"],
                          ev["peak_flexion"], ev["accuracy"], reps])

    def summary(self, duration_s, reps):
        if len(self.rows) < 4:
            return None
        a = np.array([[r[1], r[2], r[3], r[4], r[5]] for r in self.rows], float)
        acc = [r[6] for r in self.rows if r[6] is not None]
        hand = max(set(self.hands), key=self.hands.count) if self.hands else "Right"
        return {
            "activity": self.activity, "hand": hand, "duration_s": round(duration_s, 1), "reps": int(reps),
            "flex_pct": round(float(a[:, 0].mean()), 1),
            "smooth_pct": round(float(a[:, 1].mean()), 1),
            "jitter": round(float(a[:, 2].mean()), 5),
            "speed_cms": round(float(a[:, 3].mean()), 1),
            "rom_deg": round(float(np.percentile(a[:, 4], 90)), 1),
            "accuracy_pct": round(float(np.mean(acc)), 1) if acc else None,
            "joint_rom": {k: {"peak_deg": round(float(np.percentile(v["peaks"], 90)), 1), "limit_deg": v["limit"],
                              "pct": round(max(0.0, float(np.percentile(v["peaks"], 90))) / v["limit"] * 100, 1)
                              if v["limit"] else None}
                          for k, v in self.joints.items()},
        }
