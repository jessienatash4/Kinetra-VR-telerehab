# Telerehabilitation System — Dokumen Serah-Terima Proyek

**Tagline:** Train. Practice. Recover from Home.
**Terakhir diperbarui:** 7 Desember 2026
**Tujuan dokumen:** dipakai untuk melanjutkan proyek di chat baru tanpa kehilangan konteks. Bagian 1 = spesifikasi alat/sistem.

**Legenda status (Bagian 2):**
- `[selesai]` = sudah lengkap dan terverifikasi
- `[sedang]` = sudah dikerjakan sebagian
- `[belum]` = belum dimulai
- `[dibatalkan]` = diputuskan tidak dipakai

> Cara update: setelah satu butir benar-benar beres, ganti `[belum]` / `[sedang]` menjadi `[selesai]`. Tahap hanya boleh diberi `[selesai]` bila semua butir di dalamnya `[selesai]`.

---

# BAGIAN 1 — SPESIFIKASI ALAT DAN SISTEM

## 1.1 Ringkasan

Sistem telerehabilitasi untuk **pasien pasca stroke** yang melakukan latihan di rumah ("PR" setelah rehab di klinik). Pasien berlatih gerakan tangan dengan bantuan computer vision dan lingkungan VR. Sistem menilai kualitas gerakan (getar, patah-patah, rentang gerak), menyesuaikan latihan, dan menghasilkan laporan untuk tenaga medis (perawat/fisioterapis).

**Inti ide:** sebelum pasien memakai benda asli, ia berlatih dulu di dunia virtual untuk melatih fleksibilitas dan ketepatan posisi gerakan, dengan umpan balik "tepat dan benar".

## 1.2 Skenario penggunaan

1. Setelah sesi rehab di klinik, pasien mendapat latihan rumah.
2. Di rumah, pasien duduk di depan laptop (webcam) dan memakai HP yang dipasang di holder VR (tipe cardboard) sebagai layar.
3. Webcam laptop membaca tangan pasien secara langsung (tanpa sarung tangan).
4. Titik-titik tangan dikirim ke HP, lalu ditampilkan sebagai tangan virtual 3D dalam aktivitas (mirror therapy, memasukkan koin ke celengan, memindahkan balok, melukis).
5. Sistem menilai gerakan dan menyesuaikan tingkat kesulitan.
6. Ringkasan progres dikirim ke perawat/fisioterapis.

## 1.3 Keputusan desain penting

| Keputusan | Status | Alasan |
|---|---|---|
| Tidak memakai sarung tangan bermarker warna | **Final** | Deteksi tangan langsung dengan MediaPipe, lebih sederhana dan lebih nyaman bagi pasien |
| Tracking dikerjakan lokal di laptop (Python) | Final untuk prototipe | Performa lebih stabil daripada di browser HP |
| HP berperan sebagai layar VR (stereo), bukan pemroses CV | Rencana | Hemat beban HP, latensi lebih terkontrol |
| Aktivitas pertama = melukis | Rencana | Fisika paling sederhana (kanvas datar, lintasan garis) |
| Standar gerakan dari rekaman template, bukan video YouTube mentah | Rencana | Bisa dibandingkan secara numerik; video YouTube hanya panduan visual |

Catatan: sketsa awal (poster/infografis) masih menampilkan Smart Glove dengan titik pelacak berwarna. Bagian itu **dibatalkan**; komponen lain sketsa (VR, computer vision, evaluasi, laporan) tetap berlaku.

## 1.3b Arsitektur sistem (target)

```
[Webcam laptop] -> [Python: MediaPipe + filter + metrik]
                         |
                         | WebSocket (JSON, ~30 Hz) via Wi-Fi yang sama
                         v
              [Browser di HP: Three.js, mode stereo VR]
                         |
        tangan virtual 3D + aktivitas (mirror/celengan/balok/lukis)
                         |
              [Evaluasi + adaptasi tingkat kesulitan]
                         |
              [Laporan: dashboard perawat, ekspor CSV/PDF]
```

## 1.4 Spesifikasi hardware

Isi kolom "Punyaku" agar chat berikutnya tahu batasan perangkat.

| Komponen | Kebutuhan minimum (rekomendasi) | Punyaku |
|---|---|---|
| Laptop | CPU 4 core ke atas, RAM 8 GB, Python 3.9-3.12, tanpa GPU pun cukup untuk MediaPipe | [ISI: merek/tipe/CPU/RAM/OS] |
| Webcam | 720p, 30 FPS, fokus tetap atau autofokus baik | [ISI: bawaan/eksternal, tipe] |
| HP (layar VR) | Browser modern (Chrome/Safari), giroskop aktif, layar minimal ~5,5 inci | [ISI: tipe HP/OS/browser] |
| Holder VR | Tipe cardboard/headset HP (dua lensa), menyesuaikan ukuran HP | [ISI: tipe holder] |
| Jaringan | Laptop dan HP di Wi-Fi yang sama, idealnya 5 GHz, latensi lokal < 100 ms | [ISI: Wi-Fi/hotspot] |
| Pencahayaan | Terang, merata, latar polos di belakang tangan | [ISI: kondisi ruang uji] |
| Jarak tangan ke kamera | Sekitar 40-70 cm, telapak menghadap kamera | [ISI: hasil uji] |

## 1.5 Spesifikasi software/stack

| Lapisan | Teknologi | Status |
|---|---|---|
| Hand tracking | Python, MediaPipe Hands (`mediapipe==0.10.21`), OpenCV, NumPy | Ada (kode tertulis) |
| Server data | FastAPI atau Flask + WebSocket (disarankan FastAPI + `websockets`) | Rencana |
| Tampilan VR | HTML + Three.js, stereo effect / WebXR, DeviceOrientation (giroskop HP) | Rencana |
| Model tangan 3D | Tangan skeleton (bola + garis) dulu, lalu model rigged format `.glb` | Rencana |
| Aset aktivitas | Model 3D gratis berlisensi CC (kuas, kanvas, celengan, koin, balok) | Rencana |
| Penyimpanan sesi | CSV dulu; database ringan (SQLite) bila perlu | Sebagian (CSV) |
| Dashboard perawat | Halaman web + grafik, ekspor CSV/PDF | Rencana |
| Opsional (gestur) | Repo `hand-gesture-recognition-using-mediapipe` (Apache 2.0), TensorFlow Lite | Dimiliki, belum dipakai |

## 1.6 Spesifikasi modul tracking (sudah ditulis)

**File utama:** `hand_tracker_barehand.py`

**Parameter MediaPipe:** `max_num_hands=1`, `model_complexity=1`, `min_detection_confidence=0.6`, `min_tracking_confidence=0.6`, resolusi kamera 1280x720. Frame di-flip (mirror) agar natural; label tangan dari MediaPipe sudah sesuai tampilan cermin.

**Output per frame:** 21 landmark (x, y, z) ternormalisasi, dihaluskan One-Euro filter (`mincutoff=1.0`, `beta=8.0`, `dcutoff=1.0`).

**Indeks landmark:** 0 = pergelangan; jempol 1-4; telunjuk 5-8; tengah 9-12; manis 13-16; kelingking 17-20. Ujung jari = `[4, 8, 12, 16, 20]`.

**Sendi untuk sudut fleksi (MCP, PIP, DIP/TIP):**
Jempol (2,3,4), Telunjuk (5,6,7), Tengah (9,10,11), Manis (13,14,15), Kelingking (17,18,19). Sudut dihitung di titik tengah; 180 derajat = lurus.

**Ukuran tangan (normalisasi):** jarak landmark 0 ke 9 dalam piksel.

**Metrik stabilitas (jendela `WINDOW=30` frame, sekitar 1 detik pada 30 FPS):**
- **Jitter** = rata-rata norma turunan kedua posisi mentah dibagi ukuran tangan. Tinggi = titik bergetar.
- **Jerk** = rata-rata norma turunan ketiga posisi ujung jari (setelah smoothing) dibagi ukuran tangan. Tinggi = gerakan patah-patah.
- **ROM** = sudut maksimum dikurangi sudut minimum tiap jari dalam jendela 3x`WINDOW` frame. Kecil = rentang gerak kurang.

**Penghitung repetisi buka-tutup:** rata-rata sudut 4 jari (tanpa jempol). Dianggap "closed" bila < `CLOSE_TH=110`, kembali "open" bila > `OPEN_TH=150` (hysteresis). Satu repetisi dihitung saat transisi closed ke open. **Ambang ini masih tebakan awal dan harus dikalibrasi.**

**Ambang klinis jitter/jerk:** belum ada. Harus ditentukan dari rekaman baseline (tangan sehat vs gerakan yang disimulasikan patah-patah). Angka saat ini hanya angka relatif, bukan nilai klinis.

**Kontrol:** `s` mulai/stop rekam CSV, `c` reset repetisi, `q` keluar.

**Skema CSV (satu baris per frame):**
`t`, `lm0_x, lm0_y, lm0_z, ... lm20_x, lm20_y, lm20_z` (63 kolom), `jitter`, `jerk`, `mean_flex`, `reps`, `ang_Jempol, ang_Telunjuk, ang_Tengah, ang_Manis, ang_Kelingking`, `rom_Jempol, rom_Telunjuk, rom_Tengah, rom_Manis, rom_Kelingking`.

**Batasan yang diketahui:**
- Tangan kaku/mengepal (umum pada pasien stroke) dapat menurunkan akurasi landmark.
- Jari yang saling menutup saat menggenggam menggeser titik.
- Nilai z hanya perkiraan relatif, bukan jarak nyata.
- Cahaya buruk atau latar ramai menurunkan akurasi.

## 1.7 Spesifikasi modul web/VR (rencana)

**Protokol pesan WebSocket (usulan):**
```json
{
  "t": 1733456789.123,
  "hand": "Right",
  "conf": 0.97,
  "landmarks": [[x, y, z], ... 21 titik ...],
  "metrics": {"jitter": 0.0123, "jerk": 0.0456, "mean_flex": 142.3,
              "reps": 5, "angles": [..5..], "rom": [..5..]}
}
```
- Laju kirim target: sekitar 30 Hz.
- Target latensi ujung-ke-ujung: di bawah 100 ms (di atas itu VR terasa tidak nyaman).
- Sisi HP: render stereo dua mata, orientasi kepala dari giroskop, pemetaan koordinat webcam ke ruang 3D virtual (perlu kalibrasi skala dan posisi).
- Tahap tampilan tangan: (1) titik + garis, (2) model tangan `.glb` yang digerakkan dari landmark.

## 1.8 Aktivitas VR

| Aktivitas | Tingkat TO | Melatih | Catatan |
|---|---|---|---|
| Mirror therapy (cermin virtual) | Adjunct | Gerak sisi sehat sebagai sinyal; avatar sisi terdampak menirukan | Tanpa gaya; hanya sisi sehat dilacak andal; syarat: satu sisi masih berfungsi baik |
| Memasukkan koin ke celengan | Enabling | Pinch dan akurasi melepas ke slot sempit | Dalam pengembangan |
| Memindahkan balok | Purposeful | Genggam, angkut, lepas objek | Versi dasar ada; sekat dan hitungan per menit belum |
| Melukis | Occupational | Kontrol lintasan, kehalusan, koordinasi mata-tangan | Tiga tahap: garis berpandu, bentuk (lingkaran, kotak), lukis bebas |

## 1.9 Evaluasi dan adaptasi latihan (aturan awal)

- ROM di bawah ambang: ulangi latihan dengan target gerak lebih kecil dan bertahap.
- Jerk tinggi (patah-patah): turunkan kecepatan tugas, beri umpan balik gerakan halus.
- Jitter tinggi: periksa kualitas tracking dulu (cahaya, jarak) sebelum menilai pasien.
- Hasil baik berturut-turut: naikkan kompleksitas aktivitas.
- Umpan balik ke pasien: "gerakan tepat dan benar", "rentang gerak kurang", "kecepatan rendah", "gerakan patah-patah" (sesuai sketsa).

## 1.10 Laporan untuk tenaga medis

- Grafik progres per sesi: fleksibilitas (ROM), akurasi, jitter/jerk.
- Ringkasan: total sesi, durasi rata-rata, peningkatan, jumlah repetisi.
- Rekomendasi otomatis (misalnya lanjut ke aktivitas lebih kompleks).
- Tombol kirim/ekspor laporan ke perawat (CSV/PDF dulu).

## 1.11 Standar gerakan dan konten tutorial

- Standar = template koordinat dari rekaman gerakan yang benar (sendiri atau fisioterapis), dibandingkan dengan gerakan pasien.
- Video YouTube dipakai sebagai panduan visual (embed), bukan sebagai standar numerik. Periksa lisensi, dan lebih baik minta video dari fisioterapis mitra.
- Nilai ROM normal dan target klinis harus berasal dari literatur dan dikonfirmasi tenaga medis.

## 1.12 Etika dan keselamatan

- Prototipe diuji pada relawan sehat dulu. Uji pada pasien sungguhan memerlukan persetujuan etik dan pendampingan tenaga medis.
- Sistem ini alat bantu latihan dan pemantauan, bukan alat diagnosis.
- Data sesi (video/koordinat) bersifat data kesehatan: simpan lokal, minta persetujuan pengguna.
- Sesi VR sebaiknya singkat dan duduk, untuk mengurangi risiko mual dan jatuh.

## 1.13 Keputusan yang masih terbuka

1. Arsitektur final: laptop ke HP (rencana prototipe) atau semuanya di browser HP (MediaPipe web).
2. Spesifikasi perangkat pasti (isi tabel 1.4).
3. Target akhir: demo lomba/laporan atau uji coba nyata.
4. Sumber standar gerakan: rekaman sendiri atau dari fisioterapis mitra.
5. Gerakan latihan dasar yang dipilih (usulan: buka-tutup tangan, pinch jempol-telunjuk, fleksi-ekstensi pergelangan).

## 1.14 Inventaris berkas

| Berkas | Fungsi | Status |
|---|---|---|
| `hand_tracker_barehand.py` | Tracker tangan kosong + metrik + CSV (versi yang dipakai) | Aktif |
| `hand_tracker.py` | Versi dengan marker warna sarung tangan | Dibatalkan (arsip) |
| `Handtracker2.py` | Contoh minimal MediaPipe milikmu | Referensi |
| `GerakPulih_Final.zip` (folder `telerehab/`: `server.py`, `session.py`, `tracker.py`, `gestures.py`, `evaluator.py`, `reporting.py`, `config.json`, `static/index.html`, `phone.html`, `report.html`, `static/js/*`, `tools/analyze_baseline.py`) | Paket lengkap: server, sesi, penilaian, gestur, 4 aktivitas VR, laporan | Aktif; lolos tes mode demo di sandbox, belum diuji dengan webcam/HP sendiri |
| Repo `hand-gesture-recognition-using-mediapipe` (app.py, notebook, model .tflite/.hdf5, keypoint.csv) | Pengenal gestur dan pipeline pelatihan MLP | Dimiliki, belum dipakai |
| Poster/infografis Telerehabilitation System (2 versi) | Sketsa konsep | Referensi (bagian glove dibatalkan) |

---
