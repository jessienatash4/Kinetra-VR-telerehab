"""
mirror.py - mesin terapi cermin virtual (adjunct).

Sisi sehat = sumber gerak. Avatar sisi terdampak digambar di VR (static/js/vr.js) sebagai bayangan cermin
sisi sehat. Sisi terdampak yang asli (bila terlihat webcam) hanya diamati: tidak dipaksa, tidak dinilai
benar/salah, hanya dicatat apakah dan seberapa cepat ia mulai ikut bergerak.

Tugas bergantian (tiap `reps_per_task` repetisi pindah ke tugas berikutnya):
  buka_tutup : buka-genggam tangan sehat (sudut jari rata-rata)
  angkat     : angkat-turunkan lengan (pergelangan naik-turun di gambar)
  titik      : sentuh titik target dengan ujung telunjuk
  kenop      : putar kenop (rotasi lengan bawah, sudut garis buku jari telunjuk-kelingking di gambar;
               paling akurat bila lengan bawah mengarah ke kamera)

Metrik: poin (repetisi sesuai tempo), bintang (sisi terdampak ikut bergerak + bonus latensi membaik),
latensi onset sisi terdampak (P12), simetri (P09), repetisi (P06).
SEMUA AMBANG di bawah adalah angka awal; kalibrasi dengan rekaman nyata dan arahan fisioterapis.
"""
import math
from statistics import median

import numpy as np

TASKS = {
    "buka_tutup": {"huruf": "a", "nama": "Buka-tutup tangan", "min_s": 3.0,
                   "instruksi": "Buka lalu genggam tangan sehat perlahan. Ikuti dengan tangan satunya tanpa dipaksa."},
    "angkat": {"huruf": "b", "nama": "Angkat-turunkan lengan", "min_s": 3.0,
               "instruksi": "Angkat lengan sehat sampai garis, lalu turunkan perlahan."},
    "titik": {"huruf": "c", "nama": "Menyentuh titik target", "min_s": 2.0,
              "instruksi": "Sentuhkan ujung telunjuk sisi sehat ke titik merah."},
    "kenop": {"huruf": "d", "nama": "Memutar kenop", "min_s": 3.0,
              "instruksi": "Putar lengan bawah sisi sehat seperti memutar kenop, lalu kembali."},
}
ORDER = ["buka_tutup", "angkat", "titik", "kenop"]
FREE_MIN_S = 0.8  # tempo "bebas"

DEFAULTS = {
    "healthy_side": "Right",      # Right / Left (sisi tubuh pasien yang sehat)
    "tempo": "lambat",            # lambat / bebas
    "reps_per_task": 5,
    "midline_x": 0.5,             # garis tengah cermin (0-1 lebar gambar); geser bila pasien tidak di tengah
    "swap_handedness": False,     # True bila label kiri-kanan terbalik di webcam Anda (lihat README)
    "move_thr": 0.35,             # ambang gerak (ukuran-tangan per detik)
    "quiet_thr": 0.15,            # di bawah ini dianggap diam
    "follow_window_s": 4.0,       # sisi terdampak dihitung "ikut" bila mulai bergerak dalam jendela ini
    "close_deg": 110.0, "open_deg": 150.0,   # buka-tutup (sama dengan tracker.py)
    "lift_hs": 0.9, "lower_hs": 0.35,        # angkat: naik/turun dalam ukuran-tangan
    "reach_hs": 0.4, "reach_hold_s": 0.25,   # titik: jarak sentuh dan lama tahan
    "knob_deg": 30.0, "knob_back_deg": 12.0, # kenop: putar minimal / kembali ke
}
TARGET_OFFS = [(0.0, -1.5), (1.1, -1.2), (-1.1, -1.2), (0.0, -2.0)]  # dalam ukuran-tangan dari posisi awal


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class MirrorEngine:
    def __init__(self, cfg=None):
        mc = dict(DEFAULTS)
        mc.update((cfg or {}).get("mirror", {}))
        self.mc = mc
        self.side = mc["healthy_side"] if mc["healthy_side"] in ("Left", "Right") else "Right"
        self.tempo = mc["tempo"] if mc["tempo"] in ("lambat", "bebas") else "lambat"
        self.fixed = None
        self.reset()

    # ---------------------------------------------------------------- pengaturan
    @property
    def affected_side(self):
        return "Left" if self.side == "Right" else "Right"

    def configure(self, side=None, tempo=None, task=None):
        if side in ("Left", "Right"):
            self.side = side
        if tempo in ("lambat", "bebas"):
            self.tempo = tempo
        if task is not None:
            self.fixed = task if task in TASKS else None
            self.task = self.fixed or ORDER[0]
            self.task_i = ORDER.index(self.task)
            self.task_reps = 0
            self._reset_task()

    def cfg_dict(self):
        return {"side": self.side, "tempo": self.tempo, "task": self.fixed or "auto"}

    def reset(self):
        self.task_i = 0
        self.task = self.fixed or ORDER[0]
        if self.fixed:
            self.task_i = ORDER.index(self.fixed)
        self.task_reps = 0
        self.reps = self.ontempo = self.points = self.stars = 0
        self.per_task = {k: 0 for k in TASKS}
        self.latencies, self.sym = [], []
        self.eligible = self.followed = 0
        self.ep = None
        self.quiet_since, self.armed = None, True
        self.prev, self.mag = {}, {"h": 0.0, "a": 0.0}
        self.notice, self.notice_until = None, 0.0
        self.last_t = None
        self._reset_task()

    def recalibrate(self):
        self._reset_task()

    def _reset_task(self):
        self.ts = {"phase": "low", "base": None, "leave_t": None, "origin": None, "target_i": 0,
                   "target_t0": None, "hold": None, "base_ang": None, "dir": 0, "start": None}

    # ------------------------------------------------------------------ bantu
    def _min_s(self):
        return FREE_MIN_S if self.tempo == "bebas" else TASKS[self.task]["min_s"]

    def _say(self, text, t, sec=2.5):
        self.notice, self.notice_until = text, t + sec

    def _pick(self, hands):
        healthy = affected = None
        hi = ai = -1
        for i, h in enumerate(hands or []):
            label = h.get("hand", "Right")
            if self.mc["swap_handedness"]:
                label = "Left" if label == "Right" else "Right"
            if label == self.side:
                if healthy is None or h.get("conf", 0) > healthy.get("conf", 0):
                    healthy, hi = h, i
            else:
                if affected is None or h.get("conf", 0) > affected.get("conf", 0):
                    affected, ai = h, i
        return healthy, affected, hi, ai

    def _motion(self, key, hand, aspect, t):
        """Kecepatan gerak rata-rata 21 titik, dalam ukuran-tangan per detik (dihaluskan)."""
        if hand is None:
            self.prev.pop(key, None)
            self.mag[key] = 0.0
            return None, 1.0
        pts = np.array(hand["landmarks"], float)[:, :2] * np.array([aspect, 1.0])
        hs = float(np.linalg.norm(pts[0] - pts[9])) + 1e-9
        pr = self.prev.get(key)
        if pr is not None and 0 < t - pr[1] < 0.3:
            v = float(np.linalg.norm(pts - pr[0], axis=1).mean()) / hs / (t - pr[1])
            self.mag[key] = 0.7 * self.mag[key] + 0.3 * min(v, 5.0)
        self.prev[key] = (pts, t)
        return pts, hs

    # --------------------------------------------------------------- repetisi
    def _complete(self, dur, t):
        self.reps += 1
        self.task_reps += 1
        self.per_task[self.task] += 1
        if dur >= self._min_s():
            self.ontempo += 1
            self.points += 10
            self._say("Bagus! +10 poin", t)
        else:
            self._say("Terlalu cepat, perlambat sedikit", t)
        if self.fixed is None and self.task_reps >= int(self.mc["reps_per_task"]):
            self.task_i = (self.task_i + 1) % len(ORDER)
            self.task = ORDER[self.task_i]
            self.task_reps = 0
            self._reset_task()
            self._say("Tugas berikutnya: " + TASKS[self.task]["nama"] + ". Istirahat sebentar bila lelah.", t, 4.0)

    def _step_task(self, h, pts, hs, t, running, extra, aspect):
        mc, ts = self.mc, self.ts
        mf = float(h["metrics"]["mean_flex"])
        extra["closure"] = round(_clamp((150.0 - mf) / 60.0, 0.0, 1.0), 3)
        if self.task == "buka_tutup":
            if not running:
                return
            if ts["phase"] == "low":            # "low" = terbuka
                if mf < mc["close_deg"]:
                    ts["phase"], ts["start"] = "high", t
            elif mf > mc["open_deg"]:
                ts["phase"] = "low"
                self._complete(t - (ts["start"] or t), t)

        elif self.task == "angkat":
            y = float(pts[0][1])
            if ts["base"] is None:
                ts["base"] = y
            u = (ts["base"] - y) / hs
            if ts["phase"] == "low" and u < 0.3:
                ts["base"] += 0.05 * (y - ts["base"])
            extra["goal_y"] = round(ts["base"] - mc["lift_hs"] * hs, 4)
            if not running:
                return
            if ts["phase"] == "low":
                if u > 0.25 and ts["leave_t"] is None:
                    ts["leave_t"] = t
                elif u <= 0.25:
                    ts["leave_t"] = None
                if u > mc["lift_hs"]:
                    ts["phase"] = "high"
            elif u < mc["lower_hs"]:
                ts["phase"] = "low"
                self._complete(t - (ts["leave_t"] or t), t)
                ts["leave_t"] = None

        elif self.task == "titik":
            tip = pts[8]
            if ts["origin"] is None:
                ts["origin"] = tip.copy()
            dx, dy = TARGET_OFFS[ts["target_i"] % len(TARGET_OFFS)]
            tgt = ts["origin"] + np.array([dx, dy]) * hs
            if not 0.08 <= tgt[1] <= 0.92:      # tidak muat ke atas: pakai arah sebaliknya
                tgt = ts["origin"] + np.array([dx, -dy]) * hs
            if not 0.08 * aspect <= tgt[0] <= 0.92 * aspect:
                tgt = np.array([ts["origin"][0] - dx * hs, tgt[1]])
            tx = _clamp(float(tgt[0]) / aspect, 0.08, 0.92)
            ty = _clamp(float(tgt[1]), 0.08, 0.92)
            extra["target"] = [round(tx, 4), round(ty, 4)]
            extra["target_m"] = [round(2 * mc["midline_x"] - tx, 4), round(ty, 4)]
            if not running:
                return
            if ts["target_t0"] is None:
                ts["target_t0"] = t
            d = float(np.linalg.norm(tip - np.array([tx * aspect, ty]))) / hs
            if d < mc["reach_hs"]:
                ts["hold"] = ts["hold"] or t
                if t - ts["hold"] >= mc["reach_hold_s"]:
                    self._complete(t - ts["target_t0"], t)
                    ts["target_i"] += 1
                    ts["target_t0"], ts["hold"] = None, None
            else:
                ts["hold"] = None

        elif self.task == "kenop":
            v = pts[5] - pts[17]
            ang = math.degrees(math.atan2(float(v[1]), float(v[0])))
            if ts["base_ang"] is None:
                ts["base_ang"] = ang
            d = _wrap(ang - ts["base_ang"])
            if ts["phase"] == "low" and abs(d) < 8.0:
                ts["base_ang"] += 0.05 * d
            extra["knob_deg"] = round(d, 1)
            if not running:
                return
            if ts["phase"] == "low":
                if abs(d) > 8.0 and ts["start"] is None:
                    ts["start"] = t
                elif abs(d) <= 8.0:
                    ts["start"] = None
                if abs(d) >= mc["knob_deg"]:
                    ts["phase"], ts["dir"] = "high", 1 if d > 0 else -1
            elif abs(d) < mc["knob_back_deg"]:
                ts["phase"] = "low"
                self._complete(t - (ts["start"] or t), t)
                ts["start"] = None

    # --------------------------------------------------- onset sisi terdampak
    def _episodes(self, t, h, a):
        mc = self.mc
        mh, ma = self.mag["h"], self.mag["a"]
        if mh < mc["quiet_thr"]:
            if self.quiet_since is None:
                self.quiet_since = t
            if t - self.quiet_since >= 1.0:
                self.armed = True
        else:
            if self.ep is None and self.armed and mh >= mc["move_thr"]:
                self.armed = False
                self.ep = {"t0": t, "above": None, "aff": None, "seen": a is not None and ma < mc["quiet_thr"]}
            self.quiet_since = None
        ep = self.ep
        if ep is None:
            return
        if a is not None and ep["aff"] is None and ep["seen"]:
            if ma >= mc["move_thr"]:
                if ep["above"] is None:
                    ep["above"] = t
                elif t - ep["above"] >= 0.15:
                    ep["aff"] = ep["above"]
            else:
                ep["above"] = None
        if a is not None and ma >= mc["move_thr"]:
            fh, fa = 180.0 - float(h["metrics"]["mean_flex"]), 180.0 - float(a["metrics"]["mean_flex"])
            fh, fa = max(fh, 0.0), max(fa, 0.0)
            if fh + fa >= 10.0:
                self.sym.append(100.0 * (1.0 - abs(fh - fa) / (fh + fa)))
                del self.sym[:-2000]
        quiet_long = self.quiet_since is not None and t - self.quiet_since >= 1.0
        if t - ep["t0"] > mc["follow_window_s"] or quiet_long:
            if ep["seen"]:
                self.eligible += 1
                if ep["aff"] is not None:
                    lat = max(0.0, ep["aff"] - ep["t0"])
                    better = len(self.latencies) >= 3 and lat < median(self.latencies)
                    self.latencies.append(lat)
                    self.followed += 1
                    self.stars += 2 if better else 1
                    self._say("Bintang! Sisi terdampak ikut bergerak" + (" lebih cepat" if better else ""), t, 3.0)
            self.ep = None

    # ------------------------------------------------------------------ utama
    def update(self, hands, t, aspect, running):
        h, a, hi, ai = self._pick(hands)
        hp, hs = self._motion("h", h, aspect, t)
        ap, _ = self._motion("a", a, aspect, t)
        extra = {}
        if h is not None:
            self._step_task(h, hp, hs, t, running, extra, aspect)
            if running:
                self._episodes(t, h, a)
        else:
            self.ep = None
        notice = self.notice if t < self.notice_until else None
        return {
            "task": self.task, "task_letter": TASKS[self.task]["huruf"], "task_nama": TASKS[self.task]["nama"], "instruksi": TASKS[self.task]["instruksi"],
            "task_reps": self.task_reps, "reps_per_task": int(self.mc["reps_per_task"]),
            "reps": self.reps, "points": self.points, "stars": self.stars,
            "side": self.side, "affected_side": self.affected_side, "tempo": self.tempo,
            "healthy_idx": hi, "affected_idx": ai,
            "healthy_found": h is not None, "affected_found": a is not None,
            "mid": self.mc["midline_x"], "notice": notice,
            "latency_s": round(median(self.latencies), 2) if self.latencies else None,
            "symmetry": round(float(np.mean(self.sym)), 1) if self.sym else None,
            "followed": self.followed, "eligible": self.eligible,
            **extra,
        }

    def summary(self):
        return {
            "sisi_sehat": self.side, "tempo": self.tempo, "poin": self.points, "bintang": self.stars,
            "repetisi_sesuai_tempo": self.ontempo, "repetisi_per_tugas": dict(self.per_task),
            "kesempatan_ikut": self.eligible, "ikut_bergerak": self.followed,
            "latensi_onset_median_s": round(median(self.latencies), 2) if self.latencies else None,
            "simetri_pct": round(float(np.mean(self.sym)), 1) if self.sym else None,
        }
