# Yang hanya bisa kamu kerjakan

Urutan: yang paling cepat dulu. Diisi sambil jalan.

## Coba Docker sekali (opsional, sekitar 10 menit)
`docker-compose.yml` sudah lolos cek format, tetapi belum pernah dijalankan karena Docker mati.
1. Buka Docker Desktop, tunggu sampai siap.
2. Salin `.env.example` menjadi `.env`, lalu ganti `POSTGRES_PASSWORD` (huruf dan angka saja).
3. Di folder repo jalankan `docker compose up -d --build`, lalu `docker compose ps`. `db` dan `api` harus `healthy`.
4. Selesai: `docker compose down`.
