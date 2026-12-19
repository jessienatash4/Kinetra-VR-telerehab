"""
validate_goniometer.py - mengukur seberapa akurat sudut sendi jari Kinetra dibanding goniometer.

Hasilnya adalah angka yang boleh dikutip: MAE (derajat), bias, batas kesepakatan Bland-Altman, ICC,
dan persentase pengukuran yang selisihnya <= 5 derajat dan <= 10 derajat dari goniometer.

Alur (detail di docs/validasi-goniometer.md):
    python tools/validate_goniometer.py template --subjects S01 S02 S03      # buat lembar isian goniometer
    python tools/validate_goniometer.py capture --subject S01 --pose ekstensi   # rekam sudut Kinetra (3 detik)
    (isi kolom goniometer_deg pada data/validation/goniometer.csv)
    python tools/validate_goniometer.py analyze                              # hitung hasil
    python tools/validate_goniometer.py selftest                             # uji rumus dengan data sintetis

Konvensi: 0 derajat = ekstensi penuh, sudut positif = fleksi (sama dengan goniometer klinis).
CATATAN: ini validasi pada relawan sehat dengan pose statis. Hasilnya tidak otomatis berlaku untuk tangan
pasien atau gerakan cepat.
"""
import argparse
import csv
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VAL = ROOT / "data" / "validation"
KIN = VAL / "kinetra_angles.csv"
GON = VAL / "goniometer.csv"

POSES = ["ekstensi", "fleksi_sedang", "fleksi_penuh"]      # tangan rata, setengah menggenggam, menggenggam
FINGERS_ALL = ["Jempol", "Telunjuk", "Tengah", "Manis", "Kelingking"]
JOINTS = {"Jempol": ["mcp", "ip"], "Telunjuk": ["mcp", "pip", "dip"], "Tengah": ["mcp", "pip", "dip"],
          "Manis": ["mcp", "pip", "dip"], "Kelingking": ["mcp", "pip", "dip"]}
KEY = ("subject", "hand", "pose", "finger", "joint")


def joint_label(finger, joint):
    return ("jempol_" if finger == "Jempol" else "jari_") + joint


# ------------------------------------------------------------------ statistik
def icc_2_1(a, b):
    """ICC(2,1): dua rater (Kinetra dan goniometer), efek acak, kesepakatan absolut."""
    x = np.column_stack([a, b]).astype(float)
    n, k = x.shape
    if n < 3:
        return float("nan")
    gm = x.mean()
    msr = k * ((x.mean(axis=1) - gm) ** 2).sum() / (n - 1)
    msc = n * ((x.mean(axis=0) - gm) ** 2).sum() / (k - 1)
    sse = ((x - x.mean(axis=1, keepdims=True) - x.mean(axis=0, keepdims=True) + gm) ** 2).sum()
    mse = sse / ((n - 1) * (k - 1))
    den = msr + (k - 1) * mse + k * (msc - mse) / n
    return float((msr - mse) / den) if den > 0 else float("nan")


def stats(kin, gon):
    kin, gon = np.asarray(kin, float), np.asarray(gon, float)
    d = kin - gon
    n = len(d)
    sd = float(d.std(ddof=1)) if n > 1 else float("nan")
    bias = float(d.mean())
    return {
        "n": int(n), "mae": float(np.abs(d).mean()), "rmse": float(math.sqrt((d ** 2).mean())), "bias": bias,
        "loa_low": bias - 1.96 * sd, "loa_high": bias + 1.96 * sd, "icc": icc_2_1(kin, gon),
        "r": float(np.corrcoef(kin, gon)[0, 1]) if n > 2 else float("nan"),
        "within5": float((np.abs(d) <= 5).mean() * 100), "within10": float((np.abs(d) <= 10).mean() * 100),
    }


def fmt(s):
    return (f"n={s['n']}  MAE={s['mae']:.1f}°  RMSE={s['rmse']:.1f}°  bias={s['bias']:+.1f}°  "
            f"LoA=[{s['loa_low']:+.1f}, {s['loa_high']:+.1f}]°  ICC={s['icc']:.2f}  r={s['r']:.2f}  "
            f"≤5°: {s['within5']:.0f}%  ≤10°: {s['within10']:.0f}%")


def report(pairs, title, dummy=False):
    """pairs: list of (joint_label, kinetra, goniometer). Mengembalikan teks markdown."""
    lines = [f"# {title}", ""]
    allk = [p[1] for p in pairs]
    allg = [p[2] for p in pairs]
    s = stats(allk, allg)
    lines += ["## Ringkasan (semua sendi)", "", fmt(s), "",
              ("**DATA DUMMY (SINTETIS): angka ini hasil simulasi, BUKAN hasil validasi dan tidak boleh dikutip.**" if dummy else
               f"**Kalimat untuk slide:** {s['within10']:.0f}% pengukuran sudut sendi Kinetra berada dalam ±10° dari goniometer "
               f"(MAE {s['mae']:.1f}°, ICC {s['icc']:.2f}, n = {s['n']} pasang pengukuran)."), "",
              "## Per jenis sendi", "", "| Sendi | n | MAE (°) | Bias (°) | LoA bawah | LoA atas | ICC | ≤5° (%) | ≤10° (%) |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for lab in sorted({p[0] for p in pairs}):
        sub = [p for p in pairs if p[0] == lab]
        t = stats([p[1] for p in sub], [p[2] for p in sub])
        lines.append(f"| {lab} | {t['n']} | {t['mae']:.1f} | {t['bias']:+.1f} | {t['loa_low']:+.1f} | {t['loa_high']:+.1f} | "
                     f"{t['icc']:.2f} | {t['within5']:.0f} | {t['within10']:.0f} |")
    lines += ["", "Konvensi: selisih = Kinetra dikurangi goniometer. LoA = batas kesepakatan Bland-Altman (bias ± 1,96 SD).",
              "Hasil berlaku untuk relawan dan pose yang diuji; jangan digeneralisasi ke pasien atau gerakan cepat."]
    return "\n".join(lines), s


# ------------------------------------------------------------------ berkas
def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        w.writerows(rows)


def cmd_template(a):
    fingers = FINGERS_ALL if a.fingers == "all" else ["Jempol", "Telunjuk"]
    rows = [dict(subject=s, hand=a.hand, pose=p, finger=f, joint=j, goniometer_deg="")
            for s in a.subjects for p in POSES for f in fingers for j in JOINTS[f]]
    if GON.exists() and not a.force:
        sys.exit(f"{GON} sudah ada. Pakai --force untuk menambahkan baris baru di akhir berkas.")
    write_csv(GON, rows, list(KEY) + ["goniometer_deg"])
    print(f"{len(rows)} baris ditulis ke {GON}. Isi kolom goniometer_deg (derajat fleksi; 0 = ekstensi penuh).")


def cmd_capture(a):
    import cv2
    from tracker import HandTracker
    tr = HandTracker(demo=a.demo)
    cap = None
    if not a.demo:
        cap = cv2.VideoCapture(a.cam)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        if not cap.isOpened():
            sys.exit("Kamera tidak bisa dibuka. Coba --cam 1, atau --demo untuk uji tanpa kamera.")
    t0 = time.time()
    samples = []
    print(f"Pose '{a.pose}' untuk {a.subject}. Tahan pose; hitung mundur {a.countdown} detik, lalu rekam {a.seconds} detik.")
    while True:
        now = time.time() - t0
        if a.demo:
            frame = None
        else:
            ok, frame = cap.read()
            if not ok:
                continue
        payload, annotated = tr.step(frame, now)
        phase = "siap" if now < a.countdown else "REKAM"
        if now >= a.countdown and payload.get("tracking"):
            hands = [h for h in payload["hands"] if h["hand"] == a.hand]
            if hands:
                samples.append(hands[0]["metrics"]["joints"])
        if not a.no_window:
            txt = f"{phase} {max(0.0, a.countdown - now):.0f}s  sampel={len(samples)}  (q = batal)"
            cv2.putText(annotated, txt, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            cv2.imshow("Kinetra validasi", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                sys.exit("Dibatalkan.")
        if now >= a.countdown + a.seconds:
            break
        if a.demo:
            time.sleep(1 / 30)
    if cap is not None:
        cap.release()
    cv2.destroyAllWindows()
    if len(samples) < 20:
        sys.exit(f"Hanya {len(samples)} frame berisi tangan {a.hand}. Perbaiki cahaya dan posisi tangan, lalu ulangi.")
    rows = []
    for finger, joints in JOINTS.items():
        for j in joints:
            v = np.array([s[finger][j] for s in samples], float)
            rows.append(dict(subject=a.subject, hand=a.hand, pose=a.pose, finger=finger, joint=j,
                             kinetra_deg=round(float(v.mean()), 2), kinetra_sd=round(float(v.std()), 2), n_frames=len(v)))
    write_csv(KIN, rows, list(KEY) + ["kinetra_deg", "kinetra_sd", "n_frames"])
    print(f"{len(samples)} frame direkam. Sudut Kinetra disimpan ke {KIN}")
    for r in rows[:5]:
        print(f"  {r['finger']:<10} {r['joint']:<4} {r['kinetra_deg']:6.1f}° (SD {r['kinetra_sd']:.1f})")


def load_pairs(kin_path=KIN, gon_path=GON):
    kin = {tuple(r[k] for k in KEY): float(r["kinetra_deg"]) for r in read_csv(kin_path)}
    pairs, miss = [], 0
    for r in read_csv(gon_path):
        if str(r.get("goniometer_deg", "")).strip() == "":
            miss += 1
            continue
        key = tuple(r[k] for k in KEY)
        if key in kin:
            pairs.append((joint_label(r["finger"], r["joint"]), kin[key], float(r["goniometer_deg"])))
        else:
            miss += 1
    return pairs, miss


def cmd_analyze(a):
    global VAL, KIN, GON
    if a.dir:
        VAL = Path(a.dir)
        KIN, GON = VAL / "kinetra_angles.csv", VAL / "goniometer.csv"
    if not KIN.exists() or not GON.exists():
        sys.exit("Butuh data/validation/kinetra_angles.csv (hasil capture) dan goniometer.csv (hasil template + isian).")
    pairs, miss = load_pairs(KIN, GON)
    if len(pairs) < 10:
        sys.exit(f"Baru {len(pairs)} pasangan lengkap (butuh minimal 10, idealnya 100 atau lebih). Belum diisi/tidak cocok: {miss}.")
    text, s = report(pairs, "CONTOH DUMMY (sintetis), bukan hasil validasi" if a.dummy else "Validasi sudut sendi Kinetra terhadap goniometer",
                     dummy=a.dummy)
    out = VAL / "summary.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nTersimpan di {out}. Baris belum lengkap/tidak cocok: {miss}")


def cmd_selftest(a):
    """Uji rumus dengan data sintetis. BUKAN hasil validasi."""
    rng = np.random.default_rng(0)
    true = rng.uniform(0, 100, 600)
    kin = true + 2.0 + rng.normal(0, 6.0, true.size)       # bias +2, SD kesalahan 6
    labs = rng.choice(["jari_pip", "jari_mcp", "jari_dip"], true.size)
    s = stats(kin, true)
    print("Data sintetis (bias +2°, SD 6°). " + fmt(s))
    exp_within10 = 50 * (math.erf((10 - 2) / (6 * math.sqrt(2))) - math.erf((-10 - 2) / (6 * math.sqrt(2))))
    ok = abs(s["bias"] - 2) < 0.6 and abs((s["loa_high"] - s["loa_low"]) / 2 - 1.96 * 6) < 1.5 and s["icc"] > 0.9
    print("Rumus lolos uji" if ok else "Rumus GAGAL uji")
    print(f"Perkiraan teoretis ≤10° ≈ {exp_within10:.0f}%, terukur {s['within10']:.0f}%")
    text, _ = report(list(zip(labs, kin, true)), "SINTETIS - bukan hasil validasi")
    print("\n" + text.split("## Per jenis sendi")[0])
    sys.exit(0 if ok else 1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("template"); t.add_argument("--subjects", nargs="+", required=True)
    t.add_argument("--hand", default="Right", choices=["Right", "Left"]); t.add_argument("--fingers", default="index", choices=["index", "all"])
    t.add_argument("--force", action="store_true"); t.set_defaults(fn=cmd_template)
    c = sub.add_parser("capture"); c.add_argument("--subject", required=True); c.add_argument("--pose", required=True, choices=POSES)
    c.add_argument("--hand", default="Right", choices=["Right", "Left"]); c.add_argument("--cam", type=int, default=0)
    c.add_argument("--countdown", type=float, default=3.0); c.add_argument("--seconds", type=float, default=3.0)
    c.add_argument("--demo", action="store_true", help="tanpa kamera (uji alat)"); c.add_argument("--no-window", action="store_true")
    c.set_defaults(fn=cmd_capture)
    an = sub.add_parser("analyze")
    an.add_argument("--dir", help="folder berisi kinetra_angles.csv dan goniometer.csv (bawaan: data/validation)")
    an.add_argument("--dummy", action="store_true", help="tandai hasil sebagai data dummy (tanpa kalimat untuk dikutip)")
    an.set_defaults(fn=cmd_analyze)
    sub.add_parser("selftest").set_defaults(fn=cmd_selftest)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
