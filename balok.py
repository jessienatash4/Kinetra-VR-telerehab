"""
balok.py - mesin aktivitas Memindahkan Balok (tingkat Purposeful; padanan gagasan Box and Block Test).

Kotak virtual dibagi sekat. Lima balok ada di sisi kiri. Pasien mencubit balok (ujung jempol dan telunjuk),
mengangkatnya MELEWATI sekat, lalu melepasnya di sisi kanan. Setelah kelima balok pindah, satu putaran
selesai dan balok disiapkan lagi di kiri supaya sesi bisa berlanjut.

Penghitungan dilakukan di mesin ini dari kontak dan posisi virtual, bukan dari deteksi kamera atas balok,
jadi tidak terpengaruh jari yang saling menutup. Hanya cubitan dan posisi titik cubit yang dibaca dari tangan.

Gradasi (dipilih terapis sebelum sesi): ukuran balok besar/sedang/kecil dan tinggi sekat rendah/sedang/tinggi.
Metrik: balok per menit, balok pindah (total), balok dilepas dari ketinggian, waktu angkut (cubit sampai lepas).
Tidak ada klaim setara Box and Block Test sebelum ada studi validitas. SEMUA ambang adalah angka awal.
"""
import math

from grasp import G, Pinch, med, to_norm, to_world

N_BLOCKS = 5
FLOOR = 1.2         # permukaan dasar kotak (satuan ukuran-tangan, y ke bawah dari titik awal)
DIV_HALF = 0.06     # setengah tebal sekat
SIZES = {"besar": 0.60, "sedang": 0.45, "kecil": 0.32}
HEIGHTS = {"rendah": 0.55, "sedang": 0.90, "tinggi": 1.30}
DROP_H = 0.6        # dilepas dari ketinggian lebih dari ini dihitung "jatuh"
RATE_MIN_S = 10.0   # balok/menit baru ditampilkan setelah waktu aktif ini
NAMES = {"besar": "Balok besar", "sedang": "Balok sedang", "kecil": "Balok kecil"}


class BalokEngine:
    def __init__(self, cfg=None):
        c = (cfg or {}).get("balok", {})
        self.size_key = c.get("size", "besar") if c.get("size") in SIZES else "besar"
        self.height_key = c.get("divider", "sedang") if c.get("divider") in HEIGHTS else "sedang"
        self.pinch = Pinch()
        self.reset()

    # ---- konfigurasi
    def configure(self, size=None, divider=None):
        if size in SIZES:
            self.size_key = size
        if divider in HEIGHTS:
            self.height_key = divider
        self.reset()

    def cfg_dict(self):
        return {"size": self.size_key, "divider": self.height_key}

    @property
    def s(self):
        return SIZES[self.size_key]

    @property
    def top_y(self):
        return FLOOR - HEIGHTS[self.height_key]

    def reset(self):
        self.pinch.reset()
        self.was_on = False
        self.prev_t = None
        self.held = None
        self.rounds = 0
        self.dropped = 0
        self.active_s = 0.0
        self.carry_s = []          # lama cubit sampai lepas, tiap angkatan
        self.transfer_s = []       # lama angkatan yang berakhir di sisi seberang
        self.blocks = self._fresh_blocks()

    def _fresh_blocks(self):
        s = self.s
        return [{"x": -3.0 + 0.62 * k, "y": FLOOR - s / 2, "vy": 0.0, "grounded": True, "side": 0,
                 "from_side": 0, "grab_t": None, "drop_h": 0.0, "lift": 0.0, "fly": False} for k in range(N_BLOCKS)]

    # ---- fisika sederhana
    def _rest_level(self, b):
        """Tinggi (y) tempat balok b berhenti: dasar, puncak sekat, atau puncak balok lain."""
        s = self.s
        half = DIV_HALF + s / 2
        level = FLOOR - s / 2
        if abs(b["x"]) < half and b["y"] + s / 2 <= self.top_y + 0.05:
            level = min(level, self.top_y - s / 2)
        for o in self.blocks:
            if o is b or o is self.held:
                continue
            if abs(o["x"] - b["x"]) < 0.9 * s and o["y"] > b["y"] - 0.3 * s:
                level = min(level, o["y"] - s)
        return level

    def _land(self, b, t):
        b["side"] = 1 if b["x"] > 0 else 0
        if b["fly"]:
            if b["drop_h"] > DROP_H:
                self.dropped += 1
            if b["from_side"] == 0 and b["side"] == 1 and b["grab_t"] is not None:
                self.transfer_s.append(t - b["grab_t"])
            b["fly"] = False

    def _step_free(self, b, dt, t):
        s = self.s
        half = DIV_HALF + s / 2
        rest = self._rest_level(b)
        if not b["grounded"] or b["y"] < rest - 1e-3:
            b["vy"] += G * dt
            b["y"] += b["vy"] * dt
            b["grounded"] = False
            rest = self._rest_level(b)
            if b["y"] >= rest:
                b["y"], b["vy"], b["grounded"] = rest, 0.0, True
                self._land(b, t)
        # balok yang bertumpu di puncak sekat tergelincir ke sisi terdekat
        if b["grounded"] and abs(b["x"]) < half and abs(b["y"] + s / 2 - self.top_y) < 0.02:
            b["x"] += (1 if b["x"] > 0 else -1) * 1.2 * dt + (0.01 if b["x"] == 0 else 0)
            b["grounded"] = False
            b["fly"] = True

    # ---- per frame
    def update(self, p, calib, running, t, aspect):
        dt = 0.0 if self.prev_t is None else max(0.0, min(t - self.prev_t, 0.1))
        self.prev_t = t
        s = self.s
        on, pt = self.pinch.read(p, calib, aspect)
        edge = on and not self.was_on
        self.was_on = on
        if running:
            self.active_s += dt

        if self.held is not None and (not on or not running):
            self._release(t)
        if edge and running and self.held is None and pt is not None:
            reach = 0.9 * s + 0.15
            best, bd = None, reach
            for b in self.blocks:
                d = math.hypot(b["x"] - pt[0], b["y"] - pt[1])
                if d < bd:
                    best, bd = b, d
            if best is not None:
                self.held = best
                best.update(grab_t=t, from_side=1 if best["x"] > 0 else 0, lift=0.0, fly=True, vy=0.0, grounded=False)
        if self.held is not None and pt is not None:
            b = self.held
            tx, ty = pt
            half = DIV_HALF + s / 2
            low = b["y"] + s / 2 > self.top_y + 1e-3          # posisi sebelumnya masih di bawah puncak sekat
            crossing = (b["x"] < 0) != (tx < 0) or abs(tx) < half   # lintasan menyilang atau masuk zona sekat
            if crossing and low:
                tx = -half if b["x"] < 0 else half            # dari samping: tertahan sekat, harus diangkat dulu
            elif abs(tx) < half:
                ty = min(ty, self.top_y - s / 2)              # di atas sekat: tidak boleh menembus ke bawah
            ty = min(ty, FLOOR - s / 2)
            b["x"], b["y"] = tx, ty
            b["lift"] = max(b["lift"], (FLOOR - s / 2) - ty)

        for b in self.blocks:
            if b is not self.held:
                self._step_free(b, dt, t)

        done = all(b["side"] == 1 and b["grounded"] and b is not self.held for b in self.blocks)
        if done and running:
            self.rounds += 1
            self.blocks = self._fresh_blocks()
        return self.state(calib, aspect, on)

    def _release(self, t):
        b = self.held
        self.held = None
        self.carry_s.append(t - b["grab_t"])
        b["drop_h"] = max(0.0, self._rest_level(b) - b["y"])
        b["vy"] = 0.0

    # ---- keluaran
    @property
    def moved(self):
        """Balok pindah (total): putaran selesai ditambah balok yang kini ada di sisi kanan."""
        return self.rounds * N_BLOCKS + sum(1 for b in self.blocks if b["side"] == 1 and b["grounded"])

    def per_min(self):
        return round(self.moved / (self.active_s / 60.0), 1) if self.active_s >= RATE_MIN_S else None

    def state(self, calib, aspect, pinching=False):
        s = self.s
        out = {"size": round(s * calib["hs"], 4), "unit": round(calib["hs"], 4), "pinching": pinching,
               "moved": self.moved, "rounds": self.rounds, "per_min": self.per_min(), "dropped": self.dropped,
               "size_key": self.size_key, "divider_key": self.height_key, "active_s": round(self.active_s, 1)}
        out["blocks"] = []
        for k, b in enumerate(self.blocks):
            nx, ny = to_norm(b["x"], b["y"], calib, aspect)
            out["blocks"].append({"x": nx, "y": ny, "held": b is self.held, "side": b["side"], "k": k})
        fx, fy = to_norm(0.0, FLOOR, calib, aspect)
        _, ty = to_norm(0.0, self.top_y, calib, aspect)
        out["box"] = {"cx": fx, "floor": fy, "top": ty, "half_w": round(3.6 * calib["hs"], 4),
                      "div_w": round(2 * DIV_HALF * calib["hs"], 4)}
        return out

    def summary(self):
        return {"ukuran": NAMES[self.size_key], "sekat": self.height_key, "balok_pindah": self.moved, "putaran": self.rounds,
                "balok_per_menit": self.per_min(), "dilepas_dari_tinggi": self.dropped,
                "waktu_angkut_median_s": med(self.transfer_s), "waktu_cubit_median_s": med(self.carry_s),
                "waktu_aktif_s": round(self.active_s, 1)}
