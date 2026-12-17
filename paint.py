"""
paint.py - mesin aktivitas Melukis (tiga tahap: garis berpandu -> bentuk -> lukis bebas).

Tahap:
  garis      : ikuti garis lengkung berpandu
  lingkaran  : gambar lingkaran mengikuti garis berpandu   (bentuk)
  kotak      : gambar kotak mengikuti garis berpandu       (bentuk)
  bebas      : lukis bebas, tanpa garis dan tanpa nilai akurasi

Metrik: akurasi lintasan (skor 0-100 dan RMSE dalam mm) untuk tahap berpandu; waktu aktif dan luas kanvas
yang terlukis untuk semua tahap. Kecepatan dan kehalusan dinilai oleh evaluator.py.
Ambang awal (kecepatan minimum bergerak, ukuran kanvas) perlu dikalibrasi.
"""
import math

import numpy as np

STAGES = {
    "garis": {"nama": "Garis berpandu", "instruksi": "Arahkan kuas perlahan mengikuti garis biru."},
    "lingkaran": {"nama": "Bentuk: lingkaran", "instruksi": "Gambar lingkaran mengikuti garis biru."},
    "kotak": {"nama": "Bentuk: kotak", "instruksi": "Gambar kotak mengikuti garis biru, pelan di sudutnya."},
    "bebas": {"nama": "Lukis bebas", "instruksi": "Lukis bebas sesuai idemu. Pilih warna di HP. Tidak ada nilai akurasi di tahap ini."},
}
MOVE_CMS = 2.0      # di bawah ini kuas dianggap diam
GRID = (24, 18)     # sel penghitung luas kanvas


def guide_points(stage, calib, aspect):
    """Garis target (koordinat ternormalisasi 0-1), None untuk tahap bebas.
    calib['hs'] = ukuran tangan (satuan lebar gambar); sumbu y dikali aspect agar bentuk tetap proporsional."""
    if stage not in ("garis", "lingkaran", "kotak"):
        return None
    ox, oy = calib["origin"]
    h = calib["hs"]
    pts = []
    if stage == "garis":
        a = np.array([ox - 1.8 * h, oy + 0.9 * h * aspect])
        c = np.array([ox, oy - 1.4 * h * aspect])
        b = np.array([ox + 1.8 * h, oy - 0.1 * h * aspect])
        for t in np.linspace(0, 1, 17):
            p = (1 - t) ** 2 * a + 2 * (1 - t) * t * c + t ** 2 * b
            pts.append(p)
    elif stage == "lingkaran":
        cx, cy, r = ox, oy - 0.2 * h * aspect, 1.0 * h
        for th in np.linspace(0, 2 * math.pi, 49):
            pts.append(np.array([cx + r * math.cos(th), cy + r * aspect * math.sin(th)]))
    else:
        cx, cy, r = ox, oy - 0.2 * h * aspect, 1.0 * h
        corners = [(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]
        for (x0, y0), (x1, y1) in zip(corners[:-1], corners[1:]):
            for t in np.linspace(0, 1, 12, endpoint=False):
                pts.append(np.array([cx + r * (x0 + (x1 - x0) * t), cy + r * aspect * (y0 + (y1 - y0) * t)]))
        pts.append(pts[0].copy())
    return [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in pts]


def region(calib, aspect):
    """Kanvas lukis (cx, cy, lebar, tinggi) dalam koordinat ternormalisasi; dipakai server dan VR."""
    ox, oy = calib["origin"]
    h = calib["hs"]
    return [round(ox, 4), round(oy - 0.2 * h * aspect, 4), round(4.4 * h, 4), round(3.2 * h * aspect, 4)]


def _dist_to_polyline(pt, poly):
    best = 1e9
    for i in range(len(poly) - 1):
        a, b = poly[i], poly[i + 1]
        ab = b - a
        denom = float(np.dot(ab, ab)) or 1e-9
        t = max(0.0, min(1.0, float(np.dot(pt - a, ab)) / denom))
        best = min(best, float(np.linalg.norm(pt - (a + t * ab))))
    return best


class PaintEngine:
    def __init__(self, cfg=None):
        self.palm_cm = float(((cfg or {}).get("calibration") or {}).get("palm_cm", 9.5))
        self.stage = "garis"
        self.reset()

    def configure(self, stage=None):
        if stage in STAGES:
            self.stage = stage
            self.reset()

    def cfg_dict(self):
        return {"stage": self.stage}

    def reset(self):
        self.acc = None
        self.sq_mm, self.n_err = 0.0, 0
        self.active_s = 0.0
        self.cells = set()
        self.prev = None

    def update(self, p, calib, running, t):
        """p: payload tangan; mengembalikan keadaan melukis untuk dikirim ke UI/VR."""
        aspect = p.get("aspect", 1.78)
        st = STAGES[self.stage]
        out = {"stage": self.stage, "stage_nama": st["nama"], "instruksi": st["instruksi"],
               "accuracy": None, "rmse_mm": None, "active_s": round(self.active_s, 1),
               "area_pct": self._area(), "region": region(calib, aspect) if calib else None}
        if not p.get("tracking") or calib is None:
            self.prev = None
            return self._fill(out)
        m = p["metrics"]
        w, h = p["frame"]
        hs = max(m["hand_size"], 1.0)
        cm_px = self.palm_cm / hs
        tip = np.array([m["index_tip"][0] * w, m["index_tip"][1] * h])
        speed = 0.0
        if self.prev is not None:
            dt = max(t - self.prev[1], 1e-3)
            speed = float(np.linalg.norm(tip - self.prev[0])) * cm_px / dt
        dt_frame = 0.0 if self.prev is None else min(t - self.prev[1], 0.2)
        self.prev = (tip, t)
        moving = speed > MOVE_CMS
        if running and moving:
            cx, cy, rw, rh = out["region"]
            nx, ny = m["index_tip"]
            if abs(nx - cx) <= rw / 2 and abs(ny - cy) <= rh / 2:
                self.active_s += dt_frame
                gx = int((nx - (cx - rw / 2)) / rw * GRID[0])
                gy = int((ny - (cy - rh / 2)) / rh * GRID[1])
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        if 0 <= gx + dx < GRID[0] and 0 <= gy + dy < GRID[1]:
                            self.cells.add((gx + dx, gy + dy))
            gp = guide_points(self.stage, calib, aspect)
            if gp:
                poly = np.array([[x * w, y * h] for x, y in gp])
                d = _dist_to_polyline(tip, poly)
                a = max(0.0, 1.0 - d / (1.2 * hs))
                self.acc = a if self.acc is None else 0.9 * self.acc + 0.1 * a
                self.sq_mm += (d * cm_px * 10.0) ** 2
                self.n_err += 1
        out["active_s"] = round(self.active_s, 1)
        out["area_pct"] = self._area()
        return self._fill(out)

    def _area(self):
        return round(100.0 * len(self.cells) / (GRID[0] * GRID[1]), 1)

    def _fill(self, out):
        if self.stage != "bebas":
            out["accuracy"] = None if self.acc is None else round(self.acc * 100, 1)
            out["rmse_mm"] = round(math.sqrt(self.sq_mm / self.n_err), 1) if self.n_err else None
        return out

    def summary(self):
        s = self._fill({"accuracy": None, "rmse_mm": None})
        return {"tahap": self.stage, "tahap_nama": STAGES[self.stage]["nama"], "akurasi_pct": s["accuracy"],
                "rmse_mm": s["rmse_mm"], "waktu_aktif_s": round(self.active_s, 1), "luas_pct": self._area()}
