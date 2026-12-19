# Validasi sudut sendi Kinetra terhadap goniometer

Tujuan: menghasilkan angka akurasi yang boleh dikutip, misalnya "X% pengukuran sudut sendi Kinetra berada dalam ±10° dari goniometer".
Angka itu hanya berlaku untuk relawan, pose, dan sudut pandang kamera yang diuji. Jangan dipakai untuk menyatakan akurasi pada pasien atau gerakan cepat.

## Persiapan
- Relawan sehat, usulan 20 orang (hasil per sendi lebih stabil dengan lebih banyak orang). Satu pemeriksa memegang goniometer untuk semua relawan agar konsisten.
- Webcam setinggi tangan, jarak sekitar 40–60 cm, cahaya merata, latar polos. Pakai pemasangan yang sama dengan pemakaian aplikasi; catat jarak dan posisinya.
- Tentukan dengan pembimbing ambang toleransi yang dilaporkan (alat ini melaporkan ±5° dan ±10°).

## Langkah per relawan (sekitar 10 menit)
1. Buat lembar isian sekali di awal (telunjuk dan jempol; tambahkan `--fingers all` untuk semua jari):
   `python tools/validate_goniometer.py template --subjects S01 S02 S03 ...`
2. Untuk tiap pose (`ekstensi`, `fleksi_sedang`, `fleksi_penuh`) relawan menahan pose, lalu jalankan:
   `python tools/validate_goniometer.py capture --subject S01 --pose ekstensi`
   Alat menghitung mundur 3 detik lalu merekam 3 detik. Selama relawan menahan pose, pemeriksa mengukur sendi dengan goniometer.
   Gunakan `--hand Left` untuk tangan kiri dan `--cam 1` bila kamera lain.
3. Isi kolom `goniometer_deg` di `data/validation/goniometer.csv`. Konvensi: 0° = ekstensi penuh, sudut positif = fleksi.
4. Setelah semua relawan selesai: `python tools/validate_goniometer.py analyze`. Hasil ada di `data/validation/summary.md`.

## Yang dilaporkan
MAE dan RMSE (derajat), bias, batas kesepakatan Bland-Altman, ICC(2,1), persentase selisih ≤ 5° dan ≤ 10°, per jenis sendi dan keseluruhan.
Cantumkan jumlah relawan, jumlah pasang pengukuran, jarak kamera, dan pencahayaan.

## Uji rumus tanpa data
`python tools/validate_goniometer.py selftest` memakai data sintetis untuk memeriksa rumus. Hasilnya bukan hasil validasi.
