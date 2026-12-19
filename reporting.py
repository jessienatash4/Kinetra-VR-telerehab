"""
reporting.py - penyimpanan sesi, rekaman mentah (baseline), rekomendasi, ekspor CSV.

Semua data disimpan LOKAL di folder data/ (data kesehatan: jangan diunggah tanpa persetujuan pengguna).
  data/sessions.jsonl        satu baris JSON per sesi (ringkasan + rekomendasi)
  data/sessions/<id>.csv     sampel 2 Hz per sesi
  data/raw/<label>_<waktu>.csv  rekaman mentah per frame (skema bagian 1.6 dokumen serah-terima)
"""
import csv
import io
import json
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path

DATA = Path(os.environ.get("KINETRA_DATA") or (Path(__file__).parent / "data"))
SESS_DIR = DATA / "sessions"
RAW_DIR = DATA / "raw"
JSONL = DATA / "sessions.jsonl"
_lock = threading.Lock()

FINGER_NAMES = ["Jempol", "Telunjuk", "Tengah", "Manis", "Kelingking"]
SAMPLE_COLS = ["t_detik", "fleksibilitas_pct", "kelancaran_pct", "jitter", "kecepatan_cms",
               "fleksi_puncak_deg", "akurasi_pct", "repetisi"]
SUMMARY_COLS = ["id", "waktu", "pasien", "aktivitas", "tangan", "durasi_detik", "repetisi",
                "fleksibilitas_pct", "kelancaran_pct", "jitter", "kecepatan_cms", "rom_deg", "akurasi_pct"]


def ensure_dirs():
    for d in (DATA, SESS_DIR, RAW_DIR):
        d.mkdir(parents=True, exist_ok=True)


def safe_name(s, default="x"):
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", str(s or "")).strip("-")
    return s[:40] or default


# ------------------------------------------------------------------ rekomendasi
def recommend(rec, history, cfg):
    """Aturan awal (bagian 1.9 dokumen). Bukan diagnosis; keputusan akhir ada pada fisioterapis."""
    tg, cal = cfg["targets"], cfg["calibration"]
    items = []
    good = True
    if rec["jitter"] >= cal["jitter_bad"]:
        items.append("Titik tangan banyak bergetar. Periksa cahaya dan jarak tangan ke kamera sebelum menilai hasil sesi ini.")
        good = False
    is_mirror = rec.get("aktivitas") == "mirror"
    no_flex = is_mirror or rec.get("aktivitas") in ("balok", "koin")   # skor aktivitas ini bukan fleksi jari
    if not no_flex and rec["flex_pct"] < tg["flex_pct"]:
        items.append("Rentang gerak di bawah target. Ulangi latihan dengan target gerak lebih kecil, lalu naikkan bertahap.")
        good = False
    if rec["smooth_pct"] < tg["smooth_pct"]:
        items.append("Gerakan masih patah-patah. Turunkan kecepatan tugas dan beri umpan balik gerakan halus.")
        good = False
    if rec["speed_cms"] < 0.4 * tg["speed_cms"]:
        items.append("Kecepatan gerak rendah. Wajar di tahap awal; naikkan pelan-pelan seiring gerakan makin halus.")
    if rec.get("accuracy_pct") is not None and rec["accuracy_pct"] < 60:
        items.append("Ketepatan mengikuti garis target masih rendah. Perlambat gerakan dan ikuti garis dengan halus.")
        good = False
    pa = rec.get("melukis")
    if pa:
        if pa["tahap"] == "bebas":
            items.append(f"Tahap lukis bebas: waktu aktif {pa['waktu_aktif_s']} dtk, kanvas terlukis {pa['luas_pct']}%. Tidak ada nilai akurasi di tahap ini.")
        elif pa.get("rmse_mm") is not None:
            items.append(f"Simpangan lintasan dari garis (RMSE) {pa['rmse_mm']} mm pada tahap {pa['tahap_nama'].lower()}. "
                         "Bila akurasi sudah stabil, fisioterapis dapat menaikkan ke tahap berikutnya.")
    bl = rec.get("balok")
    if bl:
        rate = bl["balok_per_menit"]
        items.append(f"Memindahkan balok ({bl['ukuran'].lower()}, sekat {bl['sekat']}): {bl['balok_pindah']} balok pindah"
                     + (f", {rate} balok per menit" if rate is not None else "")
                     + f", {bl['dilepas_dari_tinggi']} dilepas dari ketinggian. Skor ini dihitung mesin VR dan belum setara Box and Block Test sebelum ada studi validitas.")
        if bl["dilepas_dari_tinggi"] and bl["balok_pindah"] and bl["dilepas_dari_tinggi"] > bl["balok_pindah"] / 2:
            items.append("Banyak balok dilepas dari ketinggian. Latih melepas lebih dekat ke dasar kotak, atau pakai balok lebih besar.")
            good = False
        items.append("Gradasi: balok besar ke kecil, sekat lebih tinggi, lalu tangan non-dominan. Skenario yang sama dapat dilatih di kit dengan genggam melawan tahanan.")
    ko = rec.get("koin")
    if ko:
        acc = ko["akurasi_penempatan_pct"]
        items.append(f"Memasukkan koin ({ko['ukuran'].lower()}, slot {ko['slot']}): {ko['koin_masuk']} dari target {ko['target_koin']} koin"
                     + (f", akurasi penempatan {acc}% dari {ko['percobaan']} percobaan" if acc is not None else "")
                     + ". Pinch objek kecil adalah bagian tersulit bagi webcam; pakai koin besar bila titik jari melompat.")
        if acc is not None and acc < 50:
            items.append("Akurasi penempatan rendah. Lebarkan slot atau perbesar koin dulu, lalu persempit bertahap.")
            good = False
        items.append("Skenario yang sama dapat dilanjutkan di kit dengan pinch melawan tahanan (mis. penjepit berpegas).")
    mi = rec.get("mirror")
    if mi:
        reps_tot = sum(mi["repetisi_per_tugas"].values())
        if reps_tot and mi["repetisi_sesuai_tempo"] / reps_tot < 0.6:
            items.append("Banyak repetisi sisi sehat terlalu cepat. Pakai tempo lambat agar bayangan cermin terlihat meyakinkan.")
            good = False
        if mi["kesempatan_ikut"] == 0:
            items.append("Belum ada kesempatan ukur sisi terdampak (tidak terlihat webcam atau sudah bergerak sebelum sisi sehat). Pastikan kedua tangan terlihat.")
        elif mi["ikut_bergerak"] == 0:
            items.append("Sisi terdampak belum terlihat ikut bergerak. Wajar di tahap awal; jangan dipaksa, lanjutkan bertahap.")
        else:
            lat = mi["latensi_onset_median_s"]
            items.append(f"Sisi terdampak mulai ikut bergerak pada {mi['ikut_bergerak']} dari {mi['kesempatan_ikut']} kesempatan"
                         + (f" (latensi median {lat} dtk)" if lat is not None else "")
                         + ". Catat untuk fisioterapis; gerakan yang sama bisa dilatih aktif melawan tahanan di kit.")
        items.append("Terapi cermin adalah pelengkap. Nilai Fugl-Meyer UE dan ARAT sebelum dan sesudah program; tonus (MAS) dinilai terapis.")
    low = sorted(((v["pct"], k) for k, v in (rec.get("rom_sendi") or {}).items()
                  if v.get("pct") is not None and v["pct"] < tg["flex_pct"] and not no_flex))[:3]
    if low:
        names = ", ".join(f"{k.replace('.', ' ')} ({p:.0f}% dari batas normatif)" for p, k in low)
        items.append(f"Sendi dengan rentang paling jauh dari batas normatif: {names}. Fokuskan latihan pada sendi ini, "
                     "target akhir ditentukan fisioterapis.")
    prev = [h for h in history if h.get("pasien") == rec.get("pasien") and h.get("aktivitas") == rec.get("aktivitas")]
    if good:
        if prev and prev[-1].get("baik"):
            items.append("Dua sesi berturut-turut baik. Pertimbangkan aktivitas atau tingkat kesulitan berikutnya (konfirmasi fisioterapis).")
        else:
            items.append("Hasil sesi ini baik. Pertahankan dan ulangi sesi berikutnya untuk memastikan konsistensi.")
    items.append("Sistem ini alat bantu latihan dan pemantauan, bukan alat diagnosis. Keputusan akhir ada pada tenaga medis.")
    return good, items


# ----------------------------------------------------------------- simpan/baca
def load_sessions():
    ensure_dirs()
    out = []
    if JSONL.exists():
        with _lock, open(JSONL, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    return out


def save_session(summary, rows, meta, cfg):
    """summary dari SessionRecorder.summary(); rows = recorder.rows; meta: pasien, nama aktivitas, mulai."""
    ensure_dirs()
    history = load_sessions()
    sid = datetime.fromtimestamp(meta["started"]).strftime("%Y%m%d-%H%M%S")
    rec = {
        "id": sid,
        "waktu": datetime.fromtimestamp(meta["started"]).isoformat(timespec="seconds"),
        "pasien": meta.get("patient") or "-",
        "aktivitas": summary["activity"],
        "nama_aktivitas": meta.get("nama", summary["activity"]),
        "tangan": summary["hand"],
        "durasi_detik": summary["duration_s"],
        "repetisi": summary["reps"],
        "target_repetisi": meta.get("target_rep"),
        "fleksibilitas_pct": summary["flex_pct"],
        "kelancaran_pct": summary["smooth_pct"],
        "jitter": summary["jitter"],
        "kecepatan_cms": summary["speed_cms"],
        "rom_deg": summary["rom_deg"],
        "akurasi_pct": summary["accuracy_pct"],
        "rom_sendi": summary.get("joint_rom", {}),
        "mirror": summary.get("mirror"),
        "melukis": summary.get("melukis"),
        "balok": summary.get("balok"),
        "koin": summary.get("koin"),
        "toleransi_pct": meta.get("tolerance"),
        "selesai_otomatis": bool(meta.get("auto")),
    }
    probe = {"jitter": rec["jitter"], "flex_pct": rec["fleksibilitas_pct"], "smooth_pct": rec["kelancaran_pct"],
             "speed_cms": rec["kecepatan_cms"], "accuracy_pct": rec["akurasi_pct"],
             "pasien": rec["pasien"], "aktivitas": rec["aktivitas"],
             "rom_sendi": rec["rom_sendi"], "mirror": rec["mirror"], "melukis": rec["melukis"],
             "balok": rec["balok"], "koin": rec["koin"]}
    rec["baik"], rec["rekomendasi"] = recommend(probe, history, cfg)
    t0 = rows[0][0] if rows else 0.0
    with _lock:
        with open(JSONL, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        with open(SESS_DIR / f"{sid}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(SAMPLE_COLS)
            for r in rows:
                w.writerow([round(r[0] - t0, 2)] + ["" if v is None else v for v in r[1:]])
    return rec


def sessions_csv(sessions):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(SUMMARY_COLS)
    for s in sessions:
        w.writerow([s.get("id"), s.get("waktu"), s.get("pasien"), s.get("aktivitas"), s.get("tangan"),
                    s.get("durasi_detik"), s.get("repetisi"), s.get("fleksibilitas_pct"), s.get("kelancaran_pct"),
                    s.get("jitter"), s.get("kecepatan_cms"), s.get("rom_deg"),
                    "" if s.get("akurasi_pct") is None else s.get("akurasi_pct")])
    return buf.getvalue()


def session_samples_path(sid):
    p = SESS_DIR / f"{safe_name(sid)}.csv"
    return p if p.exists() else None


# ------------------------------------------------------------ rekaman mentah
class RawRecorder:
    """Rekam per frame: t, 21 landmark (x,y,z), jitter, jerk, mean_flex, reps, 5 sudut, 5 ROM."""

    def __init__(self, label):
        ensure_dirs()
        self.label = safe_name(label, "rekaman")
        self.path = RAW_DIR / f"{self.label}_{datetime.now().strftime('%Y%m%d-%H%M%S')}.csv"
        self.f = open(self.path, "w", newline="", encoding="utf-8")
        self.w = csv.writer(self.f)
        head = ["t"] + [f"lm{i}_{a}" for i in range(21) for a in "xyz"]
        head += ["jitter", "jerk", "mean_flex", "reps"]
        head += [f"ang_{n}" for n in FINGER_NAMES] + [f"rom_{n}" for n in FINGER_NAMES]
        self.w.writerow(head)
        self.t0 = None
        self.n = 0

    def add(self, p):
        if not p.get("tracking"):
            return
        m = p["metrics"]
        if self.t0 is None:
            self.t0 = p["t"]
        row = [round(p["t"] - self.t0, 4)]
        for lm in p["landmarks"]:
            row += lm
        row += [m["jitter"], m["jerk"], m["mean_flex"], m["reps"]] + list(m["angles"]) + list(m["rom"])
        self.w.writerow(row)
        self.n += 1

    def close(self):
        try:
            self.f.close()
        except Exception:
            pass
        return self.path


def list_raw():
    ensure_dirs()
    out = []
    for p in sorted(RAW_DIR.glob("*.csv"), key=lambda q: q.stat().st_mtime, reverse=True)[:30]:
        out.append({"nama": p.name, "ukuran_kb": round(p.stat().st_size / 1024, 1),
                    "waktu": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")})
    return out
