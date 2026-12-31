# Yang hanya bisa kamu kerjakan

Urutan: yang paling cepat dulu. Waktu di sini adalah perkiraan untuk kamu.

## Buat akun admin pertama (sekitar 1 menit)
Tidak perlu untuk demo: `demo.py` membuat akunnya sendiri.
1. Database harus sudah jalan. Isi `DATABASE_URL` dan `OWNER_DATABASE_URL` di `.env`. Tanpa Docker: `uv run python ../../scripts/local_db.py start` (di `apps/api`) mencetak kedua baris itu.
2. Jalankan, lalu ketik kata sandi (12 sampai 200 karakter) saat diminta:
   ```
   cd apps/api
   uv run python -m src.migrate
   uv run python -m src.modules.auth.create_user emailkamu@contoh.id --company "Nama Perusahaan"
   ```
3. Buka http://localhost:3000 dan masuk. Kalau alamat web lain, isi `WEB_ORIGINS` di `.env`.

## Simpan checkpoint riwayat di luar database

Rantai hash dapat menunjukkan perubahan atau penghapusan di tengah, tetapi pemeriksaan rantai saja tidak membuktikan bahwa bagian akhirnya masih utuh. Buat checkpoint dan simpan di tempat tepercaya yang tidak bisa diubah oleh pihak yang dapat mengubah database.

```bash
cd apps/api
uv run python -m src.modules.audit.verify --export /path/aman/checkpoint-pertama.json
# Pada pemeriksaan berikutnya, bandingkan checkpoint lama dan ekspor yang baru:
uv run python -m src.modules.audit.verify --compare /path/aman/checkpoint-pertama.json --export /path/aman/checkpoint-berikutnya.json
```

Pilih nama file baru setiap kali; ekspor tidak menimpa file lama. Checkpoint mendeteksi perubahan atau hilangnya riwayat sampai baris yang dicatat, bukan penghapusan baris yang ditambahkan setelah checkpoint terbaru.

## Periksa golden dan routing sebelum memakai hasilnya

Label di `eval/fixtures/golden_v1` dibuat bersama PDF sintetisnya dan belum diperiksa secara independen. Periksa setiap label terhadap PDF tanpa melihat jawaban model. Jangan ubah `eval/ground_truth/v6.json` mengikuti keluaran model.

`uv run --project apps/api python -m eval.run golden` memakai provider non-stub yang dikonfigurasi. `uv run --project apps/api python -m eval.run routing` membutuhkan endpoint olmOCR yang diizinkan serta `OLMOCR_MODEL` dan `OLMOCR_TYPED_MODEL` yang berbeda. Kedua perintah membuat panggilan model langsung; perbandingan golden dan routing baru belum dijalankan di GPU. Baca kegagalan dan ID batch yang cocok sebelum membaca metrik. Penggunaan GPU sewaan dan biayanya membutuhkan keputusan pemilik; jangan jalankan model berat di laptop ini. Lihat [audit-v6.md](audit-v6.md) dan `finetune/PANDUAN-FINETUNE.md`.

## Bersihkan `.mcp.json` (sekitar 2 menit)
File ini menyalakan alat bantu Supabase, Linear, Sentry, Vercel dan PostHog, padahal proyek ini tidak memakainya lagi. Tiap alat mengunduh paket dari internet dan menerima kunci aksesmu. Hapus semua bagian selain `github`, lalu commit.

## Putuskan nasib 8 PDF formulir pelayaran (sekitar 5 menit)
Di `eval/fixtures/` ada 8 PDF (Cordelia, Evergreen, Hapag, MSC, Maersk). Hak pakainya tidak jelas, tetapi file itu sudah ada di repo GitHub kamu. Demo tidak memakainya, dan ada tes yang menjaganya. Saya tidak menghapusnya.
1. Kalau kamu tidak yakin punya hak: `git rm -r eval/fixtures`, hapus juga `apps/api/tests/test_demo.py`, lalu commit.
2. Itu tidak menghapusnya dari riwayat git. Untuk benar-benar hilang, buat repo menjadi privat, atau tulis ulang riwayatnya. Itu keputusanmu.

## Coba Docker sekali (opsional, sekitar 10 menit)
Tidak wajib: CI di GitHub sudah menjalankannya di Linux, dari unggah sampai diterima, dengan memori 443 MiB (`docs/evidence/docker-stats-ci.md`). Di komputermu sendiri belum pernah dicoba.
1. Buka Docker Desktop, tunggu sampai siap.
2. Salin `.env.example` menjadi `.env`, lalu ganti `POSTGRES_PASSWORD` dan `APP_DB_PASSWORD` (huruf dan angka saja, dua yang berbeda).
3. Di folder repo jalankan `docker compose up -d --build`, lalu `docker compose ps`. `db` dan `api` harus `healthy`.
4. Selesai: `docker compose down`.

## Demo online di Vercel (tidak perlu dilakukan, hanya perlu tahu)
Proyek Vercel `tradeflow-ai` membangun `Dockerfile.vercel` tiap kali `main` berubah. Setelannya: framework `container`, wilayah `sin1`, `PORT=3000`.
- Datanya hilang kalau tidak ada yang memakai sekitar 5 menit. Itu sengaja: jangan pernah memasukkan dokumen asli.
- Cek kapan saja: `uv run --project apps/api python scripts/try_demo.py https://ai-tradeflow.vercel.app`
- Variabel lama di Vercel (`NEXT_PUBLIC_SUPABASE_*`, `NEXTAUTH_*`, `NEXT_PUBLIC_API_URL`) tidak dipakai lagi. Kamu boleh menghapusnya di Settings.

## Tandai alarm GitGuardian (sekitar 3 menit)
GitGuardian menandai 5 "rahasia" di pull request. Semuanya sudah dicek dan bukan rahasia: tempat kosong `${...}` di `docker-compose.yml`, password sekali pakai di CI, dan alamat uji `127.0.0.1@evil.com`. Buka dashboard GitGuardian dan tandai sebagai *false positive* atau *test credential*.

## Coba foto dari HP asli (sekitar 20 menit)
Batas kualitas foto dibuat dari contoh yang dirusak oleh program. Foto 10 halaman fiktif dengan HP: bagus, goyang, gelap, dan ada bayangan. Unggah, lalu catat mana yang salah ditolak atau salah lolos. Angkanya ada di `apps/api/src/modules/intake/quality.py`.

## Unggah v2 ke Hugging Face (opsional, sekitar 15 menit)
Belum ada yang diunggah. Kartu modelnya siap di `docs/model-card-olm-ocr-cipl-v2.md`.
1. Dari Google Drive, unduh folder `tradeflow-olmocr-v2/v2/best`.
2. Salin kartu model ke folder itu dengan nama `README.md`. Hapus baris "Draft. Not uploaded...".
3. Di terminal: `uvx --from huggingface_hub hf auth login`, lalu `uvx --from huggingface_hub hf upload NAMA-AKUN/olm-ocr-cipl-v2 FOLDER-BEST . --private`
4. Baca halamannya di Hugging Face. Kalau sudah benar, ubah menjadi publik di Settings.
5. Di halaman `olm-ocr-cipl-v1`, tambahkan di baris pertama README: `Replaced by olm-ocr-cipl-v2. v1 was worse than the base model; do not use it.`

## Rekam video demo 3 menit (sekitar 30 menit)
1. Di folder repo: `uv run --project apps/api python demo.py --reset`. Buka alamat yang dicetak, lalu masuk.
2. Menit 1: unggah tiga PDF dari `eval/integration_fixtures/CIPL_HappyPath_CDP_01`. Klik satu kolom, tunjukkan tanda kuning di dokumen. Setujui.
3. Menit 2: unggah tiga PDF dari `CIPL_Rejected_CDP_01`. Tunjukkan tombol setuju yang terkunci, lalu perbaiki: jumlah paket `480 CTNS`, nilai CIF `14618.00`, NIB `8120012345670`, kode HS `73199000`.
4. Menit 3: buka History. Katakan terus terang: CEISA di sini simulator, dan demo memakai jawaban rekaman, bukan model.
5. Rekam dengan Snipping Tool (Win+Shift+R). Jangan tampilkan file dari `eval/fixtures`.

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

## Pasang di server (opsional, sekitar 2 jam, butuh biaya server dan domain)
`compose.prod.yaml` dan `scripts/backup.sh` sudah disiapkan, tetapi belum pernah dijalankan.
1. Coba Docker di komputer sendiri dulu (langkah di atas).
2. Arahkan domain ke server. Buka hanya port 80 dan 443.
3. Isi `.env` di server: dua kata sandi yang baru, `DOMAIN`, dan `WEB_ORIGINS=https://domainkamu`.
4. `docker compose -f docker-compose.yml -f compose.prod.yaml up -d --build`
5. Baca bagian atas `scripts/backup.sh`, jadwalkan tiap hari, dan coba satu kali pemulihan.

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
