# Hasil cek `olm-ocr-cipl-v1`

Dites 23 Desember 2026 dengan llama.cpp di CPU. Model dasar `olmOCR-2-7B-1025` versi Q4_K_M, dengan dan tanpa adapter, memakai perintah yang sama dari `nb3`. Gambar maksimal 1.024 piksel.

| Dokumen | Model dasar | Fine-tune v1 | Yang rusak setelah fine-tune |
|---|---|---|---|
| Sintetis 9000 (MSC) | 8/9 | 6/9 | Nomor B/L, nomor voyage |
| Sintetis 9001 (Hapag-Lloyd) | 8/9 | 8/9 | - |
| Sintetis 9002 (Hapag-Lloyd) | 8/9 | 7/9 | Tahun: 2024 jadi 2023 |
| B/L uji lolos (Maersk) | 8/9 | 6/9 | Tahun: 2026 jadi 2022, dan 3 nomor kontainer jadi "3" |
| B/L uji ditolak (Evergreen) | 9/9 | 7/9 | Nomor B/L tertukar dengan nomor booking, nomor kontainer jadi "2" |
| Hapag Filled 1 | 6/9 | 5/9 | Nomor kontainer jadi "1" |
| **Total** | **47/54** | **39/54** | |

Tidak ada kolom yang salah di model dasar lalu benar di v1.

Tiga dokumen sintetis dibuat dengan generator `nb1` yang sama dengan data latihan, tetapi isinya baru. Artinya, v1 juga tidak unggul di jenis dokumen yang ia latih.

**Batasan:** hanya 6 dokumen, dan versi 4-bit di sini berbeda dengan yang dipakai di Kaggle. Tes ini cukup untuk memutuskan latihan ulang, tetapi bukan angka akurasi untuk CV atau README. Untuk kolom yang tidak ada di halaman, jawaban yang benar adalah kosong. Pelabuhan dihitung benar kalau namanya ada di dalam jawaban.
