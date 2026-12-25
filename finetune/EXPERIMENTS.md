# Catatan percobaan olmOCR

Setiap percobaan mengubah satu hal saja. Percobaan lama (v1) dicek di `HASIL-CEK-V1.md`, dengan dokumen uji yang berbeda.

| Tanggal | Nama | Perubahan | Alasan | DEV (60 dok.) | SMOKE (6 dok.) | Keputusan |
|---|---|---|---|---|---|---|
| 23 Des 2026 | Model dasar | - | Pembanding | 567/660, 12 benar semua, 21 karangan | 60/66, 2 benar semua, 0 karangan | Pembanding |
| 24 Des 2026 | v2 | Dilatih ulang dengan data baru yang tata letaknya beragam | v1 lebih buruk dari model dasar | 642/660, 44 benar semua, 1 karangan | 61/66, 2 benar semua, 0 karangan | **Layak** |

## Pengaturan v2
- Model: `allenai/olmOCR-2-7B-1025`, QLoRA 4-bit NF4, rank 16, alpha 32, dropout 0,05, learning rate 1e-4
- Data: 400 dokumen latihan, 60 DEV, seed 7. 1,5 epoch, 75 langkah, accum 8
- Loss DEV (24 dokumen): 0,1210 sebelum latihan; langkah 10 0,0219; 20 0,0108; 30 0,0103; 40 0,0078; 50 0,00768 (terbaik, disimpan sebagai `v2/best`); 60 0,00771; 70 0,0077; 75 0,0077
- Training terputus setelah langkah 65, lalu dilanjutkan dari checkpoint-60
- Setelah langkah 40, loss DEV hampir tidak turun lagi. Menambah langkah dengan data yang sama kemungkinan kecil membantu.

## Cadangan
Versi Kaggle (1.000 dokumen latihan, 120 DEV) masih antre. Angkanya tidak bisa dibandingkan langsung karena DEV-nya berbeda.

## Usulan berikutnya: v3 (belum dijalankan)
Satu perubahan: 1 sampai 3 nomor pengecoh per dokumen latihan, dengan awalan bervariasi. Alasan: 8 dari 18 kesalahan DEV v2 berasal dari salah mengambil nomor. Rinciannya di `HASIL-V2.md`.

## Tes tulisan tangan, 24 Des 2026
5 dokumen, 55 kolom: model dasar 44 benar, v2 43 benar. v2 tidak membantu untuk tulisan tangan. Rinciannya di `HASIL-V2.md`. Notebook: `uji-tulis-tangan-pro.ipynb`.

## Hitung ulang skor, 25 Des 2026
Tidak ada latihan dan tidak ada model yang dijalankan. Jawaban yang tersimpan di `results/` dinilai lagi dengan label yang dibuat ulang dari seed yang sama. Skor DEV dan SMOKE di tabel atas keluar persis sama. Bukti: `eval/results/2026-12-25-2945713-saved.json`.
