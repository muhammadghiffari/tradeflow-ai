# Handover: TradeFlow v6, pemeriksaan foto, demo online, dan merge ke main

- Tanggal & Status: 2026-12-25 | Sedang berjalan
- Root Proyek & Branch/Commit Terakhir: root repo `tradeflow-ai` (`.`), branch `v6/end-to-end`, commit terakhir yang sudah di-push `197e02415df38a0ada1cbd836b72b2f2207a46de`. Base `main` = `c077d743be852092402bf29515950ab5874e2735`. Pull request: https://github.com/muhammadghiffari/tradeflow-ai/pull/3 (terbuka). Perubahan setelah commit itu ada di bagian 2.
- Tool Asal: Claude Code

Cara membaca status di arsip ini:
- **[Terverifikasi]**: perintahnya dijalankan dan hasilnya dilihat di sesi ini, atau hasil dari CI/Vercel yang dibaca langsung.
- **[Tercatat]**: hasil dari sesi sebelumnya yang tertulis di `docs/PROGRESS.md` atau `finetune/HASIL-V2.md`, tidak diulang di sini.
- **[Dugaan]**: belum diuji.

Repo ini **publik**. Jangan menulis rahasia, alamat email pribadi, atau dokumen asli di dalamnya.

## 1. Tujuan, Ruang Lingkup, & Batasan Wajib

### Masalah yang diselesaikan
TradeFlow membaca tiga dokumen impor (bill of lading, packing list, commercial invoice). Model AI mengusulkan nilai, kode biasa memeriksa tiap nilai, orang membetulkan dan menyetujui, lalu deklarasi dikirim ke **simulator** CEISA 4.0. Tidak pernah tersambung ke bea cukai asli. Proyek ini portofolio untuk pekerjaan AI engineer: agen AI, dan model AI yang jalan lokal untuk data sensitif.

### Permintaan terakhir pemilik (yang sedang dikerjakan)
1. Jelaskan lengkap susunan LangGraph, pembagian tugasnya, dan orchestrator-nya.
2. Ambang kualitas gambar: kapan diarahkan ke orang, kapan ke OCR lain, kapan pengguna diminta scan ulang (blur, kontras, cahaya, ukuran). Sudah dibuat, lihat bagian 3 dan Lampiran C.
3. Push, pull request, dan merge ke `main` kalau semua sudah selesai.
4. Prototipe online yang bisa dicoba, di Vercel.
5. Paket handover ini, `AGENTS.md`, dan `CLAUDE.md`.

### Definisi selesai
- CI hijau di pull request 3, lalu merge ke `main` dengan merge commit.
- `https://ai-tradeflow.vercel.app` menjalankan versi 6: tombol "Start the demo", kirim set contoh, setujui, sampai status `accepted`, dicoba lewat browser **dan** `scripts/try_demo.py`.
- Dokumen (`README.md`, `docs/PROGRESS.md`, `docs/HUMAN.md`, `docs/INTERVIEW.md`, `docs/DECISIONS.md`) sesuai kenyataan.
- Penjelasan orkestrasi dikirim ke pemilik dalam bahasa Indonesia sederhana.
- Catatan: v6.0 menurut PRD **tetap belum "done"** karena R12 (15 dokumen berlabel) dan video 3 menit hanya bisa dikerjakan pemilik. Jangan membuat tag `v6.0.0`.

### Aturan dan larangan dari pemilik (masih berlaku)
1. Jangan bertanya di tengah jalan. Putuskan, tulis satu baris di `docs/DECISIONS.md` (nomor berikutnya setelah D96), lanjutkan.
2. Jangan membuang fitur yang dipertahankan `docs/PRD-v6.md`.
3. Mode privat adalah fitur terpenting: `EXTRACTION_PROVIDER=ollama` tidak boleh membuat koneksi ke luar, dan tes yang membuktikannya harus tetap lulus (`apps/api/tests/extraction/test_private_mode.py`).
4. Jawaban model tidak pernah dipercaya. Kode biasa memeriksa:
   - nomor kontainer = 4 huruf + 7 angka; nomor segel yang menempel dipisahkan; bentuk lain ke orang;
   - jumlah kemasan butuh satuan kemasan (CTNS, PKGS, PALLETS, CARTONS); jumlah dalam SET atau PCS ke orang;
   - setiap nilai dari scan, foto, atau tulisan tangan ke orang, seyakin apa pun modelnya.
5. Training sudah selesai. Jangan training lagi dan jangan memulai pekerjaan GPU/cloud. v2 hanya untuk dokumen ketikan.
6. Jangan menulis atau mengubah label tes. Kalau dokumen berlabel kurang dari 20, tes akhir tetap terbuka.
7. Jangan mengunggah apa pun ke Hugging Face. Pemilik yang memutuskan (langkahnya di `docs/HUMAN.md`).
8. Delapan PDF formulir pelayaran di `eval/fixtures/` tidak boleh ada di demo.
9. Jangan menulis ulang riwayat git, jangan force push, jangan mem-push tag.
10. Jangan memasang perangkat lunak sistem di komputer pemilik. Laptopnya RAM 8 GB tanpa GPU yang bisa dipakai; jangan menjalankan vLLM, Surya, MinerU, atau PaddleOCR di sana.
11. Jangan mengarang hasil, label, kunci, atau screenshot. Yang gagal ditulis gagal.
12. Kalau sesuatu hanya bisa dikerjakan pemilik, tulis langkah pendek dalam bahasa Indonesia sederhana di `docs/HUMAN.md`.
13. Push, pull request, merge ke `main`, dan demo online **sudah diizinkan** oleh pemilik. Membuat akun baru, menyetujui syarat layanan, membeli, atau memasang integrasi berbayar **belum diizinkan**.
14. Jangan menurunkan proteksi keamanan (misalnya mematikan proteksi deployment Vercel) tanpa izin.

### Gaya dan konvensi
- Kode, komentar, commit, README, DECISIONS, PROGRESS, AUDIT: bahasa Inggris sederhana, kalimat pendek. HUMAN, INTERVIEW, laporan, dan jawaban ke pemilik: bahasa Indonesia sederhana.
- Kode paling sedikit yang menyelesaikan masalah. Lebih baik menghapus daripada menambah. Tidak ada dependensi baru untuk sesuatu yang sudah ada di pustaka standar atau paket terpasang.
- Tes gagal ditulis lebih dulu. Jalan pintas dengan batas yang diketahui diberi komentar `shortcut: <batas>, <kapan diperbaiki>`.
- Python: ruff, panjang baris 120, target py313. Web: biome 1.9.4, TypeScript. Nama rute dan status memakai snake_case; teks untuk pengguna adalah kalimat Inggris yang menyebut apa yang harus dilakukan.
- Satu modul hanya boleh mengimpor modul lain lewat `service.py`. Semua pengaturan lewat `apps/api/src/config.py`.
- Commit dibuat setelah tiap tugas.

## 2. Status Pekerjaan & Kronologi Keputusan

### Sudah selesai dan terverifikasi

| Pekerjaan | Bukti | Hasil |
|---|---|---|
| Tugas 1 sampai 12 dari rencana v6 | `docs/PROGRESS.md`, tiap tugas dengan perintahnya | [Tercatat] selesai, kecuali tes akhir (R12) |
| Pemeriksa kualitas foto dan scan, commit `914dfeb` | `uv run pytest -q tests/intake` (di `apps/api`) | [Terverifikasi] lulus; 16 tes di `tests/intake/test_quality.py` |
| Demo publik satu kontainer dan dua pekerjaan CI, commit `197e024` | GitHub Actions run `51718276992` | [Terverifikasi] `web`, `backend`, `online-demo`, `compose` semuanya `success` |
| Semua tes server | CI: `uv run pytest -q` | [Terverifikasi] `893 passed in 81.34s (0:01:21)` di Linux |
| Tes browser | `pnpm --filter web test:e2e` di Windows, Microsoft Edge | [Terverifikasi] `8 passed (5.8m)` |
| R13, memori kontainer di bawah 2 GB | pekerjaan CI `compose`, `docker stats --no-stream` | [Terverifikasi] web 44.23 MiB, worker 168.1 MiB, api 164.3 MiB, db 32.98 MiB, simulator 32.97 MiB, `total 443 MiB` |
| Satu set dokumen lewat docker compose | CI: `scripts/try_demo.py http://localhost:3000` | [Terverifikasi] `accepted`, 12 s |
| Image dibangun dan jalan di Vercel (preview) | deployment `READY`, log runtime | [Terverifikasi] `ready after 9 s`, wilayah `sin1`, tombol "Start the demo" menjawab 200 |
| Nilai model v2 dan model dasar | `uv run --project apps/api python -m eval.run saved` | [Tercatat] dasar 567/660, v2 642/660 (60 dokumen); 60/66 dan 61/66 (6 dokumen) |

### Masih setengah jalan (belum di-commit saat arsip ini ditulis)

| Berkas | Isi perubahan | Keadaan |
|---|---|---|
| `apps/web/src/lib/api-url.ts` | cadangan `NEXT_PUBLIC_API_URL` dihapus | biome dan `tsc --noEmit` bersih; belum dicoba di Vercel |
| `Dockerfile.vercel` | `INTERNAL_API_URL=http://127.0.0.1:8888` ditambahkan di tahap akhir | belum dibangun |
| `scripts/try_demo.py` | setelah `needs_review`, membuka halaman `/batches/{id}` dan menuntut status 200 | belum dijalankan |
| `.github/workflows/ci.yml` | pekerjaan `online-demo` menjalankan kontainer dengan `-e NEXT_PUBLIC_API_URL=http://127.0.0.1:9` | belum dijalankan |
| `README.md`, `docs/DECISIONS.md` (D92 sampai D96), `docs/HUMAN.md`, `docs/INTERVIEW.md` | kualitas foto, demo online, routing | ditulis |
| `docs/PROGRESS.md` | R13, CI, demo publik, bagian kualitas foto | **belum diperbarui**; masih menulis "local only" dan "R13 not shown" |
| `docs/HUMAN.md`, bagian "Coba Docker sekali" | masih menulis bahwa Docker belum pernah dijalankan | **belum diperbarui**; CI sudah menjalankannya |
| `AGENTS.md`, `CLAUDE.md`, `docs/handoff/` | paket handover | dibuat bersama arsip ini |

Dua peninjau otomatis sedang memeriksa commit `914dfeb` dan `197e024` (keamanan demo publik; salah tolak pada pemeriksa foto). Hasilnya belum ada saat arsip ini ditulis.

### Kronologi keputusan sesi ini
1. Pemilik meminta ambang kualitas gambar. Dipilih pengukuran dengan Pillow saat unggah, bukan model OCR kedua (D92 sampai D94).
2. Pemilik mengizinkan push, PR, merge, dan demo online. Vercel dipilih karena sudah dihubungkan pemilik; bentuknya satu kontainer supaya tidak perlu akun baru (D95).
3. Demo publik butuh cara masuk tanpa kata sandi bersama: tiap pengunjung mendapat perusahaan kosong sendiri (D96).
4. Proyek Vercel diubah: framework `nextjs` menjadi `container`; root directory, build command, install command, dan output directory dikosongkan; wilayah `iad1` menjadi `sin1`; variabel sistem Vercel dibuka untuk kontainer; variabel `PORT=3000` ditambahkan.
5. Branch di-push, PR 3 dibuka, CI hijau pada percobaan pertama.
6. Demo dicoba di preview Vercel lewat browser: halaman setelah masuk gagal. Akar masalah ditemukan (lihat bawah) dan diperbaiki, belum diuji ulang.

### Pendekatan yang GAGAL, jangan diulang

| Dicoba | Gagal karena | Yang dipakai |
|---|---|---|
| Server web memakai `INTERNAL_API_URL \|\| NEXT_PUBLIC_API_URL \|\| "http://localhost:8888"` di Vercel | `INTERNAL_API_URL` hanya ada di tahap build, dan proyek Vercel masih punya variabel lama `NEXT_PUBLIC_API_URL` ke alamat luar. Halaman `/upload` gagal: `⨯ Error: The API answered 404.` Cookie sesi pengunjung ikut terkirim ke alamat itu | cadangan dihapus, `INTERNAL_API_URL` diisi di tahap akhir |
| `scripts/try_demo.py` hanya memanggil `/api` | panggilan `/api` lewat rewrite yang alamatnya ditulis saat build, jadi selalu benar; galat di atas tidak terlihat di CI | skrip juga membuka satu halaman |
| Batas tolak blur 0.12 | satu halaman kosong dengan cetakan tembus dari belakang ditolak sebagai "blurred" | kontras di bawah 20% kertas hanya menjadi peringatan `faint`; batas tolak blur 0.1 |
| Parameter tes berisi byte gambar tanpa `ids=` | pytest menaruh id ke `os.environ` dan gagal | `ids=` pada `parametrize` |
| Menambah rute `/api/auth/demo` tanpa mengubah tes | `test_every_route_needs_a_session` gagal | rute itu masuk ke `open_routes` di `tests/auth/test_sign_in.py` |
| Migrasi dan halaman dengan async psycopg | mode async checkpointer LangGraph tidak jalan di event loop bawaan Windows | SQLAlchemy sinkron di psycopg 3 (D03) |
| Penjaga mode privat hanya dengan audit hook Python | di Windows `asyncio` membuka koneksi lewat kode bawaan yang tidak memanggil hook, dan `connect(("contoh.com", 443))` bertanya ke DNS sebelum hook | dua jalur itu ditutup terpisah di `apps/api/src/private_mode.py` |
| v1 dari fine-tune | hampir semua token yang dilatih adalah gambar dan perintah; hasilnya 39 lawan 47 dari 54 kolom, lebih buruk dari model dasar. Skor lama 90,59% tidak sah karena notebook mengubah label sebelum menilai | v2; v1 jangan dipakai |

## 3. Keputusan Arsitektur & Teknis

Semua 96 keputusan ada utuh di Lampiran E. Yang paling menentukan:

| Keputusan | Alasan | Alternatif yang ditolak | Dampak |
|---|---|---|---|
| Modular monolith: satu kode FastAPI dijalankan sebagai `api` dan `worker` | satu pengembang, sedikit pekerjaan per menit; simpan persetujuan, antre, dan riwayat terjadi dalam satu transaksi | microservices versi lama | modul saling mengimpor hanya lewat `service.py` |
| PostgreSQL 17 satu-satunya layanan data: tabel, antrean `jobs`, checkpoint LangGraph, riwayat | antrean ikut transaksi yang sama | Celery, Redis, Kafka | layanan baru butuh baris di `docs/DECISIONS.md` |
| LangGraph berisi alur **tetap**: `extract` → `check` → berhenti → `submit` | alur bea cukai harus bisa ditebak; model tidak punya alat | multi-agent, model memilih langkah | model tidak bisa memicu pengiriman walaupun dokumen berisi perintah |
| Checkpoint hanya menyimpan tempat (`batch_id`, `review_id`); data dan keputusan di tabel (D12) | posisi graph yang salah tidak boleh bisa mengirim apa pun | data di state graph | `declaration.service._open` memeriksa status dan persetujuan sendiri |
| Yang disetujui adalah satu versi data dengan SHA-256 | mengubah satu nilai membatalkan persetujuan | menyetujui "batch" | `reviews.data`, `data_sha256`, `cancelled_at`; SHA-256 juga harus ada di riwayat (D86) |
| Nomor AJU disimpan sebelum mengirim dan dipakai lagi saat mencoba ulang | program bisa mati tepat setelah mengirim | nomor baru tiap percobaan | status `uncertain`: data terkunci sampai jawabannya jelas |
| Routing model per jenis halaman (D10) | v2 lebih baik di ketikan (642 lawan 567 dari 660), tidak membantu di tulisan tangan (43 lawan 44 dari 55) | satu model untuk semua | `providers/olmocr.py`: halaman `text` ke `OLMOCR_TYPED_MODEL`, halaman `image` ke `OLMOCR_MODEL` |
| Foto jelek ditolak dengan saran, bukan dilempar ke OCR kedua (D94) | detail yang tidak tertangkap kamera tidak bisa dibaca model mana pun; dua model yang menebak sama terlihat seperti bukti | Surya, PaddleOCR, atau suara terbanyak | `intake/quality.py` dijalankan saat unggah, sebelum model |
| Demo satu kontainer di Vercel, hanya provider `stub` (D95) | tidak perlu akun atau syarat layanan baru | Neon + Vercel Functions (butuh persetujuan pemilik), VPS (berbayar) | data hilang saat kontainer berhenti; kontainer kedua tidak mengenal pengunjung yang pertama |
| Tiap pengunjung demo mendapat perusahaan kosong sendiri (D96) | satu kata sandi bersama bisa dikunci orang dan membuka berkas orang lain | akun demo bersama | `PUBLIC_DEMO` hanya boleh dengan `stub`; tanpa itu rutenya 404 |

### Orkestrasi lengkap

```text
Pengguna mengunggah 3 berkas
  api: storage.stage -> periksa isi, ukuran, kualitas gambar
       tidak terbaca -> 422 dengan saran foto ulang (selesai di sini)
       meragukan     -> documents.warning, lanjut
  api: satu transaksi: batches + documents + jobs(kind=extract) + audit_log
worker: claim(jobs) FOR UPDATE SKIP LOCKED, sewa 300 detik
  LangGraph thread = batch_id
    node extract -> extraction.service.read_batch : provider membaca tiap halaman
    node check   -> extraction.service.check_batch: checks.py menilai tiap jawaban
    BERHENTI sebelum submit; batches.status = needs_review
orang: edit / confirm tiap kolom needs_check; validation CV001-CV014 harus ready
  api: approve -> reviews(data, sha256) + jobs(kind=submit) + audit_log, satu transaksi
worker: LangGraph thread = "<job.id>:<job.attempts>"
    node submit  -> declaration.service.submit: kirim data yang disetujui
  jobs(kind=ask_result) bertanya ke bea cukai sampai ada hasil
batches.status = accepted | rejected | uncertain | failed
```

Pembagian tugas:

| Siapa | Tugas | Tidak boleh |
|---|---|---|
| Model | membaca satu halaman dan menjawab JSON | memilih langkah, menyetujui, mengirim |
| Kode biasa | mengukur foto, membersihkan nilai, membandingkan tiga dokumen, menyusun dan mengirim deklarasi | menebak nilai kosong |
| Orang | membetulkan, mengonfirmasi, menyetujui satu versi | mengubah data setelah dikirim atau saat status `uncertain` |
| LangGraph | mengingat sampai di mana satu batch dan berhenti sebelum `submit` | menyimpan data atau keputusan |
| Worker | mengambil pekerjaan, mengulang dengan jeda 10, 20, 40, 80 detik, menyerah setelah 5 kali dan menyerahkan ke orang | berjalan dua sekaligus dengan model lambat (lihat bagian 7) |

Ambang kualitas gambar (urutan pemeriksaan persis seperti ini; kode utuh di Lampiran C):

| Urutan | Ukuran | Batas | Hasil |
|---|---|---|---|
| 1 | kecerahan kertas (level 90%) | < 60 | `dark`, ditolak |
| 2 | kontras (kertas dikurangi level 0,2%) | < 8 | halaman kosong, dianggap baik |
| 3 | sisi terpanjang | < 600 piksel | `small`, ditolak |
| 4 | kontras | < 20% dari kertas | `faint`, peringatan |
| 5 | ketajaman (tepi terkuat dibagi kontras) | < 0.1 | `blurred`, ditolak |
| 6 | sisi terpanjang | < 1000 piksel | `small`, peringatan |
| 7 | kecerahan kertas | < 130 | `dark`, peringatan |
| 8 | ketajaman | < 0.4 | `blurred`, peringatan |
| 9 | bagian tergelap dari 4×4 | < 0.6 × bagian paling terang | `uneven`, peringatan |

Jenis halaman ditentukan `pages.py`: kurang dari 50 huruf dan angka di lapisan teks berarti halaman `image`. Untuk PDF, sebuah halaman diukur hanya kalau satu gambar menutupi lebih dari separuhnya. Batas dikalibrasi pada 15 halaman contoh yang dirusak bertahap oleh program, **bukan** foto HP asli. Silau, lipatan, miring, dan tepi terpotong tidak diukur.

## 4. Peta File & Perubahan Kode

`git diff --name-status main..197e024`: 399 berkas (211 ditambah, 149 dihapus, 39 diubah), `25359 insertions(+), 29020 deletions(-)`. Daftar lengkapnya di Lampiran G. Yang inti:

| Path | Simbol | Isi dan ketergantungan |
|---|---|---|
| `apps/api/src/config.py` | `Settings`, `settings` | satu-satunya pembaca environment; menolak konfigurasi mode privat yang tidak lokal |
| `apps/api/src/db.py`, `migrate.py` | `get_engine`, `psycopg_url`, `session_scope`; `migrate`, `set_app_password` | koneksi; migrasi dijalankan sebagai pemilik database |
| `apps/api/src/private_mode.py` | `install`, `is_local`, `is_loopback` | menolak koneksi dan pencarian nama ke luar |
| `apps/api/src/worker.py` | `HANDLERS`, `ON_DEAD`, `run`, `drain`, `_work`, `_give_up` | menjalankan `jobs`; memakai `graph.py` dan `declaration/service.py` |
| `apps/api/src/modules/jobs.py` | `Job`, `enqueue`, `claim`, `finish`, `fail`, `bury_abandoned`, `LeaseLost` | antrean |
| `apps/api/src/modules/intake/quality.py` | `measure`, `ADVICE`, `EDGE` | ukuran foto; dipakai `storage.py` |
| `apps/api/src/modules/intake/storage.py` | `stage`, `keep`, `path_of`, `_check_pdf`, `_check_image`, `_scan`, `_judge` | isi berkas diperiksa, nama berkas = SHA-256 |
| `apps/api/src/modules/intake/service.py`, `routes.py` | `create_batch`, `lock_batch`, `lock_version`, `set_status`, `DOC_TYPES`, `Batch`, `Document`; `DocumentOut.warning` | unggah |
| `apps/api/src/modules/extraction/graph.py` | `State`, `run_to_review`, `run_submission` | LangGraph, Lampiran B |
| `apps/api/src/modules/extraction/service.py` | `read_batch`, `check_batch`, `give_up`, `fields_of`, `to_declaration`, `edited_value` | dipakai graph, review, validation, declaration |
| `apps/api/src/modules/extraction/checks.py` | `check_extraction`, `check_document`, `edited_value` | aturan tiap nilai |
| `apps/api/src/modules/extraction/providers/` | `provider_for`, `Stub`, `Gemini`, `Ollama`, `Olmocr` | satu antarmuka |
| `apps/api/src/modules/extraction/schema.py`, `reasons.py`, `numbers.py`, `pages.py` | `KEYS`, `prompt`, `fit`, `CEISAFields`; `REASONS`; `parse_number`; `read_pages`, `picture` | `KEYS`, `prompt`, `fit` harus sama dengan `finetune/schema.py` (dicek `test_schema.py`) |
| `apps/api/src/modules/validation/` | `validate`, `readiness`, `KINDS` | membaca `packages/db/validation_rules.json` tiap kali |
| `apps/api/src/modules/review/service.py` | `edit`, `confirm`, `approve`, `locked`, `lock`, `approved_in_history` | persetujuan |
| `apps/api/src/modules/declaration/` | `submit`, `ask_result`, `give_up`, `retry`; `send`, `ask`; `build` | pengiriman |
| `apps/api/src/modules/audit/` | `record`, `history`, `row_hash`, `check`; `verify.py` | riwayat berantai hash |
| `apps/api/src/modules/auth/` | `sign_in`, `start_session`, `start_demo`, `current_user`, `current_admin`, `create_user` | sesi dengan cookie `tradeflow_session` |
| `apps/web/src/lib/api-url.ts`, `session.ts`, `api.ts`, `apps/web/src/proxy.ts` | `API_URL`, `getUser`, `getSystem` | server web ke api; CSP |
| `apps/web/src/components/paper.tsx`, `app/(dashboard)/upload/page.tsx`, `batches/[id]/page.tsx`, `batches/[id]/review/page.tsx`, `app/sign-in/page.tsx` | halaman | peringatan foto, set contoh, tombol demo |
| `apps/simulator/main.py` | CEISA tiruan | data di memori |
| `Dockerfile.vercel`, `scripts/online_demo.sh`, `scripts/try_demo.py` | `prepare` / jalan; `main` | demo publik |
| `docker-compose.yml`, `compose.prod.yaml`, `scripts/backup.sh`, `scripts/local_db.py`, `demo.py` | pemasangan biasa, server, database lokal, demo satu perintah | `compose.prod.yaml` belum pernah dijalankan |
| `eval/run.py`, `eval/score.py`, `eval/results/2026-12-25-2945713-saved.json` | `saved`, `smoke`, `test` | penilaian |

Perbaikan terpenting yang belum di-commit:

```ts
/** Where the web server finds the API. The browser itself only talks to the web address. */
export const API_URL = process.env.INTERNAL_API_URL || "http://localhost:8888";
```

```dockerfile
ENV PATH="/app/apps/api/.venv/bin:/usr/lib/postgresql/17/bin:$PATH" PYTHONUNBUFFERED=1 \
    DATABASE_URL=postgresql+psycopg://tradeflow_app@127.0.0.1:5432/postgres \
    INTERNAL_API_URL=http://127.0.0.1:8888 \
    EXTRACTION_PROVIDER=stub PUBLIC_DEMO=1 STORAGE_DIR=/tmp/tradeflow/uploads CEISA_POLL_SECONDS=2 PORT=3000
```

```python
        version = wait_for(batch, "needs_review")["version"]
        page = client.get(f"/batches/{batch}")  # made by the web server, which finds the API by another address
        if page.status_code != 200:
            sys.exit(f"the page of the declaration: {page.status_code}")
```

## 5. Kontrak Data, API, & Aturan Bisnis Kritis

Skema database utuh: Lampiran A. Skema request dan response JSON utuh: Lampiran F.

### Endpoint
Semua butuh cookie sesi kecuali `sign-in`, `demo`, `sign-out`, dan `/health`. Data perusahaan lain dijawab 404, bukan 403.

| Metode dan path | Isi | Jawaban penting |
|---|---|---|
| `POST /api/auth/sign-in` | `{"email", "password"}` | 200 + cookie `tradeflow_session` (12 jam); 401; 5 kata sandi salah mengunci akun 15 menit |
| `POST /api/auth/demo` | kosong | 200 + cookie; 404 kalau `PUBLIC_DEMO` mati |
| `POST /api/auth/sign-out`, `GET /api/auth/me` | | 204; `{"email", "role"}` |
| `POST /api/users` | `{"email", "password", "role"}` | hanya admin; 201 |
| `POST /api/batches` | multipart: `files` tiga kali dan `doc_types` tiga kali, urutannya sama | 201; 413 di atas 20 MB per berkas; 422 dengan alasan |
| `GET /api/batches`, `GET /api/batches/{batch_id}` | | daftar 100 terbaru; satu batch dengan `documents[].warning` |
| `GET /api/batches/{batch_id}/documents/{document_id}/file`, `/pages`, `/pages/{number}` | | berkas asli; halaman; gambar halaman |
| `GET /api/batches/{batch_id}/fields` | | semua kolom dengan `status`, `reason`, `note`, `page`, `source` |
| `PATCH /api/batches/{batch_id}/fields/{field_id}` | `{"version", "value"}` | versi baru; 409 kalau versinya lama; 422 kalau nilainya ditolak |
| `POST /api/batches/{batch_id}/fields/{field_id}/confirm` | `{"version"}` | sama |
| `GET /api/batches/{batch_id}/validation` | | `ready` atau `blocked` dan temuannya |
| `POST /api/batches/{batch_id}/approve` | `{"version"}` | 200; 409; 422 kalau belum siap |
| `GET /api/batches/{batch_id}/review` | | persetujuan terakhir atau `null` |
| `GET /api/batches/{batch_id}/submission`, `POST /api/batches/{batch_id}/submission/retry` | `{"version"}` untuk retry | AJU, status, alasan; 204 |
| `GET /api/history`, `GET /api/batches/{batch_id}/history` | | riwayat |
| `GET /api/system`, `GET /health` | | provider dan mode privat; kesehatan |

Permintaan yang mengubah data harus membawa header `Origin` yang ada di `WEB_ORIGINS`.

### Status
- `batches.status`: `extracting` → `needs_review` → `approved` → `submitting` → `accepted` | `rejected` | `uncertain` | `failed`. Mengubah kolom mengembalikan ke `needs_review`, menaikkan `version`, dan membatalkan persetujuan.
- Terkunci untuk perubahan: `extracting`, `submitting`, `uncertain`, `accepted`.
- `submissions.status`: `queued`, `uncertain`, `received`, `accepted`, `rejected`, `failed`. `queued` berarti bea cukai pasti belum punya deklarasinya.
- `fields.status`: `ok`, `needs_check`, `confirmed`, `edited`. `fields.source`: `text_layer`, `image`, `person`.
- `jobs.status`: `queued`, `running`, `done`, `dead`. `jobs.kind`: `extract`, `submit`, `ask_result`. `MAX_ATTEMPTS = 5`, sewa 300 detik.
- Pengiriman: `SENDS, POLLS = 5, 60`. State LangGraph: `batch_id: str`, `review_id: str`.

### Kolom per dokumen
```python
KEYS = {
    "bill_of_lading": ["bl_number", "bl_date", "exporter_name", "importer_name", "vessel_name", "voyage_number",
                       "port_of_loading", "port_of_discharge", "container_numbers", "total_packages", "gross_weight"],
    "packing_list": ["packing_list_number", "document_date", "exporter_name", "importer_name", "bl_number",
                     "container_numbers", "total_packages", "net_weight", "gross_weight"],
    "invoice": ["invoice_number", "document_date", "exporter_name", "importer_name", "importer_npwp", "importer_nib",
                "incoterms", "currency", "fob_value", "freight_value", "insurance_value", "cif_value", "hs_codes"],
}
```
Bentuk tetap setelah diperiksa: uang dan berat `12500.75`, kemasan `480 CTNS`, tanggal `2026-06-12`, kontainer `MRKU1234567`.

### Aturan bisnis (`packages/db/validation_rules.json`)

| ID | Aturan | Tingkat |
|---|---|---|
| CV001 | kode HS tepat 8 angka (bentuk saja, tidak dicocokkan ke BTKI) | ERROR |
| CV002 | CIF = FOB + freight + asuransi, toleransi 0,5% | ERROR |
| CV003 | NIB 13 angka | ERROR |
| CV004 | NPWP 16 angka, atau 15 bentuk lama (dikirim dengan 0 di depan) | ERROR |
| CV005 | kontainer 4 huruf dan 7 angka | WARNING |
| CV006 | nomor B/L sama di semua dokumen | ERROR |
| CV007 | berat kotor B/L dan packing list sama, toleransi 1% | ERROR |
| CV008 | jumlah kemasan sama | ERROR |
| CV009, CV010 | kapal/voyage; urutan tanggal | tidak aktif, datanya tidak dibaca |
| CV011 | pelabuhan dengan UN/LOCODE dalam kurung, misalnya `NINGBO (CNNGB)` | ERROR |
| CV012 | daftar kontainer sama, urutan bebas | ERROR |
| CV013 | importir sama di semua dokumen | ERROR |
| CV014 | eksportir sama | WARNING |

ERROR memblokir persetujuan.

### Aturan yang dibahas di chat dan perlu diingat
- Jangan menyebut sistem ini "multi-agent". Ini alur tetap dengan satu model pembaca.
- "Akurasi 97%" tidak boleh ditulis tanpa "60 dokumen fiktif".
- "OCR lain" di proyek ini hanya berarti routing model dasar dan v2. Tidak ada Surya atau PaddleOCR di repo.
- Biaya training v2 tidak pernah dicatat. Jangan mengarang angkanya.
- Mode privat belum pernah dijalankan dengan model asli. Tesnya memakai Ollama tiruan.

## 6. Environment, Dependensi, & Perintah Kerja

### Variabel environment (nama saja)
- Wajib: `DATABASE_URL` (role `tradeflow_app`), `OWNER_DATABASE_URL` (hanya untuk migrasi).
- Docker compose: `POSTGRES_PASSWORD`, `APP_DB_PASSWORD`; server: `DOMAIN`.
- Opsional: `VALIDATION_RULES_PATH`, `STORAGE_DIR`, `WEB_ORIGINS`, `NEW_USER_PASSWORD`, `PUBLIC_DEMO`, `EXTRACTION_PROVIDER` (`stub`, `gemini`, `ollama`, `olmocr`), `EXTRACTION_TIMEOUT`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_VISION`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `OLMOCR_BASE_URL`, `OLMOCR_MODEL`, `OLMOCR_TYPED_MODEL`, `CEISA_BASE_URL`, `CEISA_TIMEOUT`, `CEISA_RETRY_SECONDS`, `CEISA_POLL_SECONDS`.
- Web: `INTERNAL_API_URL` (build dan jalan), `NEXT_PUBLIC_DEMO` (hanya build).
- Tes: `TEST_DATABASE_URL`. Skrip demo: `DEMO_EMAIL`, `DEMO_PASSWORD`.
- Dari Vercel: `VERCEL_PROJECT_PRODUCTION_URL`, `VERCEL_BRANCH_URL`, `VERCEL_URL`, `PORT`.
- Variabel lama di proyek Vercel yang tidak dipakai lagi: `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_*`, `NEXTAUTH_*`.

### Versi [Terverifikasi]
Python 3.13.0, uv 0.11.21, Node 22.20.0, pnpm 9.15.0, PostgreSQL 17, fastapi 0.136.3, uvicorn 0.48.0, sqlalchemy 2.0.50, psycopg 3.3.11, langgraph 1.2.2, langgraph-checkpoint-postgres 3.3.0, pymupdf 1.27.2.3, pillow 12.2.0, pydantic 2.13.4, pydantic-settings 2.14.1, httpx 0.28.1, argon2-cffi 25.1.0, pytest 9.0.3, ruff 0.15.14, next 16.2.6, react 19.2.0, biome 1.9.4.

### Perintah yang berhasil dijalankan
```bash
# server (dari root repo)
cd apps/api && uv sync --extra dev
uv run python ../../scripts/local_db.py start    # PostgreSQL 17 tanpa Docker; juga: stop, url
uv run pytest -q
uv run ruff check --config pyproject.toml . ../../eval ../../demo.py ../../scripts

# web (dari root repo)
pnpm install --frozen-lockfile
pnpm --filter web lint
pnpm --filter web typecheck
pnpm --filter web build
pnpm --filter web test:e2e

# lain (dari root repo)
uv run --project apps/api python demo.py                                        # semuanya, satu perintah
uv run --project apps/api python scripts/try_demo.py http://localhost:3000      # butuh PUBLIC_DEMO atau DEMO_EMAIL
uv run --project apps/api python -m eval.run saved
```
Tes server lebih cepat kalau folder `tests/extraction`, `tests/declaration`, dan sisanya dijalankan sebagai tiga proses bersamaan. Docker hanya terbukti di CI: `docker compose up -d --build --wait` dan `docker build -f Dockerfile.vercel -t tradeflow-demo .`.

## 7. Bug, Edge Case, & Risiko Tersisa

1. **Halaman gagal di Vercel setelah masuk.** Langkah: buka demo di deployment commit `197e024`, tekan "Start the demo". Pesan di layar: `This page could not be opened` / `The TradeFlow server gave no answer. Check that the API is running, then try again.` Log: `⨯ Error: The API answered 404.` Berkas: `apps/web/src/lib/api-url.ts`, `apps/web/src/lib/session.ts`, `Dockerfile.vercel`. Akar masalah dibaca dari kode dan log; perbaikannya sudah ditulis, belum terbukti di Vercel.
2. **GitGuardian merah di PR 3**: `5 secrets uncovered!`. Kelima tempatnya sudah dibaca dan bukan rahasia: tempat kosong `POSTGRES_PASSWORD` dan `APP_DB_PASSWORD` di `docker-compose.yml`, kata sandi sekali pakai untuk database CI di `.github/workflows/ci.yml` (dua tempat), dan alamat uji di `apps/api/tests/extraction/test_private_mode.py`. Hanya pemilik yang bisa menandainya di dashboard GitGuardian. Jangan menulis ulang riwayat untuk ini.
3. **Demo kehilangan data** saat kontainer Vercel berhenti (sekitar 5 menit tanpa pengunjung di production, sekitar 30 detik di preview). Cookie lama lalu dijawab `401 {"detail":"Sign in first."}`. [Terverifikasi] di preview.
4. **[Dugaan]** Kalau Vercel menyalakan kontainer kedua saat ramai, pengunjung bisa berpindah dan kehilangan sesinya.
5. **[Dugaan]** Worker di Vercel mungkin hanya maju selama ada permintaan berjalan. Halaman bertanya tiap dua detik, jadi seharusnya cukup; belum dicoba.
6. Batas permintaan Vercel 4,5 MB. Halaman unggah demo membatasi total 4 MB.
7. Batas kualitas foto belum dicoba dengan foto HP asli.
8. Dengan dua worker dan model lambat (lebih dari 300 detik), dokumen yang sama bisa dibaca dua kali dan berakhir `dead`. Berkas: `apps/api/src/worker.py`, `modules/jobs.py`. Jalankan satu worker saja.
9. Tiga dokumen yang sama diunggah dua kali menjadi dua deklarasi, tanpa peringatan.
10. Tidak ada cara mengganti kata sandi atau memblokir akun dari layar. Orang yang tahu alamat email bisa membuat akun itu terkunci terus.
11. `verify` tidak bisa menemukan baris riwayat paling baru yang dihapus, kecuali hash terakhir dicatat di tempat lain.
12. Daftar hanya menampilkan 100 deklarasi terbaru.
13. `finetune/test_kit.py::test_data_is_repeatable` gagal tanpa program sistem `poppler`.
14. `.mcp.json` masih menyalakan alat yang tidak dipakai (Supabase, Linear, Sentry, Vercel, PostHog). Pemilik yang memutuskan.
15. Hak pakai 8 PDF di `eval/fixtures/` tidak jelas, dan berkasnya sudah ada di repo publik. Pemilik yang memutuskan.
16. `docs/INTERVIEW.md` dan `docs/HUMAN.md` ikut terbaca publik di repo ini. Pemilik yang memutuskan apakah dipindahkan.

### R1 sampai R13

| ID | Hasil |
|---|---|
| R1 sampai R11 | lulus; bukti per baris di `docs/PROGRESS.md` |
| R12 evaluasi jujur | **terbuka**: 5 dari 20 dokumen berlabel, kurang 15. Gemini dan Ollama belum pernah dinilai |
| R13 kontainer di bawah 2 GB | **lulus** di CI: 443 MiB |

## 8. Rencana Langkah Berikutnya (Berurutan)

1. **Buktikan perbaikan halaman demo.** Berkas: `apps/web/src/lib/api-url.ts`, `Dockerfile.vercel`, `scripts/try_demo.py`, `.github/workflows/ci.yml` (sudah diubah). Commit, push ke `v6/end-to-end`. Sukses: pekerjaan CI `online-demo` hijau dengan `NEXT_PUBLIC_API_URL` palsu, dan di preview Vercel halaman `/upload` terbuka setelah "Start the demo".
2. **Selesaikan temuan peninjau** pada `apps/api/src/modules/intake/quality.py`, `storage.py`, dan jalur demo. Perbaiki yang terbukti dengan tes yang gagal dulu; catat yang ditolak di `docs/DECISIONS.md`. Sukses: `uv run pytest -q` dan ruff bersih.
3. **Coba alur penuh di preview Vercel lewat browser**: "Start the demo" → "Set that is accepted" → periksa → setujui → `accepted`; lalu "Set with a mistake" harus terblokir; lalu satu foto buram harus ditolak dengan saran. Sukses: ketiganya terjadi tanpa galat di konsol.
4. **Perbarui `docs/PROGRESS.md`**: bagian kualitas foto dan demo online, R13 lulus dengan angka CI, "CI green" dan "Public demo" di tabel "Done means". Perbarui `docs/HUMAN.md` bagian "Coba Docker sekali" dan komentar "not shown" di `docker-compose.yml`. Sukses: tidak ada kalimat yang bertentangan dengan bagian 2 arsip ini.
5. **Merge PR 3** dengan merge commit setelah CI hijau: `gh pr merge 3 --merge`. GitGuardian boleh tetap merah (lihat 7.2). Sukses: `git log origin/main` berisi commit merge, CI di `main` hijau.
6. **Buktikan demo publik**: tunggu deployment production `READY`, lalu `uv run --project apps/api python scripts/try_demo.py https://ai-tradeflow.vercel.app`. Kalau alamatnya meminta login Vercel, jangan mematikan proteksi; pastikan domain itu terpasang ke deployment production. Sukses: tercetak baris yang diawali `accepted:`, dan alur di browser berhasil.
7. **Jelaskan orkestrasi** ke pemilik dalam bahasa Indonesia sederhana (bahan: bagian 3). Sebutkan apa yang belum terbukti.
8. **Hanya pemilik**: 15 dokumen berlabel (R12), mode privat dengan Ollama asli, foto HP asli, video 3 menit, tanda GitGuardian, `.mcp.json`, 8 PDF, Hugging Face. Langkahnya di `docs/HUMAN.md`. Sukses: R12 lulus, lalu tag `v6.0.0` boleh dibuat kalau pemilik memintanya.

## 9. Prompt Pembuka Lintas Agen (Siap Tempel)

```text
Lanjutkan proyek TradeFlow. Baca docs/handoff/2026-12-25-v6-demo-online.md sampai habis; itu sumber kebenaran utama.
Baca juga AGENTS.md. Patuhi semua larangan di bagian 1 dan semua keputusan di bagian 3 dan Lampiran E; jangan dibahas ulang.
Cek dulu keadaan sekarang dengan: git status, git log -3, dan status pull request 3. Kalau berbeda dari arsip, percayai repo.
Lalu langsung kerjakan Langkah 1 di bagian 8, dan teruskan berurutan sampai selesai.
Tulis tes yang gagal dulu, jalankan perintah di bagian 6, dan tunjukkan hasilnya sebelum bilang selesai.
Jangan mengarang hasil, label, atau kunci. Jangan menulis rahasia; repo ini publik.
Jawab pemilik dalam bahasa Indonesia yang sederhana.
```

---

# Lampiran (disalin utuh dari repo)

## Lampiran A. Migrasi database

Tabel checkpoint LangGraph dibuat oleh `PostgresSaver.setup()` di `src/migrate.py`, setelah berkas-berkas ini.

### `packages/db/migrations/20261224_006_v6_core.sql`

```sql
-- TradeFlow v6 core. A fresh schema: the v5 migrations are gone, there was no production data.

CREATE TABLE companies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL
);

CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES companies (id),
    email text NOT NULL,
    password_hash text NOT NULL,
    role text NOT NULL DEFAULT 'operator' CHECK (role IN ('operator', 'admin')),
    failed_logins integer NOT NULL DEFAULT 0,
    locked_until timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email_key ON users (lower(email));

CREATE TABLE sessions (
    token_hash text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id),
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE batches (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES companies (id),
    created_by uuid NOT NULL REFERENCES users (id),
    status text NOT NULL DEFAULT 'extracting' CHECK (status IN
        ('extracting', 'needs_review', 'approved', 'submitting', 'accepted', 'rejected', 'failed')),
    version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX batches_company_idx ON batches (company_id, created_at DESC);

CREATE TABLE documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id uuid NOT NULL REFERENCES batches (id),
    doc_type text NOT NULL CHECK (doc_type IN ('bill_of_lading', 'packing_list', 'invoice')),
    filename text NOT NULL,
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    mime text NOT NULL,
    size bigint NOT NULL CHECK (size > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch_id, sha256),
    UNIQUE (batch_id, doc_type)
);

CREATE TABLE fields (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id uuid NOT NULL REFERENCES documents (id),
    batch_id uuid NOT NULL REFERENCES batches (id),
    key text NOT NULL,
    value jsonb,
    page integer,
    status text NOT NULL CHECK (status IN ('ok', 'needs_check', 'confirmed', 'edited')),
    reason text,
    source text NOT NULL CHECK (source IN ('text_layer', 'image', 'person')),
    raw jsonb,
    updated_by uuid REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, key)
);
CREATE INDEX fields_batch_idx ON fields (batch_id);

CREATE TABLE reviews (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id uuid NOT NULL REFERENCES batches (id),
    version integer NOT NULL,
    approved_by uuid NOT NULL REFERENCES users (id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    data jsonb NOT NULL,
    data_sha256 text NOT NULL,
    cancelled_at timestamptz
);
CREATE UNIQUE INDEX reviews_one_valid_per_batch ON reviews (batch_id) WHERE cancelled_at IS NULL;

CREATE TABLE submissions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    review_id uuid NOT NULL UNIQUE REFERENCES reviews (id),
    batch_id uuid NOT NULL REFERENCES batches (id),
    aju text NOT NULL UNIQUE,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'accepted', 'rejected', 'failed')),
    payload jsonb NOT NULL,
    reason text,
    response jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX submissions_batch_idx ON submissions (batch_id);

CREATE TABLE jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind text NOT NULL,
    payload jsonb NOT NULL,
    unique_key text NOT NULL UNIQUE,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'dead')),
    attempts integer NOT NULL DEFAULT 0,
    run_at timestamptz NOT NULL DEFAULT now(),
    locked_by text,
    locked_until timestamptz,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX jobs_open_idx ON jobs (run_at) WHERE status IN ('queued', 'running');

CREATE TABLE audit_log (
    id bigserial PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    batch_id uuid REFERENCES batches (id),
    user_id uuid REFERENCES users (id),
    actor text NOT NULL,
    action text NOT NULL,
    before jsonb,
    after jsonb,
    at timestamptz NOT NULL,
    prev_hash text NOT NULL UNIQUE,  -- unique: two rows can never follow the same row
    hash text NOT NULL
);
CREATE INDEX audit_log_company_idx ON audit_log (company_id, id);
CREATE INDEX audit_log_batch_idx ON audit_log (batch_id, id);
```

### `packages/db/migrations/20261225_007_field_note.sql`

```sql
-- What the checks cut off from a value and a person may want to know, for example the seal number of a container.
ALTER TABLE fields ADD COLUMN note text;
```

### `packages/db/migrations/20261226_008_submission.sql`

```sql
-- `uncertain`: sent, or perhaps sent, and customs gave no clear answer. A person tries again with the same number.
ALTER TABLE batches DROP CONSTRAINT batches_status_check, ADD CONSTRAINT batches_status_check CHECK (status IN
    ('extracting', 'needs_review', 'approved', 'submitting', 'uncertain', 'accepted', 'rejected', 'failed'));

-- queued: customs cannot have it. received: customs confirmed that it has it, the result is still open.
ALTER TABLE submissions
    DROP CONSTRAINT submissions_status_check,
    ADD CONSTRAINT submissions_status_check CHECK (status IN
        ('queued', 'uncertain', 'received', 'accepted', 'rejected', 'failed')),
    ALTER COLUMN payload DROP NOT NULL,  -- refused before a payload could be built
    ADD COLUMN calls integer NOT NULL DEFAULT 0,  -- how often customs was called; the sends come before the questions
    ADD COLUMN calls_left integer NOT NULL DEFAULT 0;  -- until a person has to decide
```

### `packages/db/migrations/20261227_009_app_role.sql`

```sql
-- The api and the worker sign in as tradeflow_app, which owns nothing. Migrations run as the owner.
DO $$
BEGIN
    CREATE ROLE tradeflow_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
EXCEPTION WHEN duplicate_object OR unique_violation THEN
    NULL;  -- a role belongs to the whole server, so another database may have made it
END $$;

GRANT USAGE ON SCHEMA public TO tradeflow_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO tradeflow_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO tradeflow_app;
GRANT DELETE ON sessions TO tradeflow_app;
REVOKE INSERT, UPDATE ON schema_migrations FROM tradeflow_app;
REVOKE UPDATE ON audit_log FROM tradeflow_app;

-- for later tables; on a new database that includes the LangGraph checkpoints, which are made after these files
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO tradeflow_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO tradeflow_app;

-- The owner is stopped as well. That is against mistakes: an owner can still remove the trigger.
CREATE FUNCTION audit_log_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only: % refused', TG_OP;
END $$;
CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_is_append_only();
```

### `packages/db/migrations/20261228_010_history_id.sql`

```sql
-- The database gives a history row its number. With a chosen, very high one, a row would stay the last one for ever,
-- and nothing could be written after it.
REVOKE INSERT ON audit_log FROM tradeflow_app;
GRANT INSERT (company_id, batch_id, user_id, actor, action, before, after, at, prev_hash, hash) ON audit_log TO tradeflow_app;
```

### `packages/db/migrations/20261229_011_history_order.sql`

```sql
-- A row must follow the last one, and no hash may come twice. So nobody can add a row that blocks the next one.
ALTER TABLE audit_log ADD CONSTRAINT audit_log_hash_key UNIQUE (hash);
CREATE FUNCTION audit_log_follows_the_last_row() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.hash = repeat('0', 64) OR NEW.prev_hash IS DISTINCT FROM
        coalesce((SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1), repeat('0', 64)) THEN
        RAISE EXCEPTION 'audit_log: a new row must follow the last one';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER audit_log_in_order BEFORE INSERT ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_follows_the_last_row();
```

### `packages/db/migrations/20261230_012_scan_warning.sql`

```sql
-- What makes a scan or photo hard to read, and what helps, measured at the upload. Null for a good one and for typed pages.
ALTER TABLE documents ADD COLUMN warning text;
```

## Lampiran B. Orkestrasi

### `apps/api/src/modules/extraction/graph.py`

```python
"""The flow of one batch: extract -> check -> (a person reviews) -> submit.

The checkpoint in PostgreSQL holds only the batch id and the place in the flow; the data is in the tables (D12).
"""

import uuid
from contextlib import suppress
from typing import TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from ...config import settings
from ...db import psycopg_url, session_scope
from ..declaration import service as declaration
from ..jobs import Job
from ..review import service as review
from . import service


class State(TypedDict):
    batch_id: str
    review_id: str  # from the approval on


class _Late(Exception):  # noqa: N818
    """Another worker already brought this batch to a person."""


def _extract(state: State) -> None:
    service.read_batch(uuid.UUID(state["batch_id"]))
    _stop_when_late(state)


def _check(state: State) -> None:
    service.check_batch(uuid.UUID(state["batch_id"]))
    _stop_when_late(state)


def _stop_when_late(state: State) -> None:
    """After a lost lease two workers run the same flow. A checkpoint of the slower one would become the latest one and
    put the flow back before `submit`, so it ends without writing.

    The other worker can still finish between this look and the write, a few milliseconds. That is harmless:
    run_submission() sets the place itself, and the submission looks at the tables only."""
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        latest = _flow.compile(checkpointer=saver).get_state(_config(state["batch_id"]))
    if not {"extract", "check"} & set(latest.next):
        raise _Late


def _config(thread: str) -> dict:
    return {"configurable": {"thread_id": thread}}


def _submit(state: State) -> None:
    declaration.submit(uuid.UUID(state["review_id"]))


_flow = StateGraph(State)
_flow.add_node("extract", _extract)
_flow.add_node("check", _check)
_flow.add_node("submit", _submit)
_flow.add_edge(START, "extract")
_flow.add_edge("extract", "check")
_flow.add_edge("check", "submit")
_flow.add_edge("submit", END)


def run_to_review(session: Session, job: Job) -> None:
    """The `extract` job: run until the stop before `submit`, or go on where a crash left it. Never runs `submit`."""
    batch_id = job.payload["batch_id"]
    config = _config(batch_id)
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        graph = _flow.compile(checkpointer=saver, interrupt_before=["submit"])
        state = graph.get_state(config)
        with suppress(_Late):
            if not state.values:
                graph.invoke({"batch_id": batch_id}, config, durability="sync")
            elif state.next and "submit" not in state.next:
                graph.invoke(None, config, durability="sync")


def run_submission(session: Session, job: Job) -> None:
    """The `submit` job: go on after the approval, in a new thread for every attempt, so that no other worker, however
    late, can end this one. The flow is first put to the stop before `submit`; whether anything is sent is decided in
    the tables (D12)."""
    review_id = job.payload["review_id"]
    with session_scope() as own:  # closed before customs is called
        batch_id = str(review.get(own, uuid.UUID(review_id)).batch_id)
    config = _config(f"{job.id}:{job.attempts}")
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        graph = _flow.compile(checkpointer=saver)
        graph.update_state(config, {"batch_id": batch_id, "review_id": review_id}, as_node="check")
        graph.invoke(None, config, durability="sync")
```

### `apps/api/src/modules/jobs.py`

```python
"""Background work as rows in PostgreSQL. The worker loop is in src/worker.py."""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, FetchedValue, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base

MAX_ATTEMPTS = 5


class LeaseLost(Exception):  # noqa: N818
    """The job is not, or no longer, held by this session: another worker may be doing it."""


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    kind: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    unique_key: Mapped[str]
    status: Mapped[str] = mapped_column(server_default=FetchedValue())
    attempts: Mapped[int] = mapped_column(server_default=FetchedValue())
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    locked_by: Mapped[str | None]
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())


_abandoned = and_(Job.status == "running", Job.locked_until <= func.now())


def enqueue(session: Session, kind: str, payload: dict, unique_key: str, delay: float = 0) -> uuid.UUID:
    """Add a job in the caller's transaction, due after `delay` seconds. A known unique_key returns the job that exists, done or dead too."""
    new_id = session.scalar(
        insert(Job).values(kind=kind, payload=payload, unique_key=unique_key, run_at=func.now() + timedelta(seconds=delay))
        .on_conflict_do_nothing(index_elements=[Job.unique_key]).returning(Job.id)
    )
    return new_id or session.scalars(select(Job.id).where(Job.unique_key == unique_key)).one()


def claim(session: Session, worker_id: str, lease_seconds: int = 300) -> Job | None:
    """Take the next job that is due. Commit at once, then finish() or fail() it with this same session."""
    due = (
        select(Job.id)
        .where(or_(
            and_(Job.status == "queued", Job.run_at <= func.now()),
            and_(_abandoned, Job.attempts < MAX_ATTEMPTS),
        ))
        .order_by(Job.run_at, Job.created_at).limit(1).with_for_update(skip_locked=True)
    )
    job = session.scalars(
        update(Job).where(Job.id == due.scalar_subquery()).values(
            status="running", attempts=Job.attempts + 1, locked_by=worker_id,
            locked_until=func.now() + timedelta(seconds=lease_seconds), updated_at=func.now(),
        ).returning(Job),
        execution_options={"synchronize_session": False, "populate_existing": True},
    ).one_or_none()
    if job:
        session.info[job.id] = (worker_id, job.attempts)  # the proof that _held() asks for
    return job


def finish(session: Session, job_id: uuid.UUID) -> None:
    """Mark the job done. In one transaction with the job's own changes, a lost lease undoes those too."""
    _close(_held(session, job_id), "done")


def fail(session: Session, job_id: uuid.UUID, error: str) -> Job:
    """Queue the job again after a pause (10, 20, 40, 80 s), or end it as `dead` after MAX_ATTEMPTS."""
    job = _held(session, job_id)
    job.last_error = error.replace("\x00", "")  # PostgreSQL text cannot hold NUL
    _close(job, "queued" if job.attempts < MAX_ATTEMPTS else "dead")
    job.run_at = func.now() + timedelta(seconds=5 * 2**job.attempts)
    return job


def bury_abandoned(session: Session) -> list[Job]:
    """End jobs whose worker died on the last attempt; claim() does not hand those out again."""
    jobs = session.scalars(
        select(Job).where(_abandoned, Job.attempts >= MAX_ATTEMPTS).with_for_update(skip_locked=True)
    ).all()
    for job in jobs:
        job.last_error = f"the worker stopped before the lease ended, {job.attempts} times"
        _close(job, "dead")
    return list(jobs)


def _held(session: Session, job_id: uuid.UUID) -> Job:
    """The locked row, if the claim made with this session is still the latest one."""
    job = session.get(Job, job_id, with_for_update=True, populate_existing=True)
    if job is None or job.status != "running" or session.info.get(job_id) != (job.locked_by, job.attempts):
        raise LeaseLost(f"job {job_id} is not held by this session")
    return job


def _close(job: Job, status: str) -> None:
    job.status = status
    job.locked_by = job.locked_until = None
    job.updated_at = func.now()
```

### `apps/api/src/worker.py`

```python
"""Background worker: uv run python -m src.worker (add --once to stop when no job is due)."""

import logging
import os
import signal
import socket
import sys
import threading
import uuid
from collections.abc import Callable

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from . import private_mode
from .config import settings
from .db import session_scope
from .modules.declaration.service import ask_result
from .modules.declaration.service import give_up as submission_failed
from .modules.extraction.graph import run_submission, run_to_review
from .modules.extraction.service import give_up as extraction_failed
from .modules.jobs import Job, LeaseLost, bury_abandoned, claim, fail, finish

log = logging.getLogger(__name__)

POLL_SECONDS = 1.0

# kind -> handler(session, job). The handler's changes and "done" are saved in one transaction; an exception undoes
# them and the job is tried again later. So a handler may run more than once, and what must survive a failed attempt
# goes in its own session_scope().
# shortcut: a lease is 300 s and is not renewed. With one worker that is fine; before a second one is started, renew it
# while a model reads, or a slow set of documents is read twice and can end as failed.
HANDLERS: dict[str, Callable[[Session, Job], None]] = {
    "extract": run_to_review, "submit": run_submission, "ask_result": ask_result}
# kind -> hook(session, job), called when a job is given up: put the batch in a state that a person can see.
ON_DEAD: dict[str, Callable[[Session, Job], None]] = {
    "extract": extraction_failed, "submit": submission_failed, "ask_result": submission_failed}


def drain() -> int:
    """Run jobs until none is due and return how many were run."""
    worker_id, count = _new_worker_id(), 0
    while _work(worker_id):
        count += 1
    return count


def run(stop: threading.Event) -> None:
    worker_id = _new_worker_id()
    log.info("worker %s started", worker_id)
    while not stop.is_set():
        try:
            busy = _work(worker_id)
        except OperationalError as error:  # a restarted database; an open job is taken again when its lease ends
            log.error("the database is not available: %s", type(error.orig).__name__)
            busy = False
        if not busy:
            stop.wait(POLL_SECONDS)
    log.info("worker %s stopped", worker_id)


def main(args: list[str]) -> None:
    if settings.private:
        private_mode.install(settings.service_hosts)
    if args == ["--once"]:
        drain()
        return
    if args:
        sys.exit(__doc__)
    stop = threading.Event()

    def ask_to_stop(*_: object) -> None:
        stop.set()  # the running job is finished first
        signal.signal(signal.SIGINT, signal.default_int_handler)  # a second Ctrl+C stops at once

    signal.signal(signal.SIGINT, ask_to_stop)
    signal.signal(signal.SIGTERM, ask_to_stop)
    run(stop)


def _new_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def _work(worker_id: str) -> bool:
    """Run one job; False when none is due."""
    with session_scope() as session:
        for abandoned in bury_abandoned(session):
            _give_up(session, abandoned)
        job = claim(session, worker_id)
        session.commit()
        if job is None:
            return False

        job_id, kind = job.id, job.kind
        try:
            if kind not in HANDLERS:
                raise LookupError(f"no handler for job kind {kind!r}")
            HANDLERS[kind](session, job)
            finish(session, job_id)
            session.commit()
        except Exception as error:
            session.rollback()
            log.exception("job %s (%s) failed", job_id, kind)
            try:
                job = fail(session, job_id, f"{type(error).__name__}: {error}")
            except LeaseLost:
                log.warning("job %s (%s) now belongs to another worker", job_id, kind)
                return True
            if job.status == "dead":
                _give_up(session, job)
        return True


def _give_up(session: Session, job: Job) -> None:
    log.error("job %s (%s) is dead: %s", job.id, job.kind, job.last_error)
    if job.kind in ON_DEAD:
        try:
            with session.begin_nested():
                ON_DEAD[job.kind](session, job)
        except Exception:  # the job must still end, or it would come back forever
            log.exception("the hook for dead job %s (%s) failed", job.id, job.kind)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    main(sys.argv[1:])
```

## Lampiran C. Kualitas gambar

### `apps/api/src/modules/intake/quality.py`

```python
"""Can a person and a model read this scan or photo? Measured with Pillow only, before any model sees it.

The limits come from sample pages that were blurred, darkened and faded step by step (tests/intake/test_quality.py),
not from real phone photos. So only a picture that is clearly useless is refused; a doubtful one gets a warning.
shortcut: glare, folds, a tilted page and a cut-off edge are not measured, add them when real photos show the need.
"""

from PIL import Image, ImageFilter

EDGE = 1288  # pixels on the longest side, the size that the models see
ADVICE = {  # problem -> how the page is, and what helps
    "small": "has too few pixels. Move closer until the page fills the picture, or scan it at 200 dpi or more",
    "dark": "is too dark. Use more light, and keep your own shadow off the page",
    "blurred": "is blurred. Hold the camera still and tap on the text to focus, or use a scanner",
    "faint": "has very little contrast. Use more light, or a darker setting of the scanner",
    "uneven": "is much darker in one part. Lay it flat in even light, and leave the table out of the picture",
}


def measure(image: Image.Image, pixels: int | None = None) -> tuple[str, bool] | None:
    """(problem, useless), or None for a good picture and for an empty page.

    pixels: the longest side of the original scan, when `image` is a rendering of it."""
    size = pixels or max(image.size)
    grey = image.convert("L")
    grey.thumbnail((EDGE, EDGE), Image.LANCZOS)
    paper = _level(grey, 0.9)
    contrast = paper - _level(grey, 0.002)
    if paper < 60:
        return "dark", True
    if contrast < 8:  # nothing is written here, like the back of a page
        return None
    if size < 600:
        return "small", True
    if contrast < 0.2 * paper:  # too little to judge the sharpness: maybe print that shines through from the back
        return "faint", False
    # the strongest edges compared with the contrast, so that a dark picture does not look blurred
    edges = grey.filter(ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), 1, 128)).crop(
        (2, 2, grey.width - 2, grey.height - 2))
    sharpness = max(_level(edges, 0.998) - 128, 128 - _level(edges, 0.002)) / contrast
    if sharpness < 0.1:
        return "blurred", True
    if size < 1000:
        return "small", False
    if paper < 130:
        return "dark", False
    if sharpness < 0.4:
        return "blurred", False
    width, height = grey.width // 4, grey.height // 4
    parts = [_level(grey.crop((x * width, y * height, (x + 1) * width, (y + 1) * height)), 0.9)
             for x in range(4) for y in range(4)]
    return ("uneven", False) if min(parts) < 0.6 * max(parts) else None


def _level(grey: Image.Image, share: float) -> int:
    """The brightness that this share of the pixels does not exceed."""
    counts, seen = grey.histogram(), 0
    wanted = sum(counts) * share
    for level, count in enumerate(counts):
        seen += count
        if seen >= wanted:
            return level
    return 255
```

## Lampiran D. Deklarasi yang dikirim

### `apps/api/src/modules/declaration/payload.py`

```python
"""The declaration in the form of the customs interface, from approved data only. Nothing is filled in or guessed."""

import re
from decimal import Decimal
from typing import Any

from ..extraction import service as extraction

_REQUIRED = [key for doc_type, keys in extraction.KEYS.items() for key in keys
             if not extraction.may_be_empty(doc_type, key)]


class PayloadRefused(Exception):  # noqa: N818
    """Nothing may be sent; the text is for the user."""


def build(data: dict[str, dict[str, Any]], aju: str) -> dict[str, Any]:
    """data is Review.data. A value that may be missing and is missing is left out."""
    fields = extraction.to_declaration(data)
    if missing := [key for key in _REQUIRED if getattr(fields, key) in (None, "", [])]:
        names = ", ".join(key.replace("_", " ") for key in missing)
        raise PayloadRefused(f"The approved data has no clear value for: {names}. Correct it and approve again.")
    payload = {
        "kodeDokumen": "20",
        "ajuNumber": aju,
        "nomorBl": fields.bl_number,
        "tglBl": fields.bl_date,
        "nomorInvoice": fields.invoice_number,
        "namaKapal": fields.vessel_name,
        "voyageNumber": fields.voyage_number,
        "pelabuhanMuat": fields.port_of_loading,
        "kodePelabuhanMuat": _port_code(fields.port_of_loading),
        "pelabuhanBongkar": fields.port_of_discharge,
        "kodePelabuhanBongkar": _port_code(fields.port_of_discharge),
        "jumlahKemasan": fields.total_packages,
        "beratKotor": _number("gross weight", fields.gross_weight),
        "beratBersih": _number("net weight", fields.net_weight),
        "nomorContainer": fields.container_numbers,
        "incoterm": fields.incoterms,
        "valuta": fields.currency,
        "nilaiFob": _number("fob value", fields.fob_value),
        "nilaiFreight": _number("freight value", fields.freight_value),
        "nilaiAsuransi": _number("insurance value", fields.insurance_value),
        "nilaiCif": _number("cif value", fields.cif_value),
        "entitas": [
            {"tipeEntitas": "IMPORTIR", "namaEntitas": fields.importer_name,
             "nomorIdentitas": _npwp(fields.importer_npwp), "nibEntitas": _bare(fields.importer_nib)},
            {"tipeEntitas": "EKSPORTIR", "namaEntitas": fields.exporter_name},
        ],
        "barang": [{"seriBarang": number, "posTarif": _bare(code)} for number, code in enumerate(fields.hs_codes, 1)],
    }
    return {key: value for key, value in payload.items() if value is not None}


def _bare(printed: str) -> str:
    """Without the separators that the rules ignore too."""
    return re.sub(r"[ .-]", "", printed)


def _port_code(port: str) -> str | None:
    """Only a code that is printed: NINGBO (CNNGB)."""
    found = re.search(r"\(([A-Z]{2}[A-Z2-9]{3})\)$", port)
    return found and found[1]


def _npwp(printed: str) -> str:
    """16 digits; the old form of a company has 15 and gets a 0 in front (D36)."""
    digits = _bare(printed)
    if not re.fullmatch(r"\d{15,16}", digits, re.ASCII):
        raise PayloadRefused("The importer NPWP does not have 15 or 16 digits. Correct it and approve again.")
    return digits.zfill(16)


def _number(name: str, value: Decimal | None) -> float | None:
    """A JSON number, unless that would send another number than the approved one."""
    if value is None:
        return None
    if Decimal(repr(float(value))) != value:
        raise PayloadRefused(f"The {name} has too many digits to be sent exactly. Correct it and approve again.")
    return float(value)
```

## Lampiran E. Semua keputusan

### `docs/DECISIONS.md`

One line each. Newest at the bottom. "Owner" means the owner's written instruction for the v6 session.

- D01 Work stays local: no push, no pull request, no pushed tag, no history rewrite. The tag `v5.2-hackathon` is local (Owner). Where the plan says "in the pull request", the text goes in `docs/PROGRESS.md`.
- D02 Tests use a real PostgreSQL 17 from the npm package `@embedded-postgres/<platform>`, kept in `.local-db/` (git-ignored). LaporIn does the same with this package family. CI uses a PostgreSQL service instead, through `TEST_DATABASE_URL`.
- D03 SQLAlchemy runs synchronously on psycopg 3. The LangGraph PostgreSQL checkpointer needs psycopg 3 as well, and its async mode does not work on the default Windows event loop.
- D04 Providers answer with the field names in `finetune/schema.py` (`KEYS`), one set per document. `CEISAFields` is the declaration-level schema, built from those fields by plain code.
- D05 The audit writer `audit.service.record()` is made in Task 3, because Tasks 4 to 8 must write audit rows in their own transactions. Task 9 adds the check command, the database permissions and the page.
- D06 The `current_user` dependency exists from Task 4 and answers 401 until Task 7 adds sign-in. There is no "disable auth" switch.
- D07 A field that needs a person has status `needs_check` and a reason. Approval is refused until a person confirms or edits each such field.
- D08 A model value that is not found in the PDF text layer goes to a person (`not_in_text`). A value read from an image page always goes to a person (`read_from_image`).
- D09 Private mode is enforced while the app runs, not only in a test: settings refuse a remote Ollama address or an Ollama cloud model, and a Python audit hook refuses connections to hosts that are not configured local services.
- D10 `olmocr` uses the v2 model only for pages with a text layer (typed). Scans and photos use the base model, and every value goes to a person.
- D11 The `stub` provider returns recorded answers for known fictional files, found by SHA-256. For any other file it returns empty fields with a reason. It never guesses.
- D12 The database holds the approval. The LangGraph checkpoint only holds the place in the flow, so a resumed graph reads the approved review again from the database before it submits.
- D13 The application number (AJU) is made once per approved review and sent with every attempt. The simulator returns the existing record for a known number, so a crash between sending and saving cannot create a second submission.
- D14 CI runs `pytest --ignore=tests/integration`: those old tests need Keycloak, MinIO and other live services that v6 removes. It stays red on the old failing tests and old ruff errors rather than hiding them.
- D15 `parse_number`: one separator before exactly three digits (`1.234`, `21.585`) is read as thousands and flagged `ambiguous`. Malformed (`13.600.00`), percent or several numbers give value `null` with `ambiguous`, so a person checks. A minus sign gives `null`. Old pipeline: flagged fields raise the `AMBIGUOUS_NUMBER` warning, which sends the batch to review.
- D16 The session that claimed a job is the one that may finish or fail it: `claim` notes worker and attempt number in `session.info`, and `finish`/`fail` compare them with the row. This keeps the planned signatures, and a worker that lost its lease is always refused (`LeaseLost`).
- D17 A job handler runs as `handler(session, job)`, and its changes and "done" are one transaction. An expired lease that nobody took may still be finished, or a job slower than its lease would never end.
- D18 A database dependency in a route is always `DbSession` from `src/db.py`: it commits before the answer is sent. FastAPI's default commits after it, so a failed commit would look like a success.
- D19 `migrate` waits for its lock by polling. A blocking advisory lock deadlocks with `CREATE INDEX CONCURRENTLY` in the LangGraph checkpointer setup (seen in a test).
- D20 Settings hold only what running code uses: `DATABASE_URL` and `VALIDATION_RULES_PATH`. Each later task adds its own. Sessions are random tokens stored as hashes, so there is no `SECRET_KEY`.
- D21 The old integration tests are deleted with the services they needed. CI runs all tests again, which ends D14.
- D22 The API reads the upload form itself, after the sign-in check, and counts the bytes: an `UploadFile` parameter would store a body of any size before the first line of our code runs. Limits: 20 MB a file, 61 MB a request, 30 pages, 40 megapixels a picture (also for pictures inside a PDF).
- D23 A file must start with the PDF, PNG or JPG signature at byte 0 and open completely. PDFs with other bytes before the header are refused, because such a file can be two formats at once.
- D24 `STORAGE_DIR` (default `storage/`, git-ignored) must be the same folder for the API and the worker. Compose mounts one volume in both.
- D25 The web app sends `/api/*` to the API as a `fallback` rewrite, so its own NextAuth routes keep working until Task 7. `proxyClientMaxBodySize` is 61 MB: with the Next default of 10 MB a larger upload hung for 30 s and failed (seen in a real run).
- D26 A checked value has one fixed form (amount `12500.75`, packages `480 CTNS`, date `2026-06-12`, container `MRKU1234567`) or is null. The model's own answer stays in `fields.raw`, a cut-off seal number in `fields.note`.
- D27 The ISO 6346 check digit of a container number is not used: all five numbers in the two fictional sets have a wrong one, so it would send every demo batch to review for no reason.
- D28 An ID, voyage number or port on a typed page passes only when its own label is printed beside or above it. Another label gives `other_number`, no known label gives `label_not_found`. On the dev set this costs no right v2 answer and catches the "Booking No." mistakes.
- D29 A date such as 08/01/2022 goes to a person (`ambiguous_date`), because it can be January or August. Incoterms must start with a known code.
- D30 Models are asked page by page. Each value then has a page and a long file fits a small context. Two pages with different values give `pages_disagree`.
- D31 In private mode the only accepted addresses are this computer and the Docker names `db`, `ollama`, `simulator` and `host.docker.internal`. Another computer in the same network counts as outside. The database address is checked too, because the guard cannot see its driver.
- D32 Before a document is sent, the Ollama provider asks `/api/show` and stops when the model has a `remote_host` or `remote_model`: a cloud model can have any local name.
- D33 On Windows, asyncio connects without a Python audit event, and `socket.connect` with a name asks DNS before the event. The private mode guard therefore also wraps those functions.
- D34 A provider failure (timeout, HTTP error, bad JSON) is a reason in the fields, and the job is not tried again. A crash in our own code is tried again, and after five times the batch goes to review with `extraction_failed`.
- D35 Default local model: `granite4:3b` (2.1 GB on ollama.com, Apache 2.0). Its page does not list Indonesian. It has not been tried here.
- D36 NPWP (CV004): 16 digits, or the old 15; a company's 16 digits are `0` plus the old 15. Sources: PMK 112/PMK.03/2022 (jdih.kemenkeu.go.id) and the tax office FAQ, https://www.pajak.go.id/system/files/2023-12/FAQ%20Terkait%20NPWP%2016%20Digit.pdf. The payload (Task 8) sends 16.
- D37 HS code (CV001): 8 digits, PMK 26/2022, https://peraturan.go.id/files/bn316-2022.pdf. Only the number of digits is checked; the lookup in the official tariff list is v6.1, and the message says so.
- D38 A different package count (CV008) is now an ERROR and blocks approval: PRD R5 wins over the old WARNING. A gross weight more than 1% apart (CV007) is an ERROR too, because R6 sends every conflict to a person.
- D39 CV012 is new: the container numbers of the bill of lading and the packing list must be the same set (ERROR). No old rule compared them.
- D40 CV009 (vessel) and CV010 (dates) are `active: false` with a reason in the JSON: v6 reads the vessel from one document only, and reads no ETD or ETA.
- D41 CV011 checks only the form of a port code, in brackets after the name: `NINGBO (CNNGB)`. Without brackets `TOKYO` would look like a code. No UN/LOCODE table is in the repo. A port without a code blocks (ERROR, as before) until a person adds it, because the declaration needs the code.
- D42 A missing value never passes silently. A comparison without one of its values gives `NOT_CHECKED`, which is shown but does not block by itself: the empty field already waits for a person, and a packing list may really have no B/L number. A missing HS code, NIB, NPWP or port code is an ERROR even after a person confirmed the empty field.
- D43 The readiness score, the XGBoost fallback rules and `nb5_xgboost.ipynb` are gone. A batch is `blocked` while a field waits for a person or an ERROR is open, else `ready`.
- D44 Corrects D31: the Docker service names count as "this computer" only inside a container (`/.dockerenv` exists). On plain Windows the office network could answer for the name `ollama` or `db`.
- D45 In private mode `DATABASE_URL` has one host, before the `/`. `?host=`, `?hostaddr=` and `?service=` are refused, also with a local value: the driver tries every host it is given.
- D46 In a document with a scanned page, a value passes only when the model read it on a typed page. For a list joined over pages, one scanned page is enough to send it to a person. A page that nobody read makes every field of that document uncertain (`page_not_read`).
- D47 A printed value must also stand at its own label: weights, amounts, package total, company names, dates, currency, delivery terms. A line of a table is not the total (`not_the_total`). Without a clear label a person decides (`label_not_found`), so an unusual layout gives more work, not a wrong `ok`.
- D48 A container number that is printed but not in the answer gives `container_missing`, except beside a B/L label. The check digit is still not used (D27).
- D49 Text that nobody can see (no contrast in the drawn page, or under about 3 points) does not count as printed. Known limit: a note or picture with dark spots drawn over a number is not noticed.
- D50 A worker that lost its lease ends without a checkpoint once another worker has finished the flow. A few milliseconds stay open, so Task 8 must check the batch status itself before it submits.
- D51 Sign-in: a random token in an HttpOnly, SameSite=Lax cookie for 12 hours; the database keeps its SHA-256. An attempt is counted before the password is checked, so parallel guesses never get more than five tries. A wrong password, an unknown e-mail and a lock give the same answer, never faster than 0.5 s.
- D52 Requests that change something need an `Origin` from `WEB_ORIGINS`; without the header they are refused. The cookie is `Secure` when that address is https, and http is accepted for this computer only. So there is no "development" switch that can be forgotten.
- D53 A batch is locked in SQL at the version the person saw; every edit or confirmation makes a new version. Approval does not change the number: the review and the batch have the same version, and the first edit after it cancels the approval.
- D54 A person may confirm that a field is empty when the declaration does not take it from that document, or can do without it: every packing list field except the net weight; on the invoice the date, both names, FOB, freight and insurance; on the bill of lading the container numbers (loose goods have none). All others must be typed.
- D55 A person may overrule where a value stands in the document, but a typed value still gets the fixed form of `checks.py`. What can be read in two ways, or an amount with a currency in it, is refused with a sentence.
- D56 Reasons have one text, in `extraction/reasons.py`, sent by the API as `message`. A reason without a text cannot be created (`FieldValue` refuses it), so the web app needs no second list.
- D57 Until Task 8 the worker does not claim `submit` jobs (`WAITING` in `src/worker.py`). They stay queued with 0 attempts, instead of ending as dead.
- D58 The dashboard and simulator pages are deleted: they only called the old `/api/v1`, and the dashboard showed invented numbers. After sign-in the list of batches opens.
- D59 New status `uncertain`: the declaration was sent, or perhaps sent, and customs gave no clear answer (timeout, 5xx, redirect, no JSON, no or another AJU, no result after 60 questions). It is never called rejected or failed. Fields stay closed then, because a corrected version would be a second declaration; a person tries again with the same AJU. `failed` means that customs cannot have it.
- D60 A send attempt is written in the history before it is sent, so a crash cannot hide it. Its result is a second row (`submission.no_answer`, `.received`, `.rejected`). Questions for the result are not in the history, only their outcome.
- D61 One job makes one HTTP call, and the pause before the next one is the `run_at` of a new job. At most 5 sends and 60 questions, then a person decides. The old circuit breaker is dropped: with one worker and five sends it protects nobody.
- D62 The `submit` job puts the graph back to the stop before `submit` and resumes it, for every attempt and every new approval. Whether anything is sent is decided only by the locked batch, the review and the submission row.
- D63 The payload is built again from the approved review for every send, after its SHA-256 is checked. A weight or amount that a JSON number cannot hold exactly is refused. The AJU has the 18 digits of the old client's pattern; the office code in it is the simulator's example, not a real one.
- D64 A 4xx answer without a customs reason ends in `failed` at once, but only when no earlier attempt may have arrived. When customs does not know a declaration any more that it had confirmed (a restarted simulator), a person sends it again; the program does not do that by itself.
- D65 The api and the worker use the database role `tradeflow_app`: it can read and add to `audit_log`, never change it, and can delete only sessions. `src.migrate` needs `OWNER_DATABASE_URL` and refuses to run when `DATABASE_URL` has another role. A trigger stops the owner too, against mistakes only: an owner can remove a trigger.
- D66 The role is made without a password by the migration; `src.migrate` sets the one in `DATABASE_URL`, already hashed. The portable local server asks for no password at all, so locally the role protects against our own code, not against a person at this computer.
- D67 `python -m src.modules.audit.verify` finds a changed, moved or missing row, but not that the newest rows were deleted, nor a chain that the owner built completely new. So it prints the last id and hash, to be kept in another place.
- D68 Wrong passwords for a known account are in the history of its company (`sign_in.failed`, `sign_in.locked`), written after the password check. An unknown e-mail has no company and is not recorded. While an account is locked no rows are added, so nobody can fill the history that way.
- D69 The final test stays closed: 5 of 20 labelled documents exist, 15 are missing. `eval/run.py` refuses below 20, with labels that are not committed, and a second time for the same model.
- D70 The published v2 scores are read out, not run again: the saved answers are scored against labels rebuilt from the same seed. The raw answers of the handwritten test are not in the repository, so those two numbers only have `finetune/HASIL-V2.md` as their source.
- D71 Evaluation refuses the stub provider: its recorded answers would be compared with themselves. Gemini and Ollama are "not run".
- D72 `finetune/test_kit.py` runs in a throwaway environment, because its drawing packages are not needed by the app. One of its 21 tests needs the system program poppler and is not run here.
- D73 The review shows a picture of the page that the api draws from the stored file, and marks a value where the same text is printed. The mark is a text search, not an answer of the model, so a scan has a picture but no marks.
- D74 The Content-Security-Policy is set in `apps/web/src/proxy.ts` with a new nonce for each request, so no page is prerendered. Styles still allow `unsafe-inline`, because the marks are placed with inline styles.
- D75 `demo.py` starts the whole program with a PostgreSQL server and folder of its own (`.local-db/demo`), so it never touches the database of a developer. The browser tests start the same file with `--name e2e`.
- D76 The analytics, settings, vessel and gauge screens are deleted: their content was invented. There is no landing page; `/` leads to sign-in or to the list.
- D77 The font Archivo comes from npm and is served by the app. No screen loads anything from another address.
- D78 After a value is saved the focus goes to the next open point, or to the approve button, but never away from another field that the person already went to.
- D79 The web app has one image, for a developer and for a server: a real build with the locked packages. The old one had a server stage that copied files which the build never makes, took packages from another registry and did not keep to the lockfile.
- D80 `turbo` is removed. There is one JavaScript app, so it had nothing to order, and it reports usage to its maker by default.
- D81 No tag `v6.0.0`: the final test, R13, CI, the public demo and the video are open. The owner sets it when they are done.
- D82 The 8 carrier PDFs stay in `eval/fixtures`, because deleting them is the owner's decision (docs/HUMAN.md). `tests/test_demo.py` fails when the demo knows one of them.
- D83 Corrects D62: the submission runs in a LangGraph thread of its own for each approval. With one thread for a batch, two workers could mix up a cancelled and a new approval, and the new one was never sent.
- D84 A batch that is still being read has version 0, so version 1 always means data that a person can see.
- D85 A rejection without our application number after an unclear attempt is unclear too (D59). A rejection that customs calls `AUTO_RECOVERABLE` is waited for, because customs may still accept it; before, a person could send a second one.
- D86 Before sending, the approved SHA-256 must also stand in the history. The api role may not choose the number of a history row.
- D87 New rules CV013 and CV014: another importer on one of the papers blocks, another exporter only warns. A trading company between buyer and maker is normal, but the importer is the one who declares.
- D88 A JSON body is cut off at 1 MB before the sign-in is checked, an answer of customs at 1 MB and at twice `CEISA_TIMEOUT`.
- D89 Corrects D83: the thread belongs to one attempt of one job, not to an approval, because a late worker could also end a retry of the same approval.
- D90 Corrects D85: after an unclear call any rejection is checked by asking customs for its status first; it counts only when customs does not know the number. Another B/L number in an answer is unclear, never refused.
- D91 A trigger lets only a history row in that follows the last one (migration 011). It needs no extra lock: `record` already takes one.
- D92 A scan or photo is measured once, at the upload, with Pillow (`intake/quality.py`): pixels, light, contrast, sharpness, shadow. Useless: refused with advice, because a new photo is quicker than typing. Doubtful: kept, with a warning beside the page. Good: the normal way, and still every value goes to a person.
- D93 The limits come from 15 sample pages made worse step by step, not from real phone photos. A page with very little contrast is never refused, because it can be print that shines through from the back.
- D94 A bad photo is not sent to a second OCR. What the camera did not catch, no model can read, and two models that agree on a guess look like proof. The route by page kind stays: typed page to v2, picture to the base model, both checked by code.
- D95 The public demo is one container on Vercel (`Dockerfile.vercel`), stub provider only. PostgreSQL inside it needs no account with another company, but the data is gone when the container stops, and a second container would not know the visitors of the first. For lasting data: a managed PostgreSQL, and a place for the files.
- D96 Each visitor of the demo gets a user in an empty company of their own (`PUBLIC_DEMO`), instead of one shared password that anybody could lock or use to read the files of others.

## Lampiran F. Skema request dan response JSON (OpenAPI)

```json
{"paths":{"/api/auth/sign-in":{"post":{"tags":["sign-in"],"summary":"Sign In","operationId":"sign_in_api_auth_sign_in_post","requestBody":{"content":{"application/json":{"schema":{"$ref":"#/components/schemas/SignIn"}}},"required":true},"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/UserOut"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/auth/demo":{"post":{"tags":["sign-in"],"summary":"Start Demo","operationId":"start_demo_api_auth_demo_post","responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/UserOut"}}}}}}},"/api/auth/sign-out":{"post":{"tags":["sign-in"],"summary":"Sign Out","operationId":"sign_out_api_auth_sign_out_post","responses":{"204":{"description":"Successful Response"}}}},"/api/auth/me":{"get":{"tags":["sign-in"],"summary":"Me","operationId":"me_api_auth_me_get","responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/UserOut"}}}}}}},"/api/users":{"post":{"tags":["sign-in"],"summary":"Create User","operationId":"create_user_api_users_post","requestBody":{"content":{"application/json":{"schema":{"$ref":"#/components/schemas/NewUser"}}},"required":true},"responses":{"201":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/UserOut"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches":{"get":{"tags":["batches"],"summary":"List Batches","operationId":"list_batches_api_batches_get","responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"items":{"$ref":"#/components/schemas/BatchOut"},"type":"array","title":"Response List Batches Api Batches Get"}}}}}},"post":{"tags":["batches"],"summary":"Upload","description":"Multipart form: `files` three times and `doc_types` three times, in the same order.","operationId":"upload_api_batches_post","responses":{"201":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/BatchOut"}}}}}}},"/api/batches/{batch_id}":{"get":{"tags":["batches"],"summary":"Get Batch","operationId":"get_batch_api_batches__batch_id__get","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}}],"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/BatchOut"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/documents/{document_id}/file":{"get":{"tags":["batches"],"summary":"Get File","operationId":"get_file_api_batches__batch_id__documents__document_id__file_get","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}},{"name":"document_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Document Id"}}],"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/fields":{"get":{"tags":["fields"],"summary":"Get Fields","operationId":"get_fields_api_batches__batch_id__fields_get","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}}],"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"type":"array","items":{"$ref":"#/components/schemas/FieldOut"},"title":"Response Get Fields Api Batches  Batch Id  Fields Get"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/documents/{document_id}/pages":{"get":{"tags":["fields"],"summary":"Get Pages","description":"One entry for each page: where the text that was read for a field is printed, as parts of the page.","operationId":"get_pages_api_batches__batch_id__documents__document_id__pages_get","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}},{"name":"document_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Document Id"}}],"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"type":"array","items":{"type":"object","additionalProperties":{"type":"array","items":{"type":"array","items":{"type":"number"}}}},"title":"Response Get Pages Api Batches  Batch Id  Documents  Document Id  Pages Get"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/documents/{document_id}/pages/{number}":{"get":{"tags":["fields"],"summary":"Get Page","description":"The page as a picture, so that it can stand beside the fields in every browser, also on a phone.","operationId":"get_page_api_batches__batch_id__documents__document_id__pages__number__get","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}},{"name":"document_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Document Id"}},{"name":"number","in":"path","required":true,"schema":{"type":"integer","title":"Number"}}],"responses":{"200":{"description":"Successful Response"},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/validation":{"get":{"tags":["validation"],"summary":"Get Validation","operationId":"get_validation_api_batches__batch_id__validation_get","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}}],"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/Readiness"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/fields/{field_id}":{"patch":{"tags":["review"],"summary":"Edit Field","operationId":"edit_field_api_batches__batch_id__fields__field_id__patch","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}},{"name":"field_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Field Id"}}],"requestBody":{"required":true,"content":{"application/json":{"schema":{"$ref":"#/components/schemas/Edit"}}}},"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/Changed"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/fields/{field_id}/confirm":{"post":{"tags":["review"],"summary":"Confirm Field","operationId":"confirm_field_api_batches__batch_id__fields__field_id__confirm_post","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}},{"name":"field_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Field Id"}}],"requestBody":{"required":true,"content":{"application/json":{"schema":{"$ref":"#/components/schemas/Seen"}}}},"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/Changed"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/approve":{"post":{"tags":["review"],"summary":"Approve","operationId":"approve_api_batches__batch_id__approve_post","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}}],"requestBody":{"required":true,"content":{"application/json":{"schema":{"$ref":"#/components/schemas/Seen"}}}},"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/ReviewOut"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/review":{"get":{"tags":["review"],"summary":"Get Review","description":"The latest approval, also when it was cancelled; null when there never was one.","operationId":"get_review_api_batches__batch_id__review_get","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}}],"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"anyOf":[{"$ref":"#/components/schemas/ReviewOut"},{"type":"null"}],"title":"Response Get Review Api Batches  Batch Id  Review Get"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/submission":{"get":{"tags":["submission"],"summary":"Get Submission","description":"The latest one; null when nothing was submitted yet. Older ones are in the history.","operationId":"get_submission_api_batches__batch_id__submission_get","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}}],"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"anyOf":[{"$ref":"#/components/schemas/SubmissionOut"},{"type":"null"}],"title":"Response Get Submission Api Batches  Batch Id  Submission Get"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/submission/retry":{"post":{"tags":["submission"],"summary":"Retry","operationId":"retry_api_batches__batch_id__submission_retry_post","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}}],"requestBody":{"required":true,"content":{"application/json":{"schema":{"$ref":"#/components/schemas/Again"}}}},"responses":{"204":{"description":"Successful Response"},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/history":{"get":{"tags":["history"],"summary":"Company History","description":"Everything that happened in the own company, the newest first.","operationId":"company_history_api_history_get","parameters":[{"name":"older_than","in":"query","required":false,"schema":{"anyOf":[{"type":"integer","minimum":0,"exclusiveMaximum":9223372036854775808},{"type":"null"}],"description":"only rows before this id, for the next page","title":"Older Than"},"description":"only rows before this id, for the next page"},{"name":"limit","in":"query","required":false,"schema":{"type":"integer","maximum":500,"minimum":1,"default":100,"title":"Limit"}}],"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"type":"array","items":{"$ref":"#/components/schemas/HistoryRow"},"title":"Response Company History Api History Get"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/batches/{batch_id}/history":{"get":{"tags":["history"],"summary":"Batch History","operationId":"batch_history_api_batches__batch_id__history_get","parameters":[{"name":"batch_id","in":"path","required":true,"schema":{"type":"string","format":"uuid","title":"Batch Id"}},{"name":"older_than","in":"query","required":false,"schema":{"anyOf":[{"type":"integer","minimum":0,"exclusiveMaximum":9223372036854775808},{"type":"null"}],"description":"only rows before this id, for the next page","title":"Older Than"},"description":"only rows before this id, for the next page"},{"name":"limit","in":"query","required":false,"schema":{"type":"integer","maximum":500,"minimum":1,"default":100,"title":"Limit"}}],"responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"type":"array","items":{"$ref":"#/components/schemas/HistoryRow"},"title":"Response Batch History Api Batches  Batch Id  History Get"}}}},"422":{"description":"Validation Error","content":{"application/json":{"schema":{"$ref":"#/components/schemas/HTTPValidationError"}}}}}}},"/api/system":{"get":{"summary":"System","operationId":"system_api_system_get","responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"$ref":"#/components/schemas/System"}}}}}}},"/health":{"get":{"summary":"Health","operationId":"health_health_get","responses":{"200":{"description":"Successful Response","content":{"application/json":{"schema":{"additionalProperties":{"type":"string"},"type":"object","title":"Response Health Health Get"}}}}}}}},"components":{"schemas":{"Again":{"properties":{"version":{"type":"integer","exclusiveMaximum":2147483648.0,"minimum":1.0,"title":"Version","description":"the version of the batch that the person had on screen"}},"type":"object","required":["version"],"title":"Again"},"BatchOut":{"properties":{"id":{"type":"string","format":"uuid","title":"Id"},"status":{"type":"string","title":"Status"},"version":{"type":"integer","title":"Version"},"created_at":{"type":"string","format":"date-time","title":"Created At"},"updated_at":{"type":"string","format":"date-time","title":"Updated At"},"documents":{"items":{"$ref":"#/components/schemas/DocumentOut"},"type":"array","title":"Documents"}},"type":"object","required":["id","status","version","created_at","updated_at","documents"],"title":"BatchOut"},"Changed":{"properties":{"version":{"type":"integer","title":"Version"},"status":{"type":"string","title":"Status"}},"type":"object","required":["version","status"],"title":"Changed"},"DocumentOut":{"properties":{"id":{"type":"string","format":"uuid","title":"Id"},"doc_type":{"type":"string","title":"Doc Type"},"filename":{"type":"string","title":"Filename"},"mime":{"type":"string","title":"Mime"},"size":{"type":"integer","title":"Size"},"warning":{"anyOf":[{"type":"string"},{"type":"null"}],"title":"Warning"}},"type":"object","required":["id","doc_type","filename","mime","size","warning"],"title":"DocumentOut"},"Edit":{"properties":{"version":{"type":"integer","exclusiveMaximum":2147483648.0,"minimum":1.0,"title":"Version","description":"the version of the batch that the person had on screen"},"value":{"anyOf":[{"type":"string"},{"items":{"type":"string"},"type":"array"},{"type":"null"}],"title":"Value"}},"type":"object","required":["version","value"],"title":"Edit"},"FieldOut":{"properties":{"id":{"type":"string","format":"uuid","title":"Id"},"document_id":{"type":"string","format":"uuid","title":"Document Id"},"doc_type":{"type":"string","title":"Doc Type"},"key":{"type":"string","title":"Key"},"value":{"anyOf":[{"type":"string"},{"items":{"type":"string"},"type":"array"},{"type":"null"}],"title":"Value"},"page":{"anyOf":[{"type":"integer"},{"type":"null"}],"title":"Page"},"status":{"type":"string","title":"Status"},"reason":{"anyOf":[{"type":"string"},{"type":"null"}],"title":"Reason"},"message":{"anyOf":[{"type":"string"},{"type":"null"}],"title":"Message"},"may_be_empty":{"type":"boolean","title":"May Be Empty"},"note":{"anyOf":[{"type":"string"},{"type":"null"}],"title":"Note"},"source":{"type":"string","title":"Source"},"raw":{"title":"Raw"},"updated_at":{"type":"string","format":"date-time","title":"Updated At"}},"type":"object","required":["id","document_id","doc_type","key","value","page","status","reason","message","may_be_empty","note","source","raw","updated_at"],"title":"FieldOut"},"FieldRef":{"properties":{"doc_type":{"type":"string","title":"Doc Type"},"key":{"type":"string","title":"Key"}},"type":"object","required":["doc_type","key"],"title":"FieldRef"},"Finding":{"properties":{"rule_id":{"type":"string","title":"Rule Id"},"severity":{"$ref":"#/components/schemas/Severity"},"fields":{"items":{"$ref":"#/components/schemas/FieldRef"},"type":"array","title":"Fields"},"message":{"type":"string","title":"Message"}},"type":"object","required":["rule_id","severity","fields","message"],"title":"Finding"},"HTTPValidationError":{"properties":{"detail":{"items":{"$ref":"#/components/schemas/ValidationError"},"type":"array","title":"Detail"}},"type":"object","title":"HTTPValidationError"},"HistoryRow":{"properties":{"id":{"type":"integer","title":"Id"},"at":{"type":"string","format":"date-time","title":"At"},"actor":{"type":"string","title":"Actor"},"action":{"type":"string","title":"Action"},"batch_id":{"anyOf":[{"type":"string","format":"uuid"},{"type":"null"}],"title":"Batch Id"},"before":{"title":"Before"},"after":{"title":"After"}},"type":"object","required":["id","at","actor","action","batch_id","before","after"],"title":"HistoryRow"},"NewUser":{"properties":{"email":{"type":"string","title":"Email"},"password":{"type":"string","title":"Password"},"role":{"type":"string","enum":["operator","admin"],"title":"Role","default":"operator"}},"additionalProperties":false,"type":"object","required":["email","password"],"title":"NewUser"},"Readiness":{"properties":{"status":{"type":"string","enum":["blocked","ready"],"title":"Status"},"open_fields":{"items":{"$ref":"#/components/schemas/FieldRef"},"type":"array","title":"Open Fields"},"findings":{"items":{"$ref":"#/components/schemas/Finding"},"type":"array","title":"Findings"}},"type":"object","required":["status","open_fields","findings"],"title":"Readiness"},"ReviewOut":{"properties":{"id":{"type":"string","format":"uuid","title":"Id"},"version":{"type":"integer","title":"Version"},"approved_by":{"type":"string","title":"Approved By"},"approved_at":{"type":"string","format":"date-time","title":"Approved At"},"data_sha256":{"type":"string","title":"Data Sha256"},"cancelled_at":{"anyOf":[{"type":"string","format":"date-time"},{"type":"null"}],"title":"Cancelled At"}},"type":"object","required":["id","version","approved_by","approved_at","data_sha256","cancelled_at"],"title":"ReviewOut"},"Seen":{"properties":{"version":{"type":"integer","exclusiveMaximum":2147483648.0,"minimum":1.0,"title":"Version","description":"the version of the batch that the person had on screen"}},"type":"object","required":["version"],"title":"Seen"},"Severity":{"type":"string","enum":["ERROR","WARNING","NOT_CHECKED"],"title":"Severity"},"SignIn":{"properties":{"email":{"type":"string","maxLength":254,"pattern":"^[^\\x00]*$","title":"Email"},"password":{"type":"string","maxLength":200,"title":"Password"}},"type":"object","required":["email","password"],"title":"SignIn"},"SubmissionOut":{"properties":{"aju":{"type":"string","title":"Aju"},"status":{"type":"string","title":"Status"},"version":{"type":"integer","title":"Version"},"reason":{"anyOf":[{"type":"string"},{"type":"null"}],"title":"Reason"},"reference":{"anyOf":[{"type":"string"},{"type":"null"}],"title":"Reference"},"created_at":{"type":"string","format":"date-time","title":"Created At"},"updated_at":{"type":"string","format":"date-time","title":"Updated At"}},"type":"object","required":["aju","status","version","reason","reference","created_at","updated_at"],"title":"SubmissionOut"},"System":{"properties":{"provider":{"type":"string","title":"Provider"},"private":{"type":"boolean","title":"Private"},"simulator":{"type":"boolean","const":true,"title":"Simulator","default":true}},"type":"object","required":["provider","private"],"title":"System"},"UserOut":{"properties":{"email":{"type":"string","title":"Email"},"role":{"type":"string","title":"Role"}},"type":"object","required":["email","role"],"title":"UserOut"},"ValidationError":{"properties":{"loc":{"items":{"anyOf":[{"type":"string"},{"type":"integer"}]},"type":"array","title":"Location"},"msg":{"type":"string","title":"Message"},"type":{"type":"string","title":"Error Type"},"input":{"title":"Input"},"ctx":{"type":"object","title":"Context"}},"type":"object","required":["loc","msg","type"],"title":"ValidationError"}}}}
```

## Lampiran G. Semua berkas yang berubah terhadap `main`

A = dibuat, M = diubah, D = dihapus.

```text
A	.claude/skills/customs-trade-compliance/SKILL.md
A	.claude/skills/database-migrations/SKILL.md
A	.claude/skills/database-migrations/examples/postgres-add-column.sql
A	.claude/skills/database-migrations/examples/postgres-column-rename.sql
A	.claude/skills/deployment-patterns/SKILL.md
A	.claude/skills/docker-patterns/SKILL.md
A	.claude/skills/e2e-testing/SKILL.md
A	.claude/skills/eval-harness/SKILL.md
A	.claude/skills/fastapi-patterns/SKILL.md
A	.claude/skills/mle-workflow/SKILL.md
A	.claude/skills/nextjs-turbopack/SKILL.md
A	.claude/skills/postgres-patterns/SKILL.md
A	.claude/skills/python-testing/SKILL.md
A	.claude/skills/security-review/SKILL.md
A	.claude/skills/security-review/cloud-infrastructure-security.md
M	.dockerignore
M	.env.example
D	.github/workflows/build-and-push.yml
M	.github/workflows/ci.yml
D	.github/workflows/deploy-hf.yml
D	.github/workflows/deploy-production.yml
D	.github/workflows/deploy-staging.yml
D	.github/workflows/e2e.yml
D	.github/workflows/integration.yml
M	.gitignore
M	CLAUDE.md
A	Dockerfile.vercel
A	PROMPTS-per-sesi.md
M	README.md
D	README_FIXES.md
M	TASKS.md
M	apps/api/Dockerfile
D	apps/api/LOCAL_SERVICES.md
M	apps/api/pyproject.toml
D	apps/api/pytest.ini
D	apps/api/src/ai/graph.py
D	apps/api/src/ai/mock_llm.py
D	apps/api/src/ai/nodes/extract.py
D	apps/api/src/ai/nodes/fallback_ocr.py
D	apps/api/src/ai/nodes/human_review.py
D	apps/api/src/ai/nodes/preprocess.py
D	apps/api/src/ai/nodes/risk.py
D	apps/api/src/ai/nodes/validate.py
D	apps/api/src/ai/state.py
D	apps/api/src/auth/__init__.py
D	apps/api/src/auth/dependencies.py
D	apps/api/src/auth/keycloak.py
M	apps/api/src/config.py
A	apps/api/src/db.py
D	apps/api/src/dependencies.py
M	apps/api/src/main.py
A	apps/api/src/migrate.py
A	apps/api/src/modules/__init__.py
A	apps/api/src/modules/audit/__init__.py
A	apps/api/src/modules/audit/routes.py
A	apps/api/src/modules/audit/service.py
A	apps/api/src/modules/audit/verify.py
A	apps/api/src/modules/auth/__init__.py
A	apps/api/src/modules/auth/create_user.py
A	apps/api/src/modules/auth/routes.py
A	apps/api/src/modules/auth/service.py
A	apps/api/src/modules/declaration/__init__.py
A	apps/api/src/modules/declaration/client.py
A	apps/api/src/modules/declaration/payload.py
A	apps/api/src/modules/declaration/routes.py
A	apps/api/src/modules/declaration/service.py
A	apps/api/src/modules/extraction/__init__.py
A	apps/api/src/modules/extraction/checks.py
A	apps/api/src/modules/extraction/graph.py
A	apps/api/src/modules/extraction/numbers.py
A	apps/api/src/modules/extraction/pages.py
A	apps/api/src/modules/extraction/providers/__init__.py
A	apps/api/src/modules/extraction/providers/base.py
A	apps/api/src/modules/extraction/providers/gemini.py
A	apps/api/src/modules/extraction/providers/ollama.py
A	apps/api/src/modules/extraction/providers/olmocr.py
A	apps/api/src/modules/extraction/providers/stub.py
A	apps/api/src/modules/extraction/providers/stub_answers.json
A	apps/api/src/modules/extraction/reasons.py
A	apps/api/src/modules/extraction/routes.py
A	apps/api/src/modules/extraction/schema.py
A	apps/api/src/modules/extraction/service.py
A	apps/api/src/modules/extraction/try_local.py
A	apps/api/src/modules/intake/__init__.py
A	apps/api/src/modules/intake/quality.py
A	apps/api/src/modules/intake/routes.py
A	apps/api/src/modules/intake/service.py
A	apps/api/src/modules/intake/storage.py
A	apps/api/src/modules/jobs.py
A	apps/api/src/modules/review/__init__.py
A	apps/api/src/modules/review/routes.py
A	apps/api/src/modules/review/service.py
A	apps/api/src/modules/validation/__init__.py
A	apps/api/src/modules/validation/routes.py
A	apps/api/src/modules/validation/rules.py
A	apps/api/src/modules/validation/service.py
A	apps/api/src/private_mode.py
D	apps/api/src/routers/admin.py
D	apps/api/src/routers/batches.py
D	apps/api/src/routers/blockchain.py
D	apps/api/src/routers/hs_recommend.py
D	apps/api/src/routers/vessel.py
D	apps/api/src/scripts/backfill_batch_risk.py
D	apps/api/src/scripts/recompute_field_confidences.py
D	apps/api/src/scripts/revalidate_batch.py
D	apps/api/src/services/azure_quota_svc.py
D	apps/api/src/services/blockchain_svc.py
D	apps/api/src/services/ceisa_auth.py
D	apps/api/src/services/ceisa_client.py
D	apps/api/src/services/ceisa_svc.py
D	apps/api/src/services/hs_svc.py
D	apps/api/src/services/ingest_svc.py
D	apps/api/src/services/insw_check_svc.py
D	apps/api/src/services/notification_svc.py
D	apps/api/src/services/ocr_conflict_svc.py
D	apps/api/src/services/ocr_engine_svc.py
D	apps/api/src/services/predictor_svc.py
D	apps/api/src/services/validation_rules_svc.py
D	apps/api/src/tasks/batch_tasks.py
D	apps/api/src/tasks/ceisa_poll_tasks.py
D	apps/api/src/tasks/celery_app.py
D	apps/api/src/tasks/learning_tasks.py
D	apps/api/src/tasks/ocr_tasks.py
D	apps/api/src/tasks/submit_tasks.py
D	apps/api/src/utils/telemetry.py
A	apps/api/src/worker.py
D	apps/api/tests/README.md
A	apps/api/tests/audit/__init__.py
A	apps/api/tests/audit/test_history.py
A	apps/api/tests/audit/test_protection.py
A	apps/api/tests/audit/test_record.py
A	apps/api/tests/auth/__init__.py
A	apps/api/tests/auth/test_sign_in.py
A	apps/api/tests/cases.py
M	apps/api/tests/conftest.py
A	apps/api/tests/declaration/__init__.py
A	apps/api/tests/declaration/test_payload.py
A	apps/api/tests/declaration/test_submission.py
A	apps/api/tests/extraction/__init__.py
A	apps/api/tests/extraction/conftest.py
A	apps/api/tests/extraction/dev_set.py
A	apps/api/tests/extraction/fake_server.py
A	apps/api/tests/extraction/private_flow.py
A	apps/api/tests/extraction/test_checks.py
A	apps/api/tests/extraction/test_flow.py
A	apps/api/tests/extraction/test_numbers.py
A	apps/api/tests/extraction/test_page_view.py
A	apps/api/tests/extraction/test_pages.py
A	apps/api/tests/extraction/test_private_mode.py
A	apps/api/tests/extraction/test_providers.py
A	apps/api/tests/extraction/test_schema.py
D	apps/api/tests/generate_synthetic_eval.py
A	apps/api/tests/intake/test_quality.py
A	apps/api/tests/intake/test_upload.py
D	apps/api/tests/integration/test_e2e_flow.py
D	apps/api/tests/integration/test_keycloak_auth_flow.py
D	apps/api/tests/integration/test_keycloak_jwks.py
D	apps/api/tests/integration/test_minio_storage_service.py
D	apps/api/tests/integration/test_service_connectivity.py
A	apps/api/tests/review/__init__.py
A	apps/api/tests/review/test_restart.py
A	apps/api/tests/review/test_review.py
D	apps/api/tests/test_ai_nodes_extract.py
D	apps/api/tests/test_ai_nodes_risk.py
A	apps/api/tests/test_attack.py
A	apps/api/tests/test_attack2.py
D	apps/api/tests/test_config.py
A	apps/api/tests/test_demo.py
D	apps/api/tests/test_dependencies.py
A	apps/api/tests/test_jobs.py
A	apps/api/tests/test_main.py
A	apps/api/tests/test_migrate.py
D	apps/api/tests/test_ocr_conflict_svc.py
D	apps/api/tests/test_ocr_engine_svc.py
D	apps/api/tests/test_routers_batches.py
D	apps/api/tests/test_routers_blockchain.py
D	apps/api/tests/test_storage_service.py
D	apps/api/tests/test_validation_rules_svc.py
A	apps/api/tests/test_worker.py
A	apps/api/tests/validation/__init__.py
A	apps/api/tests/validation/test_routes.py
A	apps/api/tests/validation/test_rules.py
M	apps/api/uv.lock
D	apps/mineru-svc/Dockerfile
D	apps/mineru-svc/serve.py
D	apps/olm-inference/Dockerfile
D	apps/olm-inference/download_adapter.py
D	apps/olm-inference/requirements.txt
D	apps/olm-inference/serve.py
D	apps/paddleocr-svc/Dockerfile
D	apps/paddleocr-svc/serve.py
M	apps/simulator/Dockerfile
M	apps/simulator/main.py
D	apps/surya-svc/Dockerfile
D	apps/surya-svc/serve.py
M	apps/web/Dockerfile
A	apps/web/e2e/happy-path.spec.ts
A	apps/web/e2e/helpers.ts
A	apps/web/e2e/rejected.spec.ts
A	apps/web/e2e/review.spec.ts
A	apps/web/e2e/stack.ts
D	apps/web/next-env.d.ts
M	apps/web/next.config.ts
M	apps/web/package.json
M	apps/web/playwright.config.ts
D	apps/web/public/container_flow_hero.png
D	apps/web/src/app/(dashboard)/analytics/page.tsx
M	apps/web/src/app/(dashboard)/audit/page.tsx
M	apps/web/src/app/(dashboard)/batches/[id]/page.tsx
A	apps/web/src/app/(dashboard)/batches/[id]/review/page.tsx
M	apps/web/src/app/(dashboard)/batches/page.tsx
D	apps/web/src/app/(dashboard)/dashboard/page.tsx
M	apps/web/src/app/(dashboard)/layout.tsx
D	apps/web/src/app/(dashboard)/settings/page.tsx
D	apps/web/src/app/(dashboard)/simulator/page.tsx
M	apps/web/src/app/(dashboard)/upload/page.tsx
A	apps/web/src/app/(dashboard)/users/page.tsx
D	apps/web/src/app/api/auth/[...nextauth]/route.ts
A	apps/web/src/app/error.tsx
M	apps/web/src/app/globals.css
A	apps/web/src/app/icon.svg
M	apps/web/src/app/layout.tsx
A	apps/web/src/app/not-found.tsx
M	apps/web/src/app/page.tsx
D	apps/web/src/app/review/[batchId]/page.tsx
A	apps/web/src/app/sign-in/page.tsx
A	apps/web/src/components/approval-note.tsx
D	apps/web/src/components/crs-gauge.tsx
A	apps/web/src/components/field-editor.tsx
A	apps/web/src/components/header.tsx
A	apps/web/src/components/history-list.tsx
A	apps/web/src/components/message.tsx
A	apps/web/src/components/new-user-form.tsx
A	apps/web/src/components/paper.tsx
D	apps/web/src/components/providers.tsx
D	apps/web/src/components/review/CRSWidget.tsx
D	apps/web/src/components/review/OperatorOverrideForm.tsx
D	apps/web/src/components/review/ValidationIssuesPanel.tsx
D	apps/web/src/components/sidebar.tsx
A	apps/web/src/components/status.tsx
D	apps/web/src/hooks/useAgentStream.ts
D	apps/web/src/hooks/useBatchRealtime.ts
A	apps/web/src/lib/api-url.ts
A	apps/web/src/lib/api.ts
D	apps/web/src/lib/auth.ts
A	apps/web/src/lib/session.ts
D	apps/web/src/lib/supabase.ts
D	apps/web/src/lib/utils.ts
A	apps/web/src/proxy.ts
M	apps/web/tailwind.config.ts
D	apps/web/tsconfig.tsbuildinfo
A	compose.prod.yaml
D	contracts/DocumentRegistry.sol
A	demo.py
D	docker-compose.integration.yml
M	docker-compose.yml
A	docs/AUDIT.md
M	docs/Cloud_Deployment_Guide.md
A	docs/DECISIONS.md
D	docs/DESIGN.md
M	docs/E2E_Runbook.md
M	docs/Executive_Summary.md
A	docs/HUMAN.md
A	docs/INTERVIEW.md
A	docs/PRD-v6.md
A	docs/PROGRESS.md
M	docs/TRAINING_STRATEGY.md
M	docs/TradeFlow_PRD_v5.2.md
M	docs/TradeFlow_SDD_v5.2.md
M	docs/TradeFlow_SRS_v5.2.md
A	docs/evidence/accepted-1440.jpg
A	docs/evidence/accepted-390.jpg
A	docs/evidence/add-user-1440.jpg
A	docs/evidence/add-user-390.jpg
A	docs/evidence/declarations-1440.jpg
A	docs/evidence/declarations-390.jpg
A	docs/evidence/history-1440.jpg
A	docs/evidence/history-390.jpg
A	docs/evidence/memory-without-docker.md
A	docs/evidence/rejected-1440.jpg
A	docs/evidence/rejected-390.jpg
A	docs/evidence/result-not-known-1440.jpg
A	docs/evidence/result-not-known-390.jpg
A	docs/evidence/review-blocked-1440.jpg
A	docs/evidence/review-blocked-390.jpg
A	docs/evidence/review-nothing-read-1440.jpg
A	docs/evidence/review-nothing-read-390.jpg
A	docs/evidence/review-ready-1440.jpg
A	docs/evidence/review-ready-390.jpg
A	docs/evidence/review-refused-value-1440.jpg
A	docs/evidence/review-refused-value-390.jpg
A	docs/evidence/screen-numbers.md
A	docs/evidence/sign-in-1440.jpg
A	docs/evidence/sign-in-390.jpg
A	docs/evidence/upload-1440.jpg
A	docs/evidence/upload-390.jpg
A	docs/model-card-olm-ocr-cipl-v2.md
A	docs/superpowers/plans/2026-12-23-tradeflow-v6.md
A	eval/results/2026-12-25-2945713-saved.json
A	eval/run.py
D	eval/run_eval.py
A	eval/score.py
D	eval/test_ocr_accuracy.py
A	eval/tests/test_score.py
A	finetune/EXPERIMENTS.md
A	finetune/HASIL-CEK-V1.md
A	finetune/HASIL-V2.md
A	finetune/PANDUAN-FINETUNE.md
A	finetune/build_colab.py
A	finetune/build_handwritten.py
A	finetune/build_notebook.py
A	finetune/handwritten/BL_Fill_Guide.pdf
A	finetune/handwritten/BOL-NON_CORRECT-000.jpg
A	finetune/handwritten/INVOICE-CORRECT-000.jpg
A	finetune/handwritten/INVOICE-NON_CORRECT-000.jpg
A	finetune/handwritten/Invoice_BLANK_FORM.pdf
A	finetune/handwritten/Invoice_Fill_Guide.pdf
A	finetune/handwritten/PL-CORRECT-000.jpg
A	finetune/handwritten/PL-NON_CORRECT-000.jpg
A	finetune/handwritten/PL_Fill_Guide.pdf
A	finetune/handwritten/labels.jsonl
A	finetune/make_data.py
A	finetune/make_smoke.py
A	finetune/predict.py
A	finetune/requirements.txt
A	finetune/results/base-dev.jsonl
A	finetune/results/base-smoke.jsonl
A	finetune/results/v2-dev.jsonl
A	finetune/results/v2-smoke.jsonl
A	finetune/schema.py
A	finetune/score.py
A	finetune/test_kit.py
A	finetune/tradeflow-olmocr-v2-colab.ipynb
A	finetune/tradeflow-olmocr-v2.ipynb
A	finetune/train.py
A	finetune/uji-tulis-tangan-colab.ipynb
A	finetune/uji-tulis-tangan-kaggle.ipynb
A	finetune/uji-tulis-tangan-pro.ipynb
D	frontend-error.html
D	frontend-error.txt
D	hf-space
D	infra/nginx/supabase-proxy.conf
D	infra/prometheus/prometheus.yml
D	llamacpp.zip
M	package.json
D	packages/agents/src/graph.py
D	packages/agents/src/nodes/blockchain_agent.py
D	packages/agents/src/nodes/hs_code_agent.py
D	packages/agents/src/nodes/ingest.py
D	packages/agents/src/nodes/multi_ocr_agent.py
D	packages/agents/src/nodes/preprocess.py
D	packages/agents/src/nodes/reconciliation_agent.py
D	packages/agents/src/nodes/review_ready.py
D	packages/agents/src/nodes/risk_agent.py
D	packages/agents/src/nodes/status_poller.py
D	packages/agents/src/nodes/submission_agent.py
D	packages/agents/src/nodes/validation_agent.py
D	packages/agents/src/nodes/vessel_validation_agent.py
D	packages/agents/src/state.py
D	packages/agents/src/utils/pib_builder.py
D	packages/agents/src/validators/field_normalizers.py
D	packages/agents/src/validators/field_validators.py
D	packages/agents/src/validators/rule_engine.py
D	packages/blockchain/contracts/TradeFlowAudit.sol
D	packages/db/carrier_profiles.json
D	packages/db/migrations/20260501_001_init_schema.sql
D	packages/db/migrations/20260522_004_add_maritime_tables.sql
D	packages/db/migrations/20260529_005_add_agent_outputs.sql
A	packages/db/migrations/20261224_006_v6_core.sql
A	packages/db/migrations/20261225_007_field_note.sql
A	packages/db/migrations/20261226_008_submission.sql
A	packages/db/migrations/20261227_009_app_role.sql
A	packages/db/migrations/20261228_010_history_id.sql
A	packages/db/migrations/20261229_011_history_order.sql
A	packages/db/migrations/20261230_012_scan_warning.sql
D	packages/db/seeds/seed_maritime.py
M	packages/db/validation_rules.json
D	paddle.log
M	pnpm-lock.yaml
A	scripts/backup.sh
D	scripts/integration-down.ps1
D	scripts/integration-up.ps1
D	scripts/kaggle_olm_inference.ipynb
D	scripts/keycloak/provision_e2e.py
A	scripts/local_db.py
A	scripts/online_demo.sh
D	scripts/smoke_test.ps1
D	scripts/smoke_test.sh
D	scripts/test_multi_agent.py
A	scripts/try_demo.py
D	tools/kaggle/nb0_real_doc_augmentation.ipynb
D	tools/kaggle/nb1_synthetic_generator.ipynb
D	tools/kaggle/nb2_chromadb_index.ipynb
D	tools/kaggle/nb3_olm_finetune.ipynb
D	tools/kaggle/nb4_eval.ipynb
D	tools/kaggle/nb5_xgboost.ipynb
D	turbo.json
D	update_model_id.py
D	verify-fixes.sh
```
