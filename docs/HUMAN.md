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
