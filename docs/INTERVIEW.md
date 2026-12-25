# Persiapan wawancara: TradeFlow

Baca ini sambil membuka kodenya. Jangan hafalkan. Kalau ada bagian yang belum bisa kamu jelaskan sendiri, buka file yang disebut di situ.

## Ringkasnya, dalam 30 detik

"TradeFlow membaca tiga dokumen impor: bill of lading, packing list, dan invoice. Model AI mengusulkan isinya, kode biasa memeriksa tiap nilai, lalu orang membetulkan dan menyetujui. Baru setelah itu deklarasi dikirim ke simulator CEISA. Ada mode privat: model jalan di komputer sendiri dan program menolak semua koneksi keluar. Saya juga melatih olmOCR dengan QLoRA dan mengukurnya apa adanya, termasuk bagian yang tidak membaik."

## Cara kerja agent

Alurnya ada di `apps/api/src/modules/extraction/graph.py`, memakai LangGraph:

1. **extract**: model membaca tiap halaman dan menjawab JSON. Jawaban mentahnya disimpan.
2. **check**: kode biasa memeriksa bentuk nilai, mencocokkannya dengan teks yang tercetak, dan menandai yang meragukan. Lihat `checks.py`.
3. **Berhenti.** Orang mengisi, membetulkan, dan menyetujui.
4. **submit**: mengirim data yang disetujui, lalu menanyakan hasilnya.

Pekerjaan latar belakang disimpan sebagai baris di tabel `jobs` PostgreSQL. Worker mengambilnya dengan `FOR UPDATE SKIP LOCKED`, jadi dua worker tidak mengambil baris yang sama. Tiap pekerjaan punya batas waktu pinjam. Kalau worker mati, pekerjaan itu diambil lagi.

LangGraph hanya mengingat **sampai di mana** alurnya. Data dan keputusan ada di tabel. Jadi walaupun posisi di graph salah, tidak ada yang bisa terkirim tanpa persetujuan.

**Sebelum model:** scan dan foto diukur dulu di `intake/quality.py`: jumlah piksel, cahaya, kontras, ketajaman, bayangan. Yang tidak terbaca ditolak dengan saran foto ulang. Yang meragukan jalan terus dengan peringatan. Batasnya dari 15 halaman contoh yang dirusak bertahap, belum dari foto HP asli. Katakan itu terus terang.

**Kenapa foto jelek tidak dilempar ke OCR lain?** Detail yang tidak tertangkap kamera tidak bisa dibaca model mana pun. Dua model yang menebak sama justru terlihat seperti bukti.

**Jujur soal kata "agent":** alurnya tetap. Model tidak memilih alat atau langkahnya sendiri. Ini disengaja, karena untuk bea cukai alur yang bisa ditebak lebih aman.

## Kenapa berhenti menunggu orang

- Model bisa salah dengan yakin. Contoh nyata dari v2: jumlah kemasan 480 CARTONS dijawab 12,050 SET.
- Deklarasi yang salah punya akibat hukum, jadi harus ada orang yang bertanggung jawab.
- Yang disetujui adalah **satu versi data**. Diubah sedikit saja, persetujuannya batal. SHA-256 datanya disimpan dan dicek lagi sebelum dikirim.
- Kalau dua orang mengedit bersamaan, yang memegang versi lama ditolak (HTTP 409).
- Semua nilai dari scan, foto, atau tulisan tangan selalu ke orang, seyakin apa pun modelnya.

## Bukti mode privat

`EXTRACTION_PROVIDER=ollama` punya tiga lapis:

1. **Saat mulai** (`config.py`): program menolak jalan kalau alamat database, Ollama, atau simulator ada di luar komputer ini, atau kalau pelacakan LangSmith menyala.
2. **Saat jalan** (`private_mode.py`): penjaga di dalam proses menolak semua koneksi dan pencarian nama ke luar, termasuk dari library dan thread lain.
3. **Sebelum dokumen dikirim** (`ollama.py`): model Ollama yang sebenarnya jalan di cloud ditolak.

Buktinya di `apps/api/tests/extraction/test_private_mode.py`. Tes menjalankan alur lengkap, dari unggah sampai diterima, dan mencatat semua alamat yang dihubungi: hanya komputer ini. Tes lain memasang provider yang sengaja bocor, dan kebocorannya ditolak.

**Yang belum terbukti:** tes memakai Ollama tiruan. Model lokal asli belum pernah membaca dokumen di proyek ini, karena Ollama belum terpasang. Kalau kamu sudah menjalankannya (langkahnya di `docs/HUMAN.md`), ganti kalimat ini dengan hasil dan waktunya. Penjaga juga tidak bisa melihat apa yang dilakukan program Ollama sendiri.

## Cara v2 dilatih dan diukur

- **Dasar:** `allenai/olmOCR-2-7B-1025`. **Cara:** QLoRA. Model dasar dipadatkan ke 4-bit dan dibekukan, lalu hanya adapter kecil yang dilatih (rank 16, alpha 32).
- **Data:** 400 dokumen fiktif buatan program, dengan label yang pasti benar. 75 langkah di satu GPU T4.
- **Ukuran:** kolom yang persis sama setelah dirapikan. Jawaban sebagian tidak dapat nilai. Nilai karangan dihitung terpisah.

| | Dokumen | Model dasar | v2 |
|---|---|---|---|
| Ketikan (DEV) | 60 | 567/660 | **642/660** |
| Nilai karangan (DEV) | 60 | 21 | 1 |
| Ketikan, dari program lain | 6 | 60/66 | 61/66 |
| Tulisan tangan | 5 | 44/55 | 43/55 |

Katakan sendiri sebelum ditanya:
- v2 **tidak membantu** untuk tulisan tangan.
- Semua dokumennya fiktif.
- 24 dari 60 dokumen DEV ikut dipakai memilih checkpoint, jadi angkanya bisa sedikit terlalu bagus.
- Tes akhir dengan 20 dokumen berlabel belum dilakukan. Baru ada 5.

## Tiga bug tersulit

**1. Nilai dari scan dianggap aman.**
Packing list punya halaman 1 ketikan dan halaman 2 hasil scan. Model membaca "480 CTNS" dari scan, tetapi angka yang sama kebetulan tercetak di halaman 1. Pemeriksa menemukan teksnya di halaman 1 lalu memberi status aman. Penyebabnya: pemeriksa tidak tahu halaman mana yang dibaca model. Sekarang nomor halaman ikut dibawa, dan nilai dari halaman gambar selalu ke orang. Tes lama justru membenarkan perilaku yang salah. Bug ini ketemu oleh peninjau terpisah, bukan oleh tes.

**2. Mati tepat setelah mengirim.**
Kalau program mati setelah deklarasi terkirim tetapi sebelum jawabannya disimpan, mengirim ulang bisa membuat dua deklarasi. Solusinya: nomor pengajuan (AJU) dibuat sendiri dan disimpan **sebelum** mengirim, lalu nomor yang sama dipakai lagi. Statusnya langsung ditulis "belum pasti" sebelum mengirim, bukan sesudahnya. Tesnya mematikan worker di sepuluh titik berbeda, dan hasilnya selalu satu deklarasi.

**3. Penjaga mode privat bisa dilewati di Windows.**
Penjaga memakai *audit hook* Python, yang dipanggil tiap ada koneksi. Tetapi di Windows, `asyncio` membuka koneksi lewat kode bawaannya sendiri yang tidak memanggil hook itu. Selain itu, `connect(("contoh.com", 443))` sudah bertanya ke DNS sebelum hook dipanggil, dan pertanyaan itu saja sudah membocorkan nama. Keduanya sekarang ditutup terpisah dan punya tes.

## 15 pertanyaan yang mungkin muncul

**1. Kenapa tidak otomatis penuh saja?**
Karena model bisa salah dengan yakin, dan deklarasi yang salah ada akibat hukumnya. Yang saya hemat adalah mengetik, bukan tanggung jawab.

**2. Bagaimana kamu tahu model salah kalau dia yakin?**
Saya tidak memakai rasa yakin model. Kode mengecek bentuk nilai, apakah nilainya benar-benar tercetak, label di sebelahnya, dan apakah tiga dokumen cocok. Di 60 dokumen DEV, semua 18 kesalahan v2 tertangkap. Tetapi 22 nilai yang benar juga ikut ditandai, dan halamannya bersih, jadi hasil itu belum berlaku untuk scan.

**3. Apakah ini tersambung ke bea cukai?**
Tidak. CEISA di sini simulator. Nama kolomnya pun dari simulator itu, bukan dari dokumen resmi.

**4. Kenapa fine-tuning, bukan memperbaiki perintah saja?**
Modelnya mengarang nilai untuk kolom kosong: 21 kali di 60 dokumen. Setelah dilatih tinggal 1. Tetapi saya tidak membandingkannya dengan perintah yang diperbaiki, jadi saya tidak bisa bilang fine-tuning satu-satunya cara.

**5. Apa itu LoRA dan QLoRA?**
LoRA membekukan model dan melatih matriks kecil tambahan. QLoRA sama, tetapi model yang beku disimpan dalam 4-bit supaya muat di GPU kecil.

**6. Apakah 97,3% itu overfitting?**
Tata letak, istilah, dan nama perusahaan DEV tidak ada di data latihan. Tetapi pembuatnya program yang sama, jadi itu bukan bukti untuk dokumen asli. Di 6 dokumen dari program lain, naiknya hanya satu kolom.

**7. Kenapa v2 tidak membantu tulisan tangan?**
Data latihannya tidak berisi tulisan tangan. Hasilnya 43 lawan 44 dari 55. Selisih sekecil itu tidak berarti, tetapi jelas tidak membantu. Karena itu semua tulisan tangan diperiksa orang.

**8. Apa yang salah di v1?**
Salah satunya, yang dilatih hampir semuanya gambar dan perintah, bukan jawaban. Pada satu contoh yang dicek, hanya sekitar 4% token berisi jawaban. Hasilnya lebih buruk dari model dasar, 39 lawan 47 dari 54 kolom di 6 dokumen. Skor lama 90,59% juga tidak sah, karena notebook-nya mengubah label sebelum menilai. Saya buang angka itu dan mengulang.

**9. Kenapa satu aplikasi, bukan microservices?**
Satu pengembang dan sedikit pekerjaan per menit. Dengan satu database, "simpan persetujuan, antrekan pengiriman, tulis riwayat" terjadi dalam satu transaksi. Versi lama punya banyak service, dan banyak bug-nya ada di batas antar-service.

**10. Kenapa antrean di PostgreSQL, bukan Redis atau Kafka?**
Bebannya kecil, dan antreannya bisa ikut transaksi yang sama. Kalau nanti ribuan pekerjaan per detik, saya akan meninjau ulang.

**11. Bagaimana mencegah kirim dua kali?**
Satu persetujuan hanya punya satu nomor AJU, dijaga batas UNIQUE di database. Kirim ulang memakai nomor yang sama, dan penerima mengembalikan catatan yang sudah ada. Ini bergantung pada penerima yang mengenali nomor itu. Simulator melakukannya, tetapi sistem asli belum saya uji.

**12. Apakah riwayatnya benar-benar tidak bisa diubah?**
Tidak mutlak. Tiap baris menyimpan hash baris sebelumnya, jadi perubahan di tengah ketahuan. Aplikasi hanya boleh menambah baris. Tetapi pemilik database bisa membangun ulang semuanya, dan baris terakhir bisa dihapus. Karena itu hash terakhir perlu dicatat di tempat lain.

**13. Bagaimana kalau dokumennya berisi perintah untuk model (prompt injection)?**
Model tidak punya alat dan tidak bisa mengirim apa pun. Hasil terburuknya nilai yang salah, dan itu masih melewati pemeriksaan kode dan orang. Nilai palsu yang memang tercetak rapi tetap bisa lolos pemeriksaan kode, jadi orang tetap perlu melihat.

**14. Seberapa banyak kamu pakai AI untuk membuat ini?**
Banyak. Claude Code menulis sebagian besar kode v6. Saya yang menentukan kebutuhan, aturan yang tidak boleh dilanggar, dan apa yang dibuang, lalu menjalankan training dan mengecek label. (Sesuaikan dengan kenyataan, dan hanya klaim yang bisa kamu jelaskan.)

**15. Apa yang kamu kerjakan berikutnya?**
Melabeli 15 dokumen lagi untuk tes akhir, menjalankan model lokal asli dan mencatat waktunya, lalu mencoba batas kualitas foto dengan foto HP asli. Untuk v3: menambah nomor pengecoh di data latihan, karena 8 dari 18 kesalahan v2 adalah salah mengambil nomor.

## Jangan bilang

- "Sudah dipakai" atau "siap CEISA". Belum pernah.
- "Akurasi 97%" tanpa menyebut 60 dokumen fiktif.
- "Multi-agent", "blockchain", atau "prediksi penolakan". Itu dari versi lama dan sudah dibuang.
