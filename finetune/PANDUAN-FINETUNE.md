# Panduan fine-tune olmOCR untuk TradeFlow

## Kondisi model lama (`olm-ocr-cipl-v1`)
Dicek 23 Desember 2026.

- **Berkasnya tidak rusak.** Semua 224 bobot terisi, cocok dengan model dasar, dan model bisa membaca dokumen.
- **Laptop tidak kuat karena memori.** Versi 4-bit pun memakai sekitar 6 GB RAM saat dites. Percobaan pertama di mesin 8 GB langsung dihentikan sistem karena memori habis.
- **Hasilnya tidak lebih baik dari model dasar.** Rinciannya ada di `HASIL-CEK-V1.md`.

Penyebabnya ada di cara training:

| Masalah di `nb3_olm_finetune.ipynb` | Akibat |
|---|---|
| Label hanya menutup padding. Pada satu contoh, 2.976 token ikut dilatih, tetapi hanya sekitar 120 (4%) yang berisi jawaban | Hampir semua latihan terpakai untuk menebak token gambar dan teks perintah |
| Paling banyak 300 dokumen sintetis dibagi 8 = sekitar 37 langkah, dan 20 di antaranya pemanasan | Model hampir tidak berubah |
| ID dokumen asli ditulis `Hapag Filled 1` di satu file dan `Hapag_Filled_1` di file lain | Semua dokumen asli terlewati tanpa error. Log Kaggle mencatat `Real augmented images: 0` |
| Data sintetis tidak punya nama kapal dan nomor voyage, padahal perintahnya meminta | Model diajari mengabaikan dua kolom itu |
| Tidak ada data dev, dan loss tidak diperiksa | Loss akhir di log adalah 12,59. Menebak acak pun menghasilkan sekitar 11,9, jadi training sebenarnya gagal |
| Gambar training 150 dpi, gambar evaluasi maksimal 1.024 piksel | Kondisi latihan dan ujian berbeda |

Jadi model perlu dilatih ulang dari model dasar, bukan dilanjutkan dari v1.

## Yang diubah di v2
- Hanya jawaban yang dilatih. Ini diuji otomatis dan juga dicetak di awal training.
- Satu file `schema.py` dipakai untuk training, prediksi, dan penilaian, sehingga perintah dan ukuran gambarnya pasti sama.
- Model menyalin teks **persis seperti tercetak**. Mengubah `12.500,75 KGS` menjadi angka adalah tugas kode, karena kode bisa diuji.
- Kolom yang tidak ada di halaman dijawab `null`, dan data latihannya memang punya kolom kosong.
- Tiga jenis dokumen: B/L, packing list, invoice.
- Data dev memakai tata letak, istilah, dan nama perusahaan yang tidak ada di data latihan.

## Langkah kerja

### 0. Siapkan dulu, sebelum menyalakan GPU
Buat minimal 20 dokumen uji sendiri. Pakai Word atau Excel dengan bentuk yang berbeda-beda, isi dengan data fiktif, cetak sebagian lalu foto atau scan. Ketik jawabannya sendiri. Simpan sebagai `test.jsonl`, satu baris per dokumen:
```json
{"image": "test/001.jpg", "doc_type": "invoice", "answer": {"invoice_number": "INV/00123", "document_date": "12-06-2026", "exporter_name": "...", "importer_name": "...", "importer_npwp": null, "importer_nib": null, "incoterms": "CIF JAKARTA", "currency": "USD", "fob_value": "12.500,75", "freight_value": null, "insurance_value": null, "cif_value": "13.000,00", "hs_codes": ["84807900"]}}
```
Nama kolom untuk tiap jenis dokumen ada di `schema.py`. Jangan buka hasil model sebelum label selesai.

### 1. Jalankan notebook
`tradeflow-olmocr-v2.ipynb` berisi semua langkah 2 sampai 5. Impor ke Kaggle, pilih GPU T4 x2 dan nyalakan internet, lalu **Save Version > Save & Run All**. Notebook berhenti sendiri kalau tes hafalan gagal. Setelah mengubah skrip, jalankan `python build_notebook.py` untuk membuat notebook baru.

Catat nilai model dasar di data dev. **Kalau model dasar sudah hampir sempurna, fine-tune tidak diperlukan**, dan itu juga hasil yang bagus untuk diceritakan.

### 2. Lihat datanya
Buka 20 gambar secara acak dan cocokkan dengan labelnya. Kalau matamu tidak bisa membacanya, hapus atau kurangi efek rusaknya.

### 3. Tes hafalan 8 dokumen (otomatis, Part B)
Model harus bisa menghafal 8 dokumen. Minimal 7 dari 8 harus benar semua. Kalau gagal, jangan lanjut, karena ada yang salah di data atau kode. Tes murah ini yang dulu terlewat.

### 4. Training penuh (Part C)
1.000 dokumen, 2 putaran, sekitar 250 langkah di dua GPU. Setelah 20 langkah, log menulis perkiraan total waktunya. Training berhenti dan menyimpan sendiri setelah 5,5 jam.

| Yang terlihat | Artinya | Lakukan |
|---|---|---|
| Loss training turun, loss dev ikut turun | Sehat | Lanjut |
| Loss training turun, loss dev naik | Mulai menghafal | Biarkan berhenti otomatis, atau tambah variasi data |
| Keduanya diam | Belajar terlalu pelan | Cek "trained text" di awal, lalu coba `--lr 2e-4` |
| Loss `nan` | Tidak stabil | Coba `--lr 5e-5` |
| Memori GPU habis | Gambar terlalu besar | Pastikan ukuran batch 1, lalu kecilkan `LONGEST_EDGE` ke 1024 untuk semua tahap |

Ubah satu hal dalam satu waktu, dan catat setiap percobaan.

### 5. Pilih versi memakai data dev
Part D membandingkan `base-dev` dan `v2-dev`, lalu 6 dokumen dari pembuat lain (`smoke`). Perhatikan tiga hal: berapa kolom yang diperbaiki, berapa yang malah rusak, dan berapa nilai yang dikarang.

### 6. Tes akhir, sekali saja
Jalankan data uji buatanmu setelah semua pengaturan dikunci:
```bash
python predict.py --data test.jsonl --out results/base-test.jsonl
python predict.py --data test.jsonl --adapter run/v2/best --out results/v2-test.jsonl
python score.py test.jsonl results/base-test.jsonl results/v2-test.jsonl
```
 v2 dipakai kalau kolom yang benar bertambah **dan** nilai karangan tidak bertambah. Kalau tidak, pakai model dasar dan tulis alasannya.

### 7. Terbitkan
Unggah sebagai `olm-ocr-cipl-v2`, jangan menimpa v1. Isi model card: model dasar, data, pengaturan, hasil beserta jumlah dokumen, dan batasannya. Di v1, tambahkan catatan bahwa v2 menggantikannya.

## Menjalankan modelnya nanti

| Tempat | Bisa? |
|---|---|
| Laptop 8 GB | Tidak disarankan. Untuk mengembangkan aplikasi, pakai `EXTRACTION_PROVIDER=stub` |
| Kaggle | Ya, untuk training, evaluasi, dan rekaman demo |
| Komputer dengan RAM 16 GB, tanpa GPU | Bisa, tetapi lambat. Di mesin tes 2 core, satu halaman butuh sekitar 2 sampai 6 menit |
| Komputer dengan GPU minimal 8 GB | Bisa memakai versi 4-bit. Kecepatannya belum saya ukur |

Cara yang sudah dicoba dan berhasil untuk v1 dengan llama.cpp:
```bash
# "base" berisi config dan tokenizer model dasar, tanpa file bobot dan tanpa model.safetensors.index.json
python convert_lora_to_gguf.py --base base --outfile lora.gguf --outtype f32 folder-adapter
llama-server -m olmOCR-2-7B-1025-Q4_K_M.gguf --mmproj mmproj-Q8_0.gguf --lora lora.gguf -c 4096 -np 1 --jinja --no-repack
```

## Yang belum dites
Skrip v2 sudah dijalankan penuh dengan model mini di CPU: data, training, lanjut setelah berhenti, prediksi, dan penilaian. Training 4-bit model 7B di GPU **belum** saya jalankan, karena di sini tidak ada GPU. Tes hafalan 8 dokumen adalah pemeriksaan pertamanya.
