# Yang hanya bisa kamu kerjakan

Urutan: yang paling cepat dulu. Diisi sambil jalan.

## Buat akun admin pertama (sekitar 1 menit)
1. Database harus sudah jalan. Isi `DATABASE_URL` dan `OWNER_DATABASE_URL` di `.env`. Tanpa Docker: `uv run python ../../scripts/local_db.py start` (di `apps/api`) mencetak kedua baris itu.
2. Jalankan, lalu ketik kata sandi (12 sampai 200 karakter) saat diminta:
   ```
   cd apps/api
   uv run python -m src.migrate
   uv run python -m src.modules.auth.create_user emailkamu@contoh.id --company "Nama Perusahaan"
   ```
3. Buka http://localhost:3000 dan masuk. Kalau alamat web lain, isi `WEB_ORIGINS` di `.env`.

## Coba Docker sekali (opsional, sekitar 10 menit)
`docker-compose.yml` sudah lolos cek format, tetapi belum pernah dijalankan karena Docker mati.
1. Buka Docker Desktop, tunggu sampai siap.
2. Salin `.env.example` menjadi `.env`, lalu ganti `POSTGRES_PASSWORD` dan `APP_DB_PASSWORD` (huruf dan angka saja, dua yang berbeda).
3. Di folder repo jalankan `docker compose up -d --build`, lalu `docker compose ps`. `db` dan `api` harus `healthy`.
4. Selesai: `docker compose down`.

## Coba mode privat dengan Ollama (sekitar 30 menit, unduhan sekitar 2,1 GB ditambah aplikasi Ollama)
Belum pernah dijalankan dengan model asli, karena Ollama tidak terpasang di sini. Pastikan sisa disk minimal 6 GB, dan tutup aplikasi lain supaya RAM cukup.
1. Pasang Ollama dari https://ollama.com/download lalu buka. Jangan login ke akun Ollama.
2. Matikan fitur cloud: buat file `C:\Users\<nama>\.ollama\server.json` berisi `{"disable_ollama_cloud": true}`. Tutup Ollama dari ikon di pojok kanan bawah, lalu buka lagi.
3. Di terminal: `ollama pull granite4:3b`
4. Di file `.env` tambahkan:
   ```
   EXTRACTION_PROVIDER=ollama
   OLLAMA_MODEL=granite4:3b
   ```
   `DATABASE_URL` harus ke komputer ini (`127.0.0.1`), kalau tidak, aplikasi menolak jalan.
5. Pakai dokumen fiktif saja, karena isi dokumen ikut tersimpan di hasilnya:
   ```
   cd apps/api
   uv run python -m src.modules.extraction.try_local "../../eval/integration_fixtures/CIPL_HappyPath_CDP_01/BL_MAEU-CT-08842.pdf" bill_of_lading
   ```
6. Hasil dan waktunya tersimpan di `docs/evidence/ollama-<tanggal>.json`. Ulangi untuk `packing_list` dan `invoice`.
7. Kalau muncul `provider_timeout`, naikkan `EXTRACTION_TIMEOUT` di `.env` (dalam detik, bawaannya 300). Kalau muncul `provider_error`, cek Ollama terbuka dan modelnya sudah diunduh (`ollama list`).
8. Kalau mau kembali ke data contoh: ubah menjadi `EXTRACTION_PROVIDER=stub`.

## Simpan bukti riwayat di luar database (sekitar 1 menit, misalnya tiap minggu)
Riwayat yang diubah atau dihapus di tengah pasti ketahuan. Kalau baris paling baru yang dihapus, itu hanya ketahuan dengan catatan di luar.
1. Di `apps/api` jalankan `uv run python -m src.modules.audit.verify`.
2. Salin baris `Last row: ...` ke tempat lain, misalnya email ke diri sendiri.
3. Kalau nanti ada keraguan, bandingkan catatan itu dengan nomor (`id`) dan kode (`hash`) di tabel `audit_log`. Kalau barisnya tidak ada atau kodenya beda, riwayat pernah diubah.

## Tes akhir model: 15 dokumen berlabel lagi (sekitar 3 jam)
Tes akhir masih tertutup. Butuh 20 dokumen, baru ada 5 (yang ditulis tangan). Labelnya harus kamu ketik sendiri. AI tidak boleh membuat atau mengubah label.
1. Buat minimal 15 dokumen **ketikan** fiktif (PDF, satu halaman, bukan dari `make_data.py`). Campur B/L, packing list dan invoice dengan tata letak yang berbeda. Simpan di `eval/ground_truth/`.
2. Buat `eval/ground_truth/v6.json`. Ketik nilainya persis seperti yang tercetak. Kolom yang tidak ada di halaman diisi `null`. Nama kolom tiap jenis ada di `finetune/schema.py` (`KEYS`); semuanya harus ada:
   ```
   [{"file": "eval/ground_truth/contoh-01.pdf", "doc_type": "packing_list",
     "answer": {"packing_list_number": "PL-01", "document_date": "10-JUN-2026", "exporter_name": "...", "importer_name": "...",
                "bl_number": null, "container_numbers": ["ABCU1234567"], "total_packages": "120 CTNS",
                "net_weight": "900 KGS", "gross_weight": "1000 KGS"}}]
   ```
3. Cek semua label dua kali **sebelum** melihat jawaban model, lalu commit. Program menolak jalan kalau label belum di-commit.
4. Isi `.env` untuk model yang dites, lalu di folder repo:
   ```
   uv run --project apps/api python -m eval.run test
   ```
   - Model dasar: `EXTRACTION_PROVIDER=olmocr`, `OLMOCR_TYPED_MODEL` kosong. Untuk v2: isi `OLMOCR_TYPED_MODEL`. Keduanya butuh GPU sewaan, jadi ini keputusanmu.
   - Gemini: `EXTRACTION_PROVIDER=gemini`. Dokumennya terkirim ke Google.
   - Ollama: `EXTRACTION_PROVIDER=ollama`.
5. Hasil tersimpan di `eval/results/`. Tiap model hanya boleh dites sekali. v2 dipakai kalau kolom benarnya lebih banyak dan nilai karangannya tidak bertambah.

Untuk coba cepat dengan 6 dokumen contoh, ganti `test` dengan `smoke`.

## Unggah v2 ke Hugging Face (opsional, sekitar 15 menit)
Belum ada yang diunggah. Kartu modelnya siap di `docs/model-card-olm-ocr-cipl-v2.md`.
1. Dari Google Drive, unduh folder `tradeflow-olmocr-v2/v2/best`.
2. Salin kartu model ke folder itu dengan nama `README.md`. Hapus baris "Draft. Not uploaded...".
3. Di terminal: `uvx --from huggingface_hub hf auth login`, lalu `uvx --from huggingface_hub hf upload NAMA-AKUN/olm-ocr-cipl-v2 FOLDER-BEST . --private`
4. Baca halamannya di Hugging Face. Kalau sudah benar, ubah menjadi publik di Settings.
5. Di halaman `olm-ocr-cipl-v1`, tambahkan di baris pertama README: `Replaced by olm-ocr-cipl-v2. v1 was worse than the base model; do not use it.`
