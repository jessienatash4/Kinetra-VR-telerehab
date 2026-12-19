"""
make_dummy_validation.py - membuat DATA DUMMY (sintetis) untuk mencoba alur validasi goniometer.

Data ini diacak dengan seed tetap. BUKAN hasil pengukuran, tidak boleh dikutip sebagai akurasi Kinetra.
Keluaran: data/validation/contoh_dummy/{kinetra_angles.csv, goniometer.csv, summary.md, README.md}

    python tools/make_dummy_validation.py              # 20 relawan, tangan kanan
    python tools/make_dummy_validation.py --subjects 30 --seed 7
"""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_goniometer as vg  # noqa: E402

# sudut "benar" tipikal (derajat fleksi) per pose dan sendi; 0 = ekstensi penuh
TRUE = {
    "ekstensi": {"jempol_mcp": 5, "jempol_ip": 5, "jari_mcp": 5, "jari_pip": 5, "jari_dip": 5},
    "fleksi_sedang": {"jempol_mcp": 25, "jempol_ip": 30, "jari_mcp": 45, "jari_pip": 60, "jari_dip": 35},
    "fleksi_penuh": {"jempol_mcp": 45, "jempol_ip": 55, "jari_mcp": 85, "jari_pip": 100, "jari_dip": 70},
}
# kesalahan Kinetra yang disimulasikan: (bias, SD) per jenis sendi; sendi ujung lebih sulit dilacak
ERR = {"jempol_mcp": (1.5, 6.0), "jempol_ip": (2.0, 7.0), "jari_mcp": (-1.0, 5.0), "jari_pip": (1.0, 5.5), "jari_dip": (3.0, 8.0)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--subjects", type=int, default=20)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default=str(vg.ROOT / "data" / "validation" / "contoh_dummy"))
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    kin_rows, gon_rows = [], []
    for i in range(1, a.subjects + 1):
        sid = f"D{i:02d}"                       # awalan D = dummy
        flex_scale = rng.normal(1.0, 0.08)      # variasi antar-orang
        for pose in vg.POSES:
            for finger in ("Jempol", "Telunjuk"):
                for joint in vg.JOINTS[finger]:
                    lab = vg.joint_label(finger, joint)
                    truth = max(0.0, TRUE[pose][lab] * flex_scale + rng.normal(0, 3.0))
                    gon = round(truth + rng.normal(0, 1.5), 1)                 # goniometer: kesalahan kecil
                    bias, sd = ERR[lab]
                    kin = round(max(0.0, truth + bias + rng.normal(0, sd)), 2)
                    key = dict(subject=sid, hand="Right", pose=pose, finger=finger, joint=joint)
                    gon_rows.append({**key, "goniometer_deg": gon})
                    kin_rows.append({**key, "kinetra_deg": kin, "kinetra_sd": round(abs(rng.normal(1.2, 0.4)), 2), "n_frames": int(rng.integers(70, 90))})
    for name, rows, fields in (("goniometer.csv", gon_rows, list(vg.KEY) + ["goniometer_deg"]),
                               ("kinetra_angles.csv", kin_rows, list(vg.KEY) + ["kinetra_deg", "kinetra_sd", "n_frames"])):
        with open(out / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
    pairs, _ = vg.load_pairs(out / "kinetra_angles.csv", out / "goniometer.csv")
    text, s = vg.report(pairs, "CONTOH DUMMY (sintetis), bukan hasil validasi", dummy=True)
    (out / "summary.md").write_text(text, encoding="utf-8")
    (out / "README.md").write_text(
        "# Data dummy validasi goniometer\n\n"
        "**SINTETIS.** Semua angka di folder ini dibuat oleh `tools/make_dummy_validation.py` (seed tetap) hanya untuk mencoba alur "
        "`validate_goniometer.py analyze` dan format berkas. Tidak ada relawan dan tidak ada pengukuran nyata. "
        "Jangan dikutip sebagai akurasi Kinetra; angka akurasi hanya boleh berasal dari `data/validation/` setelah pengukuran sungguhan.\n\n"
        "Cara membaca ulang: `python tools/validate_goniometer.py analyze --dir data/validation/contoh_dummy --dummy`\n",
        encoding="utf-8")
    print(f"{len(pairs)} pasang dummy ditulis ke {out}")
    print(vg.fmt(s))


if __name__ == "__main__":
    main()
