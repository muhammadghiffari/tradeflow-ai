# Hasil fine-tune olmOCR v2

Selesai 24 Desember 2026 di Colab (GPU T4). Keputusan: **LAYAK dipakai untuk dokumen ketikan**. Untuk tulisan tangan, v2 belum lebih baik dari model dasar.

| | Model dasar | v2 |
|---|---|---|
| **DEV, 60 dokumen** | | |
| Kolom benar | 567/660 (85,9%) | **642/660 (97,3%)** |
| Dokumen benar semua | 12 | **44** |
| Salah | 72 | 16 |
| Kosong padahal ada isinya | 0 | 1 |
| Nilai karangan | 21 | 1 |
| **SMOKE, 6 dokumen** | | |
| Kolom benar | 60/66 (90,9%) | **61/66 (92,4%)** |
| Dokumen benar semua | 2 | 2 |
| Salah | 6 | 4 |
| Kosong padahal ada isinya | 0 | 1 |
| Nilai karangan | 0 | 0 |

Dibanding model dasar, v2 memperbaiki 81 kolom dan merusak 6 di DEV, lalu memperbaiki 3 dan merusak 2 di SMOKE.

## Patokan keputusan
| Syarat | Hasil |
|---|---|
| Kolom benar naik di DEV | Lolos: 567 jadi 642 |
| Kolom benar tidak turun di SMOKE | Lolos: 60 jadi 61 |
| Nilai karangan tidak bertambah di DEV dan SMOKE | Lolos: 21 jadi 1, dan 0 tetap 0 |

## Batasan
- Semua dokumen uji fiktif. Belum ada bukti di dokumen asli. Uji berikutnya memakai 20 dokumen yang labelnya dibuat Ghiffari sendiri.
- SMOKE hanya 6 dokumen dan naik 1 kolom, jadi kenaikan di sana belum berarti banyak.
- 24 dari 60 dokumen DEV juga dipakai untuk memilih checkpoint terbaik, jadi angka DEV bisa sedikit lebih bagus dari kenyataan.
- DEV memakai tata letak, istilah, dan nama perusahaan yang tidak ada di data latihan, tetapi pembuatnya program yang sama.

## Kolom yang paling lemah
- DEV: `bl_number` 34/40, `port_of_loading` 18/20, `importer_npwp` 18/20, `container_numbers` 37/40, `invoice_number` 19/20, `importer_nib` 19/20
- SMOKE: `net_weight` 0/2, `hs_codes` 0/2, `total_packages` 3/4

## Kesalahan menurut penyebab
Semua 18 kesalahan DEV dan 5 kesalahan SMOKE, dicek terhadap gambar atau labelnya.

| Penyebab | DEV | SMOKE | Contoh |
|---|---|---|---|
| **Mengambil nomor lain yang mirip.** Nomor "Booking No.", "PO No." atau "Job File" (awalan BK) dijawab sebagai nomor B/L, nomor invoice, atau NIB | 8 | 0 | `dev/00012`: benar NVL-8020676, dijawab BK78103438 |
| **Salah baca huruf atau angka** | 9 | 0 | `dev/00023`: NPWP 01.882... dibaca 61.882...; `dev/00036`: NHAVA jadi NHAVE |
| **Tidak menjawab, padahal nilainya ada** | 1 | 0 | `dev/00035`: NPWP 9132592610556057 dikosongkan |
| **Salah kolom di baris total** | 0 | 3 | `smoke/1`: jumlah kemasan 480 CARTONS dijawab 12,050 SET, dan berat bersih dikosongkan |
| **Teks di dokumennya bertumpuk** | 0 | 2 | `smoke/2`: kode HS tertindih nama barang |

- Kedelapan salah ambil nomor itu juga dibuat model dasar di kolom yang sama. Jadi latihan v2 belum menghilangkan kebiasaan ini.
- Dari 6 kolom DEV yang rusak dibanding model dasar, 5 salah baca dan 1 tidak dijawab.
- Dua kesalahan kode HS lebih karena PDF ujinya. Labelnya diambil dari teks PDF, bukan dari gambar.

## Satu usulan untuk percobaan berikutnya (belum dijalankan)
**Perbanyak nomor pengecoh di data latihan.** Sekarang tiap dokumen hanya punya satu nomor pengecoh, dan awalannya selalu BK. Ubah menjadi 1 sampai 3 nomor dengan awalan yang bervariasi, termasuk awalan yang sama dengan nomor B/L dan invoice, supaya model harus membaca nama kolomnya.

Alasannya: ini penyebab terbesar yang bisa diperbaiki lewat data, 8 dari 18 kesalahan DEV. Pengaturan lain, DEV, dan SMOKE tidak diubah, supaya hasilnya bisa dibandingkan dengan v2. Istilah kolom DEV tidak boleh masuk ke data latihan.

Kerjakan setelah tes 20 dokumen berlabel. Kalau kesalahan di sana berbeda, usulan ini ikut berubah.

## Tes tulisan tangan (24 Desember 2026)
5 foto formulir yang ditulis tangan (1 B/L, 2 packing list, 2 invoice), isinya fiktif, 55 kolom. Labelnya diambil dari panduan pengisian, dicocokkan dengan foto, lalu dicek Ghiffari sebelum model dijalankan. Dijalankan di Colab T4, 4-bit, pengaturan sama dengan tes DEV.

| | Model dasar | v2 |
|---|---|---|
| Kolom benar | **44/55 (80,0%)** | **43/55 (78,2%)** |
| Kolom benar tanpa penyesuaian awalan "HS" | 42/55 | 41/55 |

Penyesuaian: formulir menulis "HS 84807900", sedangkan labelnya hanya angka. Awalan HS dibuang dari jawaban kedua model.

Penyebab 12 kesalahan v2:

| Penyebab | Jumlah | Contoh |
|---|---|---|
| Salah baca huruf atau angka yang mirip | 9 | 8 jadi 0, 9 jadi 0, 5 jadi 6, 6 jadi G atau C, S jadi 5, B jadi 8, koma jadi titik |
| Mengambil jumlah barang sebagai jumlah kemasan | 2 | benar 480 CTNS, dijawab 12,050 SET |
| Nomor segel ikut menempel di nomor kontainer | 1 | MRKU1234567/SL001234 |

- 11 dari 12 kolom itu juga salah di model dasar. Satu yang baru: FOB USD 13,600.00 dibaca 13.600.00.
- Selisih satu kolom pada 5 dokumen terlalu kecil untuk menyimpulkan v2 lebih buruk. Kesimpulan yang aman: v2 tidak membantu untuk tulisan tangan.
- Semuanya memakai formulir uji yang sama jenisnya, jadi hasil ini belum mewakili tulisan tangan lain.
- Data latihan v2 tidak berisi tulisan tangan sama sekali.

Akibat untuk TradeFlow: dokumen tulisan tangan harus diperiksa orang sebelum dipakai.
