"""
koin.py - mesin aktivitas Memasukkan Koin ke Celengan (tingkat Enabling).

Koin tersebar di nampan sisi kiri, celengan di sisi kanan dengan slot di punggungnya. Pasien meraih satu koin,
mencubitnya (ujung jempol dan telunjuk), mengangkat, mengarahkannya ke slot, lalu melepasnya sampai masuk.
Target tabungan (jumlah koin) memberi tujuan. Nampan diisi ulang bila habis.

Melatih: jangkauan, pinch, dan melepas dengan akurat ke slot sempit. Tanpa gaya. Hanya koin virtual.
Penghitungan oleh mesin ini dari kontak virtual, bukan dari kamera. Pinch objek kecil adalah bagian tersulit
bagi MediaPipe karena jari saling menutup, jadi mulai dengan koin besar.

Gradasi (dipilih terapis sebelum sesi): ukuran koin besar/sedang/kecil dan lebar slot lebar/sedang/sempit.
Metrik: koin per menit, akurasi penempatan (masuk dibagi percobaan), koin jatuh, waktu cubit-lepas.
SEMUA ambang adalah angka awal; kalibrasi dengan rekaman nyata dan arahan fisioterapis.
"""
import math

from grasp import G, Pinch, med, to_norm

N_COINS = 6
FLOOR = 1.2          # permukaan nampan/meja (satuan ukuran-tangan, y ke bawah dari titik awal)
BANK_X = 1.9         # pusat celengan
BANK_HALF = 0.85     # setengah lebar badan celengan
BANK_H = 1.0         # tinggi celengan
SIZES = {"besar": 0.50, "sedang": 0.38, "kecil": 0.30}
SLOTS = {"lebar": 1.2, "sedang": 0.9, "sempit": 0.65}
ATTEMPT_LIFT = 0.4   # koin yang sudah diangkat lebih dari ini dan dilepas dekat celengan = satu percobaan
DROP_H = 0.5         # dilepas dari ketinggian ini di luar slot = koin jatuh
RATE_MIN_S = 10.0
NAMES = {"besar": "Koin besar", "sedang": "Koin sedang", "kecil": "Koin kecil"}


class KoinEngine:
    def __init__(self, cfg=None):
        c = (cfg or {}).get("koin", {})
        self.size_key = c.get("size") if c.get("size") in SIZES else "besar"
        self.slot_key = c.get("slot") if c.get("slot") in SLOTS else "lebar"
        self.target = int(c.get("target", 20))
        self.pinch = Pinch()
        self.reset()

    def configure(self, size=None, slot=None):
        if size in SIZES:
            self.size_key = size
        if slot in SLOTS:
            self.slot_key = slot
        self.reset()

    def cfg_dict(self):
        return {"size": self.size_key, "slot": self.slot_key}

    @property
    def d(self):
        return SIZES[self.size_key]

    @property
    def slot_w(self):
        return SLOTS[self.slot_key]

    @property
    def top_y(self):
        return FLOOR - BANK_H

    def reset(self):
        self.pinch.reset()
        self.was_on = False
        self.prev_t = None
        self.held = None
        self.saved = 0
        self.attempts = 0
        self.dropped = 0
        self.active_s = 0.0
        self.hold_s = []
        self.fx = []              # animasi singkat: koin yang baru masuk (untuk bunyi/efek di VR)
        self.coins = self._fresh_coins()

    def _fresh_coins(self):
        d = self.d
        return [{"x": -3.1 + 0.52 * k, "y": FLOOR - d / 2, "vy": 0.0, "grounded": True, "grab_t": None,
                 "lift": 0.0, "fly": False, "drop_h": 0.0} for k in range(N_COINS)]

    # ---- fisika
    def _rest_level(self, c):
        d = self.d
        level = FLOOR - d / 2
        if abs(c["x"] - BANK_X) < BANK_HALF + d / 2 and c["y"] + d / 2 <= self.top_y + 0.05:
            level = min(level, self.top_y - d / 2)       # bertumpu di punggung celengan
        return level

    def _step_free(self, c, dt):
        d = self.d
        rest = self._rest_level(c)
        if not c["grounded"] or c["y"] < rest - 1e-3:
            c["vy"] += G * dt
            c["y"] += c["vy"] * dt
            c["grounded"] = False
            rest = self._rest_level(c)
            if c["y"] >= rest:
                c["y"], c["vy"], c["grounded"] = rest, 0.0, True
                c["fly"] = False
        # koin yang bertumpu di punggung celengan (di luar slot) tergelincir ke sisi terdekat
        if c["grounded"] and abs(c["y"] + d / 2 - self.top_y) < 0.02 and abs(c["x"] - BANK_X) < BANK_HALF + d / 2:
            c["x"] += (1 if c["x"] >= BANK_X else -1) * 1.2 * dt
            c["grounded"] = False

    def _in_slot(self, c):
        d = self.d
        tol = max(0.0, (self.slot_w - d) / 2.0)
        return abs(c["x"] - BANK_X) <= tol and self.top_y - 1.1 <= c["y"] <= self.top_y + 0.1

    # ---- per frame
    def update(self, p, calib, running, t, aspect):
        dt = 0.0 if self.prev_t is None else max(0.0, min(t - self.prev_t, 0.1))
        self.prev_t = t
        d = self.d
        on, pt = self.pinch.read(p, calib, aspect)
        edge = on and not self.was_on
        self.was_on = on
        self.fx = []
        if running:
            self.active_s += dt

        if self.held is not None and (not on or not running):
            self._release(t)
        if edge and running and self.held is None and pt is not None:
            reach = d + 0.2
            best, bd = None, reach
            for c in self.coins:
                dist = math.hypot(c["x"] - pt[0], c["y"] - pt[1])
                if dist < bd:
                    best, bd = c, dist
            if best is not None:
                self.held = best
                best.update(grab_t=t, lift=0.0, fly=True, vy=0.0, grounded=False)
        if self.held is not None and pt is not None:
            c = self.held
            tx, ty = pt
            half = BANK_HALF + d / 2
            low = c["y"] + d / 2 > self.top_y + 1e-3
            crossing = (c["x"] < BANK_X) != (tx < BANK_X) or abs(tx - BANK_X) < half
            if crossing and low:
                tx = BANK_X - half if c["x"] < BANK_X else BANK_X + half   # dari samping: tertahan badan celengan
            elif abs(tx - BANK_X) < half:
                ty = min(ty, self.top_y - d / 2)         # di atas celengan: melayang di atas slot
            ty = min(ty, FLOOR - d / 2)
            c["x"], c["y"] = tx, ty
            c["lift"] = max(c["lift"], (FLOOR - d / 2) - ty)

        for c in list(self.coins):
            if c is not self.held:
                self._step_free(c, dt)
        if not self.coins and running:
            self.coins = self._fresh_coins()
        return self.state(calib, aspect, on)

    def _release(self, t):
        c = self.held
        self.held = None
        self.hold_s.append(t - c["grab_t"])
        near_bank = abs(c["x"] - BANK_X) < BANK_HALF + self.d
        if c["lift"] > ATTEMPT_LIFT and near_bank:
            self.attempts += 1
            if self._in_slot(c):
                self.saved += 1
                self.fx.append({"event": "masuk", "x": c["x"]})
                self.coins.remove(c)
                return
        c["drop_h"] = max(0.0, self._rest_level(c) - c["y"])
        if c["lift"] > ATTEMPT_LIFT and c["drop_h"] > DROP_H:
            self.dropped += 1
        c["vy"] = 0.0
        c["grounded"] = False
        c["fly"] = True

    # ---- keluaran
    def per_min(self):
        return round(self.saved / (self.active_s / 60.0), 1) if self.active_s >= RATE_MIN_S else None

    def accuracy(self):
        return round(100.0 * self.saved / self.attempts, 1) if self.attempts else None

    def state(self, calib, aspect, pinching=False):
        d = self.d
        out = {"size": round(d * calib["hs"], 4), "unit": round(calib["hs"], 4), "pinching": pinching,
               "saved": self.saved, "target": self.target, "per_min": self.per_min(), "accuracy": self.accuracy(),
               "attempts": self.attempts, "dropped": self.dropped, "size_key": self.size_key, "slot_key": self.slot_key,
               "active_s": round(self.active_s, 1), "fx": self.fx}
        out["coins"] = []
        for k, c in enumerate(self.coins):
            nx, ny = to_norm(c["x"], c["y"], calib, aspect)
            out["coins"].append({"x": nx, "y": ny, "held": c is self.held, "k": k})
        bx, by = to_norm(BANK_X, self.top_y, calib, aspect)
        _, fy = to_norm(BANK_X, FLOOR, calib, aspect)
        out["bank"] = {"cx": bx, "top": by, "floor": fy, "half_w": round(BANK_HALF * calib["hs"], 4),
                       "slot_w": round(self.slot_w * calib["hs"], 4)}
        tx, _ = to_norm(-1.8, FLOOR, calib, aspect)
        out["tray"] = {"cx": tx, "floor": fy, "half_w": round(1.5 * calib["hs"], 4)}
        return out

    def summary(self):
        return {"ukuran": NAMES[self.size_key], "slot": self.slot_key, "koin_masuk": self.saved, "target_koin": self.target,
                "koin_per_menit": self.per_min(), "akurasi_penempatan_pct": self.accuracy(), "percobaan": self.attempts,
                "koin_jatuh": self.dropped, "waktu_cubit_median_s": med(self.hold_s), "waktu_aktif_s": round(self.active_s, 1)}
