"""
grasp.py - bagian bersama untuk aktivitas pindah-objek (balok.py dan koin.py).

Dunia aktivitas memakai satuan "ukuran tangan" (hs = lebar telapak dalam lebar gambar), sumbu x ke kanan,
sumbu y ke BAWAH, dan titik asal = posisi ujung telunjuk saat sesi dimulai. Dengan satuan ini tata letak
ikut skala tangan pasien, dan bentuk tidak terdistorsi aspek layar.

Deteksi cubit memakai rasio jari (metrics.pinch = jarak ujung jempol-telunjuk / ukuran tangan) dengan
histeresis supaya tidak berkedip. Ambang adalah angka awal; kalibrasi dengan rekaman nyata.
"""
from statistics import median

PINCH_ON = 0.30     # rasio di bawah ini = mulai mencubit
PINCH_OFF = 0.50    # rasio di atas ini = melepas
G = 6.0             # percepatan jatuh (satuan-tangan per detik kuadrat)


class Pinch:
    """Histeresis cubit + titik cubit (tengah ujung jempol dan telunjuk) dalam koordinat dunia aktivitas."""

    def __init__(self):
        self.on = False

    def reset(self):
        self.on = False

    def read(self, p, calib, aspect):
        """Mengembalikan (mencubit, (wx, wy)) atau (False, None) bila tangan tidak terlihat."""
        if not p.get("tracking") or calib is None:
            self.on = False
            return False, None
        ratio = p["metrics"]["pinch"]
        self.on = ratio < (PINCH_OFF if self.on else PINCH_ON)
        lm = p["landmarks"]
        nx = (lm[4][0] + lm[8][0]) / 2.0
        ny = (lm[4][1] + lm[8][1]) / 2.0
        return self.on, to_world(nx, ny, calib, aspect)


def to_world(nx, ny, calib, aspect):
    ox, oy = calib["origin"]
    hs = calib["hs"]
    return ((nx - ox) / hs, (ny - oy) / (aspect * hs))


def to_norm(wx, wy, calib, aspect):
    """Dunia aktivitas -> koordinat gambar ternormalisasi (0-1), untuk digambar di VR."""
    ox, oy = calib["origin"]
    hs = calib["hs"]
    return (round(ox + wx * hs, 4), round(oy + wy * hs * aspect, 4))


def med(xs, nd=2):
    return round(median(xs), nd) if xs else None
