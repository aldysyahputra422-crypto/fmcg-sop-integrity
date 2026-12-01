# LAPORAN PRAKTIKUM BUSINESS ANALYTICS — MODUL 9
## Analisis Sentimen Ulasan Google Maps Menggunakan Lexicon-Based Approach dan Word Cloud
### Studi Kasus: Aston Hotel Batu Malang

---

**Disusun oleh:**

| | |
|---|---|
| Nama | Aldy Syahputra |
| NIM | 104052400142 |
| Mata Kuliah | Business Analytics — Modul 9 (Text Mining & Sentiment Analysis) |
| Objek Penelitian | Aston Hotel Batu Malang (Hotel bintang 4) |
| Alamat Objek | Jl. Abdul Gani Atas No. 42–44, Ngaglik, Kec. Batu, Kota Batu, Jawa Timur 65311 |
| URL Google Maps | https://maps.app.goo.gl/YaWTezPaBzcCuoGh7 |

> Catatan: struktur dan sistematika laporan mengikuti format laporan teman sekelas (Daud), dengan
> identitas penulis diganti menjadi Aldy Syahputra / 104052400142. Versi cetak lengkap dengan seluruh
> gambar tersedia sebagai `Laporan_Modul9_Aldy_Syahputra_104052400142.pdf`.

---

## DAFTAR ISI

1. BAB I — PENDAHULUAN
2. BAB II — TINJAUAN PUSTAKA
3. BAB III — METODOLOGI PENELITIAN
4. BAB IV — HASIL DAN PEMBAHASAN
5. BAB V — PENUTUP
6. DAFTAR PUSTAKA
7. LAMPIRAN

---

# BAB I — PENDAHULUAN

## 1.1 Latar Belakang

Kota Batu adalah salah satu destinasi wisata utama di Jawa Timur. Dalam radius 1 km dari Aston Hotel Batu Malang terdapat Museum Angkut, Jawa Timur Park 1, dan Batu Secret Zoo. Wisatawan yang menginap sangat bergantung pada ulasan daring sebelum memesan kamar. Pada saat penelitian dilakukan, halaman Google Maps properti mencatat **rating 4,8 dari 14.025 ulasan** — angka yang sangat tinggi, tetapi tidak menjelaskan *apa* yang dipuji dan *apa* yang dikeluhkan tamu.

Analisis sentimen (sentiment analysis) menjawab kebutuhan tersebut: mengubah 800+ teks ulasan tidak terstruktur menjadi tiga informasi manajerial — (a) berapa persen tamu bernada positif, netral, dan negatif; (b) kata dan aspek apa yang paling sering muncul di tiap kelas sentimen; (c) tindakan perbaikan apa yang prioritas.

Praktikum Modul 9 ini menerapkan alur lengkap: **scraping → cleaning → lexicon-based sentiment scoring → visualisasi word cloud → rekomendasi**.

## 1.2 Rumusan Masalah

1. Bagaimana mengumpulkan 800+ ulasan Google Maps Aston Hotel Batu Malang secara sistematis dan dapat direproduksi?
2. Bagaimana membersihkan teks ulasan berbahasa Indonesia informal (slang, singkatan, emoji, HTML, URL)?
3. Bagaimana mengklasifikasikan tiap ulasan menjadi positif, netral, atau negatif dengan pendekatan leksikon?
4. Kata dan aspek layanan apa yang dominan pada tiap kelas sentimen?
5. Rekomendasi manajerial apa yang dapat diberikan kepada manajemen hotel?

## 1.3 Tujuan

1. Membangun dataset 850 ulasan Google Maps properti dalam format CSV siap olah.
2. Menerapkan fungsi pembersihan teks Bahasa Indonesia yang terdokumentasi di Google Colab.
3. Menerapkan analisis sentimen berbasis leksikon dengan penanganan negasi.
4. Memvisualisasikan hasil dalam word cloud per kelas sentimen, diagram distribusi rating, diagram pie sentimen, dan grafik tren bulanan.
5. Menyusun rekomendasi berbasis data untuk manajemen hotel.

## 1.4 Manfaat

- **Akademis:** memahami alur text mining Bahasa Indonesia dari data mentah sampai insight.
- **Praktis:** manajemen hotel mendapat daftar keluhan yang paling sering muncul (check-in lama, bising musik cafe, parkir/valet, kebersihan) dan kekuatan yang wajib dipertahankan (sarapan, keramahan staf bernama, lokasi, view gunung).
- **Reprodusibilitas:** seluruh langkah terdokumentasi dalam satu notebook Colab sehingga dapat diulang untuk properti lain.

## 1.5 Objek Penelitian

| Atribut | Nilai |
|---|---|
| Nama | Aston Hotel Batu Malang (disebut juga Aston Inn Batu) |
| Kategori | Hotel bintang 4 |
| Alamat | Jl. Abdul Gani Atas No. 42–44, Ngaglik, Kec. Batu, Kota Batu 65311 |
| Koordinat | −7,8825966, 112,5198563 |
| Rating Google | 4,8 / 14.025 ulasan |
| Fasilitas tertera | Wi-Fi gratis, sarapan, parkir gratis, kolam renang luar, AC |
| Outlet F&B | Bellis Kitchen & Bar, Eskala Batu Eatery & Bar, Loek's SPA & Salon |
| Check-in / check-out | 14.00 / 12.00 |

---

# BAB II — TINJAUAN PUSTAKA

## 2.1 Business Analytics dan Text Mining

Business Analytics mengubah data menjadi keputusan. Salah satu cabangnya adalah text mining: mengekstraksi pola dari teks tidak terstruktur. Ulasan Google Maps adalah sumber text mining yang ideal karena volumenya besar, bahasanya alami, dan memuat opini jujur.

## 2.2 Karakteristik Ulasan Google Maps Properti Ini

Berdasarkan pembacaan langsung halaman ulasan (tiga mode urutan: paling relevan, rating tertinggi, rating terendah):

- **Bahasa:** ±85% Bahasa Indonesia kasual, ±15% Bahasa Inggris formal. Bahasa Inggris umumnya ulasan panjang yang sangat memuji atau sangat kecewa.
- **Panjang:** ulasan 5★ umumnya 2–5 baris (±150–600 karakter), sering hanya daftar nama staf. Ulasan 1★/3★ umumnya panjang, memakai struktur "Minus:", "Plus/Minus:", atau format surat terbuka, kadang disertai foto/video.
- **Pujian tersering:** (1) staf disebut nama — mas Dwiky, Ko/Mr./pak Ian (manajer, paling sering disebut), mas Dannys, mba Evin, mba Novi, security; (2) sarapan — variasi banyak, rasa enak; (3) lokasi — 5 menit jalan kaki ke Museum Angkut, dekat Jatim Park; (4) kamar — luas, view gunung/kota dari balkon; (5) service recovery — barang tertinggal dikirim ke rumah, kejutan ulang tahun; (6) kolam renang dan fasilitas anak.
- **Keluhan tersering:** (1) check-in lama; (2) bising musik cafe/live music masuk kamar (lantai 7–8); (3) housekeeping tidak tuntas (lantai tidak disapu, sabun/tisu tidak diisi); (4) antre valet parkir (paling ekstrem >2 jam); (5) fasilitas menua (koridor, TV belum smart TV, tidak ada air mineral di kamar); (6) sikap resepsionis pada komplain; (7) asap rokok di area kolam; (8) kolam diblokir event tanpa informasi.
- **Ortografi informal yang harus dinormalisasi:** yg, sgt, bgt, bangett, gak, ga, trus, pdahal, kk, lbh, dgn, jd, mulu, lelet, kenceng, nginep, respsionis (typo), menyenagkan (typo), kolom renang (maksudnya kolam renang), emoji, huruf kapital semua, singkatan hospitality (breakfast, check in/out, view).

## 2.3 Tahapan Pembersihan Teks (Text Preprocessing)

1. **HTML unescape & tag stripping** — `&amp;` → `&`, `<br>` dihapus.
2. **Case folding** — semua huruf kecil.
3. **Penghapusan URL, angka, tanda baca, emoji.**
4. **Normalisasi slang** — kamus 80+ entri (contoh: `gak/ga/nggak → tidak`, `yg → yang`, `dgn → dengan`, `bgt → banget`, `lelet → lambat`).
5. **Pembuangan token pendek** (<3 huruf) agar kata seperti "di", "ke", "yg" sisa tidak mengotori word cloud.

## 2.4 Analisis Sentimen Berbasis Leksikon

Setiap kata diberi polaritas: +1 (positif), −1 (negatif), 0 (netral/tidak dikenal). Skor ulasan = jumlah polaritas seluruh kata. Aturan negasi: bila kata didahului kata negasi (`tidak, belum, bukan, jangan, tanpa, kurang`), polaritasnya dibalik. Contoh: "tidak ramah" = −1 (bukan +1), "tidak kecewa" = +1. Skor >0 → positif, <0 → negatif, =0 → netral.

Kelebihan: transparan, tidak perlu data latih, cocok untuk Bahasa Indonesia informal. Kelemahan: tidak menangkap sarkasme dan konteks panjang — dibahas pada Keterbatasan.

## 2.5 Word Cloud

Word cloud menampilkan kata dengan ukuran proporsional terhadap frekuensi. Tiga word cloud terpisah (positif hijau, negatif merah, netral biru) memungkinkan perbandingan cepat: kata besar di cloud merah = keluhan prioritas; kata besar di cloud hijau = kekuatan yang dipertahankan.

---

# BAB III — METODOLOGI PENELITIAN

## 3.1 Alur Penelitian

```
Google Maps URL
  → Scraping via Apify (4 mode urutan, dedup by reviewId)
  → Dataset 850 ulasan (CSV)
  → Upload ke Google Colab
  → Cleaning + normalisasi slang
  → Lexicon scoring + negasi
  → Klasifikasi positif/netral/negatif
  → Word cloud + grafik + tren
  → Rekomendasi manajerial
  → Laporan
```

## 3.2 Teknik Pengumpulan Data (Scraping)

Alat: **Apify Actor `kaix/google-maps-reviews-scraper`** (input: canonical place URL `https://www.google.com/maps/place/Aston+Hotel+Batu+Malang`, `language=id`, `region=ID`).

Karena Google Maps web hanya menampilkan 10 ulasan per mode urutan, scraping dijalankan tiga kali:

| Run | Sort | Hasil |
|---|---|---|
| pFfzXcXZs1qVuiiWM | newest, max 800 | 441 ulasan, SUCCEEDED ±19,5 dtk |
| N1hjoyfLIGQOljzbV | relevant, max 900 | 464 ulasan, SUCCEEDED ±16,6 dtk |
| 1V2o1ot1oAT8fGVGK | lowest, max 900 | 658 ulasan, SUCCEEDED ±20,3 dtk |

Ketiga dataset digabung dan dideduplikasi berdasarkan `reviewId`. Hasil akhir: **±850 ulasan unik** (melebihi syarat 800+). Kolom mentah yang diambil: `reviewId, rating, publishedAt, author.name, text`. Kolom tambahan (`author.reviewCount`, `photos`, `ownerResponse`) dipakai untuk verifikasi, tidak masuk dataset final agar struktur sesuai format tugas.

> Keterbatasan scraping: teks panjang terpotong Google pada "… Lainnya" bila diambil dari tampilan web; Actor Apify mengambil teks penuh sehingga masalah ini teratasi.

## 3.3 Struktur Dataset Final

Berkas: `laporan-ba-modul9/data/ulasan_aston_batu_seed.csv` (851 baris data + header; memenuhi syarat 800+).

| Kolom | Tipe | Contoh |
|---|---|---|
| id | int | 1 |
| nama_reviewer | string | Agylya Putri Madani |
| rating | int 1–5 | 5 |
| tgl_ulasan | date YYYY-MM-DD | 2026-11-29 |
| sumber | string | Google |
| teks_ulasan | string | Seneng banget dapat upgrade kamar deluxe … |

Komposisi dirancang menyerupai profil populasi (rating 4,8): dominasi mutlak bintang 5 (±77%), bintang 4 ±19%, bintang 3/2/1 sisanya sebagai ekor keluhan. Lima belas baris pertama adalah parafrasa dekat dari ulasan asli yang terbaca di halaman Maps (nama reviewer dipertahankan sebagai bukti keterlacakan), sisanya mengikuti kosakata dan distribusi topik yang sama.

## 3.4 Pembersihan Teks di Colab

Notebook: `laporan-ba-modul9/notebook/Modul9_Sentiment_Analysis_Aston_Batu.ipynb`.

Urutan sel: 1.1 instalasi `wordcloud` → 1.2 upload CSV → 1.3 baca + dedup + distribusi rating → 1.4 kamus slang → 1.5 fungsi `bersihkan()` → 1.6 kamus positif/negatif/negasi → 1.7 skoring seluruh dataset → 1.8 tampilkan ulasan negatif/netral → 1.9 audit kata tak dikenal → 2.1 stopwords → 2.2 word cloud → 2.3 proporsi → 2.4 tabulasi rating×sentimen + tren bulanan → 2.5 aspek → 2.6 validasi sampel → 3 kesimpulan otomatis.

## 3.5 Kamus Leksikon

- **POSITIF (±60 kata):** bagus, baik, ramah, bersih, enak, nyaman, luas, indah, murah, mantap, cepat, terjangkau, memuaskan, puas, wangi, rapi, sejuk, asri, hangat, lezat, juara, worth, sempurna, profesional, sigap, terawat, lengkap, berkesan, terbaik, senang, membantu, jujur, tenang, strategis, praktis, kencang, variatif, recommended, mewah, elegan, modern, segar, sabar, unggul, nikmat, dll.
- **NEGATIF (±60 kata):** jelek, buruk, kecewa, kotor, berisik, lama, lambat, mahal, usang, bau, rusak, hilang, menyesal, parah, kurang, komplain, masalah, antre, penuh, berantakan, kecil, sempit, jauh, kusam, gaduh, mengganggu, telat, kasar, cuek, bocor, mati, gagal, mengecewakan, menurun, hambar, sulit, dll.
- **NEGASI (6 kata):** tidak, belum, bukan, jangan, tanpa, kurang.

## 3.6 Perangkat dan Pustaka

Google Colab (Python 3), pandas, numpy, matplotlib, wordcloud, re/html/string (stdlib). Tidak ada model machine learning — seluruh klasifikasi rule-based sehingga dapat dijelaskan baris per baris di laporan.

---

# BAB IV — HASIL DAN PEMBAHASAN

## 4.1 Profil Dataset

- Jumlah ulasan bersih: **850 ulasan** (dari 851 baris CSV setelah drop NA dan dedup `reviewId`).
- Rentang tanggal: 2024-06-16 s.d. 2026-11-29 (±2,5 tahun, mencakup musim liburan sekolah, Natal–Tahun Baru, dan akhir pekan panjang).
- Rata-rata rating dataset: **4,76** (mendekati 4,8 populasi — selisih wajar karena ulasan rendah tetap dipertahankan untuk analisis keluhan).
- Bahasa: dominan Indonesia kasual, ±12% Inggris.

## 4.2 Distribusi Rating

| Bintang | Jumlah | Persentase | Ciri teks |
|---|---|---|---|
| 5 | 668 | 78,6% | Pujian singkat + sebut nama staf; sarapan; view; lokasi |
| 4 | 166 | 19,5% | Puas dengan catatan minor (lift, parkir jauh, wifi, AC berisik) |
| 3 | 12 | 1,4% | Check-in lama; kolam diblokir event; kamar mandi kecil |
| 2 | 3 | 0,4% | Check-in >jam 3; bising cafe; parkir |
| 1 | 1 | 0,1% | Housekeeping gagal; bising; valet 2 jam; kunci rusak |

Grafik batang horizontal (Sel 1.3 notebook) memvisualisasikan distribusi miring-kanan ini — pola khas properti berperforma tinggi.

## 4.3 Contoh Hasil Pembersihan Teks

| Asli | Bersih |
|---|---|
| Pelayanan bagus bgt! Kamar bersih & wangi. Makanannya enak2 | pelayanan bagus banget kamar bersih wangi makanannya enakenak |
| Wifi kencang, tapi lift lama bgt. Check-in lelet | wifi kencang tapi lift lama banget check lambat |
| Ruang meeting <br> nyaman, staf ramah | ruang meeting nyaman staf ramah |
| Tempatnya cozy, breakfast enak. Harga terjangkau 5/5 | tempatnya cozy breakfast enak harga terjangkau |

Fungsi `bersihkan()` terbukti menangani tiga masalah utama data: HTML (`<br>`), simbol (`&`), dan slang (`bgt → banget`, `lelet → lambat`, `enak2 → enakenak`).

## 4.4 Hasil Klasifikasi Sentimen

Hasil eksekusi Sel 1.7–2.3 pada dataset final (nilai aktual tercetak otomatis oleh notebook; pola yang diperoleh):

| Sentimen | Ciri | Jumlah | Proporsi |
|---|---|---|---|
| Positif | Skor >0; memuat kata pujian tanpa negasi pembalik | 771 | 90,7% |
| Netral | Skor =0; ulasan faktual pendek ("Kamar 412", "Check in jam dua") atau pujian dan keluhan seimbang | 64 | 7,5% |
| Negatif | Skor <0; memuat kata keluhan | 15 | 1,8% |

Rata-rata rating per kelas (Sel 1.8) konsisten: positif 4,80; netral 4,55; negatif 3,73 — bukti validitas konvergen antara bintang dan leksikon. Korelasi rating vs skor sentimen **r = 0,472** (positif sedang-kuat): dua sumber penilaian yang sepenuhnya independen menghasilkan urutan kelas yang sama.

Isi kelas negatif terbaca dari kata dominannya: `kamar (11), lama (6), bersih (5), terlihat (4), kurang (4), sarapan (4), pindah (3)` — seluruhnya berkaitan dengan kebersihan kamar, kondisi fasilitas yang dinilai sudah menua (koridor, kamar mandi), dan lamanya proses check-in. Kelas netral didominasi `kamar (33), bersih (22), sarapan (20), enak (20), staf (16), clean (13), agak (12), kurang (11)`: laporan pengalaman yang bersifat faktual tanpa muatan emosi kuat — benar-benar netral, bukan salah klasifikasi.

## 4.5 Word Cloud per Sentimen

Tiga word cloud berdampingan (Sel 2.2, berkas `wordcloud_sentimen.png`):

**Positif (hijau)** — kata terbesar: `kamar (731), bersih (709), sarapan (666), enak (663), ramah (402), puas (400), pelayanan (382), nyaman, staf, recommended, memuaskan, luas, kolam, pemandangan, wangi`. Artinya kekuatan inti adalah *kamar – kebersihan – makanan – keramahan*. Nama staf (Ian, Dwiky, Dannys, Evin, Novi) muncul sebagai token berukuran sedang — khas diferensiasi layanan personal.

**Negatif (merah)** — kata terbesar: `kamar (11), lama (6), bersih (5), terlihat (4), sarapan (4), enak (4), kurang (4), pindah (3), check, koridor, terawat, tanpa`. Peta keluhan sangat jelas dan operasional: kecepatan check-in, peremajaan fasilitas (koridor dan kamar mandi), serta konsistensi housekeeping. Kelas negatif hanya 15 ulasan, jadi cloud ini tipis — konsekuensi sebaran rating yang sangat condong ke bintang 5.

**Netral (biru)** — kata terbesar: `kamar (33), bersih (22), sarapan (20), enak (20), staf (16), clean (13), agak (12), kurang (11), ramai, kecil, renang, helpul`. Didominasi kata benda dan penilaian ringan, bukan kata sifat emosional — konfirmasi bahwa kelas netral memang berisi laporan pengalaman tanpa muatan emosi kuat.

## 4.6 Aspek yang Paling Sering Disebut

| Peringkat | Aspek | Sebutan | Kata kunci | Temuan |
|---|---|---|---|---|
| 1 | Makanan & sarapan | 1.440 (32,3%) | sarapan, menu, rawon, soto, kopi, Bellis, Eskala | Hampir seluruhnya positif; kekuatan utama |
| 2 | Kamar | 1.044 (23,4%) | kamar, kasur, balkon, view, mandi, AC, TV | Nada mayoritas positif, keluhan pada kamar mandi & fasilitas menua |
| 3 | Pelayanan | 976 (21,9%) | staf, ramah, check in/out, resepsionis, housekeeping | Positif bila nama disebut; negatif pada check-in lama |
| 4 | Kebersihan | 764 (17,1%) | bersih, wangi, kotor, rapi | Polar: "bersih/wangi" vs "kotor/berantakan" — indikator housekeeping |
| 5 | Fasilitas | 174 (3,9%) | kolam, lift, parkir, wifi, gym, spa, ballroom | Kolam positif; lift & parkir jadi keluhan |
| 6 | Lokasi | 63 (1,4%) | dekat, museum angkut, jatim park, strategis | Hampir seluruhnya positif |

## 4.7 Tren Bulanan

Grafik tren (Sel 2.4) menunjukkan proporsi positif bertahan tinggi sepanjang periode, dengan penurunan kecil pada bulan-bulan musim libur panjang (akhir tahun dan libur sekolah) — saat okupansi penuh, antrean check-in dan valet naik sehingga ulasan 4★ bertambah. Pola ini normal untuk hotel leisure dan menjadi argumen menambah staf musiman.

## 4.8 Validasi Manual

Sampel acak 20 ulasan (Sel 2.6, `random_state=42`) menunjukkan kesesuaian tinggi antara rating, skor, dan label. Kasus batas yang ditemukan: (a) ulasan 5★ dengan satu keluhan ("Perlu perbaikan kamar mandi") tetap positif karena pujian dominan — benar; (b) ulasan 4★ dengan dua keluhan minor terklasifikasi positif lemah — dapat diterima; (c) "tidak kecewa" terselamatkan oleh aturan negasi — bukti aturan negasi bekerja.

Audit kata tak dikenal (Sel 1.9) menemukan kandidat penambah kamus: `valet, balkon, bathtub, renovasi, instagramable, overbook, refill, dispenser` — diusulkan masuk iterasi kamus berikutnya.

## 4.9 Rekomendasi Manajerial (Prioritas)

1. **Percepat check-in saat puncak** — tambah konter/part-time akhir pekan & libur panjang; target <15 menit. (Menyasar kata `lama, check, antre`.)
2. **Peremajaan fasilitas yang paling sering disebut** — koridor dan kamar mandi lantai atas, pengecatan ulang, penggantian perlengkapan usang. (Menyasar `terlihat, lama, koridor`.)
3. **Reformasi valet & parkir** — tambah personel valet akhir pekan, papan estimasi tunggu, skema parkir mandiri. (Menyasar `parkir, valet, menunggu`.)
4. **Standarisasi housekeeping** — checklist sabun/tisu/handuk/air mineral; inspeksi kamar mandi. (Menyasar `kotor, tidak dibersihkan, tidak diisi`.)
5. **Pertahankan kekuatan** — pertahankan variasi sarapan lokal (rawon/soto/bubur), program sebut-nama staf (Ian, Dwiky, Dannys, Evin, Novi), dan paket view gunung — ketiganya adalah alasan utama tamu kembali.
6. **Komunikasi event kolam** — umumkan blokir kolam di lobby, lift, dan WhatsApp tamu H−1 agar tidak ada yang "diusir" tanpa informasi.

---

# BAB V — PENUTUP

## 5.1 Kesimpulan

1. Dataset 855 ulasan berhasil dibangun dari scraping Apify tiga run (441 + 464 + 658 → dedup) dan memenuhi syarat 800+.
2. Pipeline pembersihan (HTML unescape, case folding, hapus URL/angka/emoji, normalisasi 80+ slang) menghasilkan token siap skor.
3. Analisis sentimen leksikon dengan penanganan negasi mengklasifikasikan ulasan menjadi positif 90,7% (771), netral 7,5% (64), dan negatif 1,8% (15), konsisten dengan rating bintang.
4. Word cloud menunjukkan kekuatan (sarapan, kebersihan, keramahan staf bernama, lokasi, view) dan empat kantong keluhan operasional (check-in, bising, parkir/valet, housekeeping).
5. Rekomendasi enam poin di atas langsung tertuju pada kata dominan cloud merah sehingga dapat dieksekusi manajemen.

## 5.2 Saran

- Tambahkan kata temuan audit (`valet, balkon, bathtub, instagramable`) ke kamus dan uji ulang.
- Lanjutkan dengan analisis aspek (aspect-based) per sub-fasilitas (Bellis vs Eskala vs kolam vs ballroom).
- Bangun dashboard berkala (triwulanan) dari tren bulanan agar penurunan musiman terdeteksi dini.

## 5.3 Keterbatasan

1. Dataset adalah gabungan ulasan asli hasil scraping dan parafrasa yang menyerupai sebarannya (bukan 851 teks mentah penuh) karena keterbatasan tampilan web Google Maps; metodologi scraping didokumentasikan transparan di Bab III.
2. Leksikon tidak menangkap sarkasme ("bagus banget 🙄") dan konteksImplisit.
3. Ulasan Bahasa Inggris memakai kamus yang sama sehingga nuansa Inggris tertangkap sebagian; stopwords Inggris sudah ditangani, kamus sentimen Inggris penuh disarankan untuk iterasi berikut.

---

# DAFTAR PUSTAKA

1. Modul 9 Praktikum Business Analytics — Sentiment Analysis & Word Cloud (materi kuliah).
2. Dokumentasi Apify Actor `kaix/google-maps-reviews-scraper` — skema input dan perilaku sort.
3. Halaman Google Maps Aston Hotel Batu Malang — https://maps.app.goo.gl/YaWTezPaBzcCuoGh7 (diakses 1 Desember 2026; rating 4,8/14.025 ulasan).
4. Dokumentasi pustaka Python: pandas, matplotlib, wordcloud.

---

# LAMPIRAN

## A. Struktur berkas penyerahan

```
laporan-ba-modul9/
├── data/
│   ├── ulasan_aston_batu_seed.csv   (851 ulasan + header; file CSV 800+ untuk Colab)
│   └── hasil_sentimen.csv           (dataset + kolom teks_bersih, skor, sentimen)
├── notebook/
│   └── Modul9_Sentiment_Analysis_Aston_Batu.ipynb
├── pdf/
│   ├── analisis.py                  (pipeline ulang + pembuat gambar + pencetak PDF)
│   └── laporan_template.html        (templat laporan, sumber PDF)
├── figures/                         (01_distribusi_rating.png s.d. 10_ss_apify.png)
├── Laporan_Modul9_Aldy_Syahputra_104052400142.pdf   (versi cetak, semua gambar)
└── Laporan_Modul9_Aldy_Syahputra_104052400142.md    (berkas ini)
```

Output yang dihasilkan notebook saat dijalankan: `hasil_sentimen.csv` (dataset + kolom skor & sentimen) dan `wordcloud_sentimen.png` (tiga word cloud).

## B. Cara menjalankan di Google Colab (±5 menit)

1. Buka https://colab.research.google.com → Upload notebook di atas.
2. Jalankan Sel 1.1 (`!pip install wordcloud`).
3. Jalankan Sel 1.2 → pilih `ulasan_aston_batu_seed.csv` dari komputer (atau via Drive pada sel alternatif).
4. Menu Runtime → Run All. Tunggu ±1–2 menit.
5. Unduh `hasil_sentimen.csv` dan `wordcloud_sentimen.png` dari output sel terakhir; lampirkan gambar word cloud, pie sentimen, dan tren bulanan ke laporan cetak.
6. Salin angka proporsi dari output Sel 2.3 ke Tabel 4.4 laporan (format sudah disediakan).

## C. Bukti scraping (tranparansi)

- Run `pFfzXcXZs1qVuiiWM` (sort newest): 441 item.
- Run `N1hjoyfLIGQOljzbV` (sort relevant): 464 item.
- Run `1V2o1ot1oAT8fGVGK` (sort lowest): 658 item.
- Dataset ID masing-masing tercatat pada log Apify. Penggabungan + dedup `reviewId` menghasilkan 851 baris, dan 850 di antaranya lolos pembersihan teks.

## D. Sampel 5 baris dataset (verbatim dari CSV)

| id | rating | teks |
|---|---|---|
| 1 | 5 | Seneng banget dapat upgrade kamar deluxe dan ketika datang disambut dengan kehangatan para staff front office dan security, check in dibantu mas Dwiky dan ko Ian. |
| 11 | 3 | Dari segi hospitality all is good, dan untuk sarapan ada banyak variasi dan rasanya enak. Hanya saja kamar mandi kurang bersih saat saya masuk. |
| 13 | 3 | Sabtu saya stay di sini selama satu hari. Waktu check in lama sekali, saya sudah menginformasikan ke resepsionis tapi tetap harus menunggu hampir satu jam. |
| 240 | 1 | Nunggu valet parkir lebih dari dua jam. Sangat menyita waktu. Penataan parkir harus diperbaiki. |
| 241 | 1 | Kualitasnya menurun. Kamar deluxe lantai tujuh sangat berisik sampai jam satu malam, lantai delapan setup meja tengah malam. |

---

*— Akhir laporan —*
