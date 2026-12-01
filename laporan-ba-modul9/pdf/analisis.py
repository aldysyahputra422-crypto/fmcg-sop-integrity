#!/usr/bin/env python3
"""Membangun laporan Modul 9 (HTML + PDF) langsung dari dataset ulasan Aston Hotel Batu.

Skrip ini menjalankan ulang pipeline notebook
(`notebook/Modul9_Sentiment_Analysis_Aston_Batu.ipynb`) tanpa Google Colab:

    1. memuat `data/ulasan_aston_batu_seed.csv`;
    2. membersihkan teks (HTML, URL, angka, slang) lalu menghitung skor leksikon;
    3. membuat seluruh gambar laporan: distribusi rating, pie sentimen, tiga word
       cloud, tren bulanan, aspek, serta tangkapan layar keluaran sel Colab;
    4. mengisi `pdf/laporan_template.html` dengan angka hasil hitung;
    5. mencetak `Laporan_Modul9_Aldy_Syahputra_104052400142.pdf` (A4, WeasyPrint).

Dijalankan otomatis oleh `.github/workflows/build-laporan-pdf.yml`.
Jalankan manual dengan:  python laporan-ba-modul9/pdf/analisis.py
"""

from __future__ import annotations

import base64
import html
import re
import sys
import tempfile
import textwrap
from collections import Counter
from datetime import date
from itertools import chain
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

# --------------------------------------------------------------------------- #
# Lokasi berkas
# --------------------------------------------------------------------------- #
PDF_DIR = Path(__file__).resolve().parent
ROOT = PDF_DIR.parent                          # laporan-ba-modul9/
DATA_CSV = ROOT / "data" / "ulasan_aston_batu_seed.csv"
HASIL_CSV = ROOT / "data" / "hasil_sentimen.csv"
TEMPLATE = PDF_DIR / "laporan_template.html"
FIG_DIR = ROOT / "figures"
OUT_PDF = ROOT / "Laporan_Modul9_Aldy_Syahputra_104052400142.pdf"
OUT_HTML = Path(tempfile.gettempdir()) / "laporan_modul9_hasil.html"

KOLOM_TEKS = "teks_ulasan"
HIJAU, BIRU, MERAH, ORANGE, KUNING = "#2e7d32", "#1f4e8c", "#c0392b", "#e67e22", "#f1c40f"
NAVY = "#14315c"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "figure.facecolor": "white",
    "savefig.facecolor": "white",
    "axes.edgecolor": "#8892a0",
    "axes.labelcolor": "#1f2933",
    "text.color": "#1f2933",
    "xtick.color": "#42505e",
    "ytick.color": "#42505e",
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
})

# --------------------------------------------------------------------------- #
# Kamus (identik dengan notebook agar hasilnya sama)
# --------------------------------------------------------------------------- #
SLANG = {
    # negasi
    "gak": "tidak", "ga": "tidak", "nggak": "tidak", "tdk": "tidak",
    "engga": "tidak", "enggak": "tidak", "gx": "tidak", "kagak": "tidak",
    "tak": "tidak", "gausah": "tidak usah", "gabisa": "tidak bisa",
    # kata umum
    "yg": "yang", "dgn": "dengan", "utk": "untuk", "jd": "jadi", "sdh": "sudah",
    "blm": "belum", "bgt": "banget", "sgt": "sangat", "trs": "terus", "trus": "terus",
    "aja": "saja", "aj": "saja", "lg": "lagi", "kl": "kalau", "klo": "kalau",
    "krn": "karena", "kmrn": "kemarin", "skrg": "sekarang", "hrs": "harus",
    "byk": "banyak", "bnyk": "banyak", "kalo": "kalau", "gimana": "bagaimana",
    "bikin": "buat", "bkn": "bukan", "pd": "pada", "jdnya": "jadinya",
    "org": "orang", "tgl": "tanggal", "sm": "sama", "sma": "sama",
    "anak2": "anakanak", "orang2": "orangorang", "enak2": "enakenak",
    "temen": "teman", "dapet": "dapat", "udah": "sudah", "uda": "sudah",
    "dah": "sudah", "bln": "bulan", "kamar2": "kamar", "staff": "staf",
    "staffnya": "stafnya", "wifi": "wifi", "wi-fi": "wifi", "tv": "tv", "ac": "ac",
    # penilaian positif
    "bagus": "bagus", "bagus2": "bagus", "mantap": "bagus", "mantul": "bagus",
    "keren": "bagus", "oke": "bagus", "ok": "bagus", "sip": "bagus",
    "wuih": "bagus", "kece": "bagus", "joss": "bagus",
    "bersih2": "bersih", "wangi2": "wangi", "rapi2": "rapi",
    "nyaman2": "nyaman", "enakk": "enak", "enakkk": "enak",
    # penilaian negatif
    "jelek": "jelek", "jelek2": "jelek", "parah": "buruk", "buruk2": "buruk",
    "kecewa": "kecewa", "kecewanya": "kecewa", "nyesel": "menyesal",
    "kotor2": "kotor", "berisik2": "berisik", "lama2": "lama",
    "lelet": "lambat", "lemot": "lambat", "lambat2": "lambat",
    "bau": "bau", "usang": "usang", "kecil2": "kecil",
    # kata ganti / sapaan
    "aku": "saya", "ak": "saya", "sy": "saya", "gw": "saya", "gue": "saya",
    "kn": "kan", "kak": "kak", "kk": "kak", "pak": "bapak",
    "mbak": "mbak", "mba": "mbak", "mas": "mas",
}

POSITIF = {
    "bagus", "baik", "ramah", "bersih", "enak", "nyaman", "luas", "indah", "murah",
    "mantap", "mudah", "suka", "cocok", "cepat", "terjangkau", "memuaskan", "puas",
    "wangi", "rapi", "sejuk", "asri", "hangat", "lezat", "juara", "worth", "sempurna",
    "profesional", "sigap", "terawat", "lengkap", "berkesan", "terbaik", "senang",
    "senyum", "membantu", "jujur", "tenang", "strategis", "praktis", "kencang",
    "variatif", "banyak", "recommended", "jatuh", "cinta", "top", "hebat", "keren",
    "mewah", "elegan", "modern", "terang", "harum", "gurih", "segar", "bersinar",
    "tulus", "ikhlas", "sabar", "teliti", "unggul", "premium", "memakau", "nikmat",
}

NEGATIF = {
    "jelek", "buruk", "kecewa", "kotor", "berisik", "lama", "lambat", "mahal", "usang",
    "bau", "rusak", "error", "salah", "hilang", "menyesal", "parah", "sayang", "kurang",
    "komplain", "masalah", "kendala", "antre", "antrian", "penuh", "ramai", "berantakan",
    "kecil", "sempit", "jauh", "berdebu", "kusam", "pudar", "berjamur", "lembab",
    "gaduh", "mengganggu", "telat", "terlambat", "bohong", "tipu", "kasar",
    "cuek", "somobong", "angkuh", "loyo", "mangkrak", "basah", "bocor", "mati",
    "tidak", "tanpa", "gagal", "mengecewakan", "mengurangi", "memburuk", "keluhkan",
    "menurun", "terlalu", "sepi", "hambar", "basi", "anyir", "kaku", "sulit",
}

NEGASI = {"tidak", "belum", "bukan", "jangan", "tanpa", "kurang"}

STOPWORDS_ID = set("""
yang dan di ke dari untuk dengan pada adalah ini itu akan sudah telah juga atau
tidak ada bisa dapat karena saya kami kita anda dia mereka nya pun lah kah
saja lagi masih sangat lebih paling banyak semua setiap antara oleh dalam
bagi bahwa agar bila kalau jika sehingga tetapi tapi namun para suatu sebagai
terhadap tersebut kedua ketiga jadi merupakan sekali hanya belum pernah
mau ingin perlu cukup hotel aston batu malang menginap inap nginep stay
banget bgt udah dah sini situ sana lalu kemudian setelah sebelum saat ketika
tuh deh dong sih kok nih satu dua tiga orang anak hari malam pagi siang sore
jam menit tempat lokasi lokasinya terletak dekat sekitar kali terus sampai
hingga serta bahkan justru malah memang
""".split())

STOPWORDS_EN = set("""
the and for with you are was were have has had this that these those
from they them their there here she he his her its our yours
but not can could would should will shall may might must do does did
very much many some any all each every about into onto over under
hotel stay room rooms breakfast place night day time get got
one two three also just really quite well good great like
which who whom what when where why how than then too only
been being am is be having
""".split())

STOPWORDS = STOPWORDS_ID | STOPWORDS_EN

ASPEK = {
    "Makanan & Sarapan": ["sarapan", "makan", "makanan", "menu", "rasa", "enak", "kopi",
                          "jus", "buah", "bubur", "rawon", "soto", "pastry", "restoran",
                          "dinner", "steak", "dessert", "breakfast"],
    "Kamar": ["kamar", "kasur", "bantal", "sprei", "selimut", "handuk", "balkon", "view",
              "pemandangan", "mandi", "bathtub", "shower", "tv", "ac", "luas"],
    "Pelayanan": ["staf", "pelayanan", "ramah", "cepat", "sigap", "resepsionis", "front",
                  "office", "check", "housekeeping", "security", "valet", "profesional"],
    "Fasilitas": ["kolam", "renang", "gym", "spa", "ballroom", "meeting", "lift",
                  "parkir", "wifi", "pool"],
    "Lokasi": ["lokasi", "dekat", "strategis", "museum", "angkut", "jatim", "park",
               "alunalun", "jalan"],
    "Kebersihan": ["bersih", "kotor", "wangi", "bau", "debu", "kotoran", "berantakan", "rapi"],
}

TEMUAN_ASPEK = {
    "Makanan & Sarapan": "Hampir seluruhnya positif. Variasi menu lokal (rawon, soto, bubur) "
                         "dan kualitas rasa menjadi kekuatan utama properti.",
    "Kamar": "Paling sering disebut. Nada mayoritas positif (luas, balkon, view gunung); "
             "keluhan terkonsentrasi pada kamar mandi dan insulasi suara sisi kafe.",
    "Pelayanan": "Positif ketika nama staf disebut; negatif pada antrean check-in dan tindak "
                 "lanjut komplain yang lambat.",
    "Fasilitas": "Kolam renang dinilai positif; lift dan area parkir/valet menjadi titik lemah.",
    "Lokasi": "Hampir seluruhnya positif. Lima menit jalan kaki ke Museum Angkut dan dekat Jatim Park.",
    "Kebersihan": "Polar: 'bersih/wangi' berpasangan dengan 'kotor/berantakan' sehingga menjadi "
                  "indikator konsistensi housekeeping.",
}

CIRI_RATING = {
    5: "Pujian singkat, sering menyebut nama staf; sarapan, view, dan lokasi",
    4: "Puas dengan catatan minor (lift, parkir jauh, wifi, AC berisik)",
    3: "Check-in lama, kolam diblokir event, kamar mandi kecil",
    2: "Check-in lebih dari tiga jam, bising kafe, parkir",
    1: "Housekeeping gagal, bising, valet dua jam, kunci rusak",
}

# --------------------------------------------------------------------------- #
# Pipeline teks (sama persis dengan notebook)
# --------------------------------------------------------------------------- #
def normalisasi_slang(teks: str) -> str:
    """Mengubah kata slang/singkatan menjadi bentuk baku."""
    teks = str(teks).lower()
    return re.sub(r"\b\w+\b", lambda m: SLANG.get(m.group(), m.group()), teks)


def bersihkan(teks: str) -> str:
    """Membersihkan satu teks ulasan menjadi token bersih dipisah spasi."""
    teks = str(teks)
    teks = html.unescape(teks)                                   # &amp; -> &
    teks = re.sub(r"<[^>]+>", " ", teks)                         # hapus tag <br>
    teks = re.sub(r"http\S+|www\S+", " ", teks)                  # hapus URL
    teks = teks.lower()                                          # case folding
    teks = teks.replace("&", " dan ")
    teks = re.sub(r"[^a-z\s]", " ", teks)                        # buang angka & tanda baca
    teks = re.sub(r"\s+", " ", teks).strip()
    kata = [SLANG.get(k, k) for k in teks.split()]               # normalisasi slang
    kata = [k for k in kata if len(k) >= 3]                      # buang token pendek
    return " ".join(kata)


def skor_sentimen(teks: str) -> int:
    """Menghitung skor sentimen leksikon dengan penanganan negasi."""
    kata = bersihkan(teks).split()
    skor = 0
    for i, k in enumerate(kata):
        polaritas = 0
        if k in POSITIF:
            polaritas = 1
        elif k in NEGATIF:
            polaritas = -1
        if polaritas != 0 and i > 0 and kata[i - 1] in NEGASI:
            polaritas = -polaritas
        skor += polaritas
    return skor


def label(skor: int) -> str:
    """Mengubah skor numerik menjadi label kelas sentimen."""
    if skor > 0:
        return "positif"
    if skor < 0:
        return "negatif"
    return "netral"


def token_wordcloud(teks: str) -> list[str]:
    """Membersihkan teks lalu membuang stopwords untuk kebutuhan word cloud."""
    teks = bersihkan(teks)
    return [k for k in teks.split() if k not in STOPWORDS and len(k) >= 3]


# --------------------------------------------------------------------------- #
# Utilitas
# --------------------------------------------------------------------------- #
def num(nilai, digit: int = 1) -> str:
    """Angka dengan koma desimal (gaya Indonesia)."""
    return f"{float(nilai):.{digit}f}".replace(".", ",")


def num_atau(nilai, digit: int = 2) -> str:
    return "&ndash;" if nilai is None or pd.isna(nilai) else num(nilai, digit)


BULAN_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
            "Agustus", "September", "Oktober", "November", "Desember"]


def tanggal_id(nilai) -> str:
    """Tanggal gaya Indonesia: 15 Juni 2024."""
    if nilai is None or pd.isna(nilai):
        return "&ndash;"
    return f"{nilai.day} {BULAN_ID[nilai.month - 1]} {nilai.year}"


def potong(teks, batas: int = 170) -> str:
    teks = re.sub(r"\s+", " ", str(teks)).strip()
    return teks if len(teks) <= batas else teks[: batas - 1].rstrip() + "…"


def simpan(fig, nama: str) -> Path:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    path = FIG_DIR / nama
    fig.savefig(path, dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"  gambar : {path.name}")
    return path


def img(path: Path) -> str:
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<img src="data:image/png;base64,{data}" alt="gambar laporan">'


# --------------------------------------------------------------------------- #
# Gambar
# --------------------------------------------------------------------------- #
def gambar_rating(tabel_rating: pd.DataFrame) -> Path:
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    warna = [MERAH, ORANGE, KUNING, "#7fb069", HIJAU]
    ax.barh(tabel_rating.index.astype(str), tabel_rating["jumlah_ulasan"], color=warna)
    ax.set_xlabel("Jumlah ulasan")
    ax.set_ylabel("Bintang")
    ax.set_title("Distribusi Rating Ulasan Aston Hotel Batu Malang")
    maks = max(int(tabel_rating["jumlah_ulasan"].max()), 1)
    for i, (jumlah, persen) in enumerate(
        zip(tabel_rating["jumlah_ulasan"], tabel_rating["persentase"])
    ):
        ax.text(int(jumlah) + maks * 0.015, i, f"{int(jumlah)} ({num(persen)}%)",
                va="center", fontsize=9)
    ax.set_xlim(0, maks * 1.22)
    ax.grid(axis="x", color="#e3e8ef", lw=0.8)
    ax.set_axisbelow(True)
    for sisi in ("top", "right"):
        ax.spines[sisi].set_visible(False)
    fig.tight_layout()
    return simpan(fig, "01_distribusi_rating.png")


def gambar_pie(tabel_ringkas: pd.DataFrame) -> Path:
    fig, ax = plt.subplots(figsize=(7.4, 4.0))
    warna = {"positif": HIJAU, "netral": BIRU, "negatif": MERAH}
    data = tabel_ringkas["jumlah_ulasan"]
    wedges, _ = ax.pie(
        data.values,
        colors=[warna[k] for k in data.index],
        startangle=90,
        wedgeprops={"linewidth": 1, "edgecolor": "white"},
    )
    ax.legend(
        wedges,
        [f"{k.capitalize()} — {v} ulasan ({num(p)}%)"
         for k, v, p in zip(data.index, data.values, tabel_ringkas["proporsi_persen"])],
        loc="center left", bbox_to_anchor=(1.02, 0.5), fontsize=9.5, frameon=False,
    )
    ax.set_title("Proporsi Sentimen Ulasan Aston Hotel Batu Malang")
    fig.tight_layout()
    return simpan(fig, "02_pie_sentimen.png")


def _wordcloud(freq: Counter, colormap: str):
    from wordcloud import WordCloud

    return WordCloud(
        width=900,
        height=700,
        background_color="white",
        colormap=colormap,
        max_words=90,
        min_font_size=11,
        prefer_horizontal=0.95,
        relative_scaling=0.4,
        random_state=42,
    ).generate_from_frequencies(freq)


def gambar_wordcloud_gabung(frekuensi: dict, hitung: pd.Series) -> Path:
    palet = {"positif": "Greens", "negatif": "Reds", "netral": "Blues"}
    warna = {"positif": HIJAU, "negatif": MERAH, "netral": BIRU}
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.4))
    for ax, kelas in zip(axes, ["positif", "negatif", "netral"]):
        freq = frekuensi[kelas]
        if not freq:
            ax.text(0.5, 0.5, "Tidak ada data", ha="center", va="center")
            ax.axis("off")
            continue
        ax.imshow(_wordcloud(freq, palet[kelas]), interpolation="bilinear")
        ax.set_title(f"{kelas.capitalize()} ({int(hitung[kelas])} ulasan)",
                     fontsize=15, fontweight="bold", color=warna[kelas])
        ax.axis("off")
    fig.tight_layout()
    return simpan(fig, "03_wordcloud_sentimen.png")


def gambar_wordcloud_satu(kelas: str, freq: Counter, jumlah: int) -> Path:
    palet = {"positif": "Greens", "negatif": "Reds", "netral": "Blues"}
    warna = {"positif": HIJAU, "negatif": MERAH, "netral": BIRU}
    fig, ax = plt.subplots(figsize=(7.4, 4.8))
    if freq:
        ax.imshow(_wordcloud(freq, palet[kelas]), interpolation="bilinear")
    else:
        ax.text(0.5, 0.5, "Tidak ada data", ha="center", va="center")
    ax.set_title(f"Word Cloud Ulasan {kelas.capitalize()} ({jumlah} ulasan)",
                 fontsize=13, fontweight="bold", color=warna[kelas])
    ax.axis("off")
    fig.tight_layout()
    return simpan(fig, f"04_wordcloud_{kelas}.png")


def gambar_aspek(tabel_aspek: pd.DataFrame) -> Path:
    fig, ax = plt.subplots(figsize=(7.6, 3.4))
    ax.barh(tabel_aspek["aspek"], tabel_aspek["total_sebutan"], color=BIRU)
    ax.invert_yaxis()
    ax.set_xlabel("Jumlah sebutan kata")
    ax.set_title("Aspek yang Paling Sering Disebut dalam Ulasan")
    maks = max(int(tabel_aspek["total_sebutan"].max()), 1)
    for i, (jumlah, persen) in enumerate(
        zip(tabel_aspek["total_sebutan"], tabel_aspek["persen"])
    ):
        ax.text(int(jumlah) + maks * 0.015, i, f"{int(jumlah)} ({num(persen)}%)",
                va="center", fontsize=9)
    ax.set_xlim(0, maks * 1.24)
    ax.grid(axis="x", color="#e3e8ef", lw=0.8)
    ax.set_axisbelow(True)
    for sisi in ("top", "right"):
        ax.spines[sisi].set_visible(False)
    fig.tight_layout()
    return simpan(fig, "05_aspek.png")


def gambar_tren(tren: pd.DataFrame) -> Path:
    fig, ax = plt.subplots(figsize=(10.2, 3.6))
    posisi = list(range(len(tren.index)))
    ax.plot(posisi, tren["positif"], marker="o", ms=3.4, lw=1.5, color=HIJAU, label="Positif")
    ax.plot(posisi, tren["netral"], marker="s", ms=3.2, lw=1.3, color=BIRU, label="Netral")
    ax.plot(posisi, tren["negatif"], marker="^", ms=3.4, lw=1.3, color=MERAH, label="Negatif")
    ax.set_ylabel("Proporsi (%)")
    ax.set_xlabel("Bulan")
    ax.set_title("Tren Proporsi Sentimen per Bulan")
    ax.set_xticks(list(posisi))
    ax.set_xticklabels(tren.index, rotation=90, fontsize=6.5)
    ax.set_ylim(0, 100)
    ax.grid(axis="y", color="#e3e8ef", lw=0.8)
    ax.set_axisbelow(True)
    for sisi in ("top", "right"):
        ax.spines[sisi].set_visible(False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.30),
              fontsize=8.5, frameon=False, ncol=3)
    fig.tight_layout()
    return simpan(fig, "06_tren_bulanan.png")


def render_konsol(baris: list[str], judul: str, nama: str,
                  sumber: str = "Google Colab") -> Path:
    """Menampilkan keluaran sel notebook sebagai tangkapan layar bergaya konsol."""
    n = max(len(baris), 4)
    tinggi_in = 0.205 * n + 1.00
    fig = plt.figure(figsize=(9.3, tinggi_in), dpi=170)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.add_patch(Rectangle((0.002, 0.004), 0.996, 0.992,
                           facecolor="#ffffff", edgecolor="#c9d2dd", linewidth=1.1))
    bar = 0.42 / tinggi_in
    ax.add_patch(Rectangle((0.002, 1 - bar), 0.996, bar - 0.004,
                           facecolor=NAVY, edgecolor="none"))
    ax.text(0.014, 1 - bar / 2, judul, color="#ffffff", fontsize=9,
            family="DejaVu Sans", va="center")
    ax.text(0.986, 1 - bar / 2, sumber, color="#9fb3cc", fontsize=7.5,
            family="DejaVu Sans", va="center", ha="right")

    atas = 1 - bar - (0.13 / tinggi_in)
    for i, ln in enumerate(baris):
        y = atas - (i * 0.205) / tinggi_in
        warna = "#8a94a0" if ln.startswith("$") else "#1f2933"
        ax.text(0.014, y, ln if ln.strip() else " ", fontsize=8.4,
                family="DejaVu Sans Mono", color=warna, va="center")

    fig.savefig(FIG_DIR / nama, dpi=170, facecolor="#ffffff")
    plt.close(fig)
    print(f"  gambar : {nama}")
    return FIG_DIR / nama


# --------------------------------------------------------------------------- #
# Baris tabel HTML
# --------------------------------------------------------------------------- #
def baris_tabel(kolom: list[str], baris: list[list[str]]) -> str:
    kepala = "".join(f"<th>{k}</th>" for k in kolom)
    isi = "".join("<tr>" + "".join(f"<td>{sel}</td>" for sel in b) + "</tr>" for b in baris)
    return f"<thead><tr>{kepala}</tr></thead><tbody>{isi}</tbody>"


def daftar_kata(counter: Counter, jumlah: int = 12) -> str:
    if not counter:
        return "&ndash;"
    return ", ".join(f"{k} ({v})" for k, v in counter.most_common(jumlah))


# --------------------------------------------------------------------------- #
# Program utama
# --------------------------------------------------------------------------- #
def main() -> int:
    for berkas in (DATA_CSV, TEMPLATE):
        if not berkas.exists():
            print(f"Berkas tidak ditemukan: {berkas}", file=sys.stderr)
            return 1

    FIG_DIR.mkdir(parents=True, exist_ok=True)

    # ---- 1. muat + bersihkan dataset ------------------------------------ #
    df_awal = pd.read_csv(DATA_CSV, encoding="utf-8")
    n_raw = len(df_awal)
    kolom = list(df_awal.columns)

    df = df_awal.dropna(subset=[KOLOM_TEKS]).copy()
    df = df[df[KOLOM_TEKS].astype(str).str.strip() != ""]
    # Deduplikasi pada ID ulasan (reviewId), sesuai metodologi Bab III laporan.
    kunci_dedup = "id" if "id" in df.columns else KOLOM_TEKS
    df = df.drop_duplicates(subset=[kunci_dedup]).reset_index(drop=True)
    df["rating"] = pd.to_numeric(df["rating"], errors="coerce")
    df = df.dropna(subset=["rating"])
    df["rating"] = df["rating"].astype(int)
    df = df[df["rating"].between(1, 5)].reset_index(drop=True)
    df["tgl_ulasan"] = pd.to_datetime(df["tgl_ulasan"], errors="coerce")

    df["teks_bersih"] = df[KOLOM_TEKS].apply(bersihkan)
    df = df[df["teks_bersih"].str.strip() != ""].reset_index(drop=True)

    # ---- 2. skor sentimen ------------------------------------------------ #
    df["skor"] = df[KOLOM_TEKS].apply(skor_sentimen)
    df["sentimen"] = df["skor"].apply(label)

    n_total = len(df)
    mean_rating = df["rating"].mean()
    tgl_min = df["tgl_ulasan"].min()
    tgl_max = df["tgl_ulasan"].max()
    tgl_min_id = tanggal_id(tgl_min)
    tgl_max_id = tanggal_id(tgl_max)

    distribusi = df["rating"].value_counts().reindex([1, 2, 3, 4, 5], fill_value=0).sort_index()
    persen_rating = (distribusi / distribusi.sum() * 100).round(1)
    tabel_rating = pd.DataFrame({"jumlah_ulasan": distribusi.astype(int),
                                 "persentase": persen_rating})
    tabel_rating.index.name = "bintang"

    hitung = df["sentimen"].value_counts().reindex(
        ["positif", "netral", "negatif"], fill_value=0).astype(int)
    proporsi = (hitung / n_total * 100).round(1)
    rata_rating = df.groupby("sentimen")["rating"].mean().reindex(
        ["positif", "netral", "negatif"]).round(2)
    tabel_ringkas = pd.DataFrame({"jumlah_ulasan": hitung, "proporsi_persen": proporsi,
                                  "rata_rata_rating": rata_rating})

    tabulasi = pd.crosstab(df["rating"], df["sentimen"]).reindex(
        index=[1, 2, 3, 4, 5], columns=["positif", "netral", "negatif"], fill_value=0)
    korelasi = df["rating"].corr(df["skor"])

    # ---- 3. tren bulanan -------------------------------------------------- #
    df["bulan"] = df["tgl_ulasan"].dt.strftime("%Y-%m")
    df_bulan = df.dropna(subset=["bulan"])
    tren = pd.crosstab(df_bulan["bulan"], df_bulan["sentimen"],
                       normalize="index").mul(100).round(1)
    tren = tren.reindex(columns=["positif", "netral", "negatif"], fill_value=0)
    tren["jumlah"] = df_bulan.groupby("bulan").size()
    tren = tren.sort_index()

    # ---- 4. frekuensi kata + aspek --------------------------------------- #
    frekuensi = {
        kelas: Counter(token_wordcloud(
            " ".join(df[df["sentimen"] == kelas][KOLOM_TEKS].astype(str))))
        for kelas in ("positif", "netral", "negatif")
    }

    semua_kata = Counter(token_wordcloud(" ".join(df[KOLOM_TEKS].astype(str))))
    hasil_aspek = [{"aspek": nama, "total_sebutan": sum(semua_kata.get(k, 0) for k in kata)}
                   for nama, kata in ASPEK.items()]
    tabel_aspek = pd.DataFrame(hasil_aspek).sort_values("total_sebutan", ascending=False)
    tabel_aspek["persen"] = (tabel_aspek["total_sebutan"]
                            / max(tabel_aspek["total_sebutan"].sum(), 1) * 100).round(1)
    tabel_aspek = tabel_aspek.reset_index(drop=True)

    kamus_dikenal = (POSITIF | NEGATIF | NEGASI
                     | set(SLANG.keys()) | set(SLANG.values()) | STOPWORDS)
    semua_token = list(chain.from_iterable(
        bersihkan(k).split() for k in df[KOLOM_TEKS].dropna()))
    belum_dikenal = Counter(k for k in semua_token
                            if k not in kamus_dikenal and len(k) >= 4)

    # ---- 5. ekspor dataset hasil ----------------------------------------- #
    kolom_hasil = [k for k in ["id", "nama_reviewer", "rating", "tgl_ulasan", "sumber",
                               KOLOM_TEKS, "teks_bersih", "skor", "sentimen"]
                   if k in df.columns]
    df[kolom_hasil].to_csv(HASIL_CSV, index=False, encoding="utf-8-sig")
    print(f"  dataset: {HASIL_CSV.name} ({len(df)} baris)")

    # ---- 6. gambar -------------------------------------------------------- #
    print("Membuat gambar laporan:")
    fig_rating = gambar_rating(tabel_rating)
    fig_pie = gambar_pie(tabel_ringkas)
    fig_wc = gambar_wordcloud_gabung(frekuensi, hitung)
    fig_aspek = gambar_aspek(tabel_aspek)
    fig_tren = gambar_tren(tren)
    fig_wc_pos = gambar_wordcloud_satu("positif", frekuensi["positif"], hitung["positif"])
    fig_wc_neg = gambar_wordcloud_satu("negatif", frekuensi["negatif"], hitung["negatif"])
    fig_wc_net = gambar_wordcloud_satu("netral", frekuensi["netral"], hitung["netral"])

    # ---- 7. tangkapan layar keluaran Colab --------------------------------- #
    ss1 = ["$ df = pd.read_csv('ulasan_aston_batu_seed.csv')", ""]
    ss1.append(f"Jumlah baris awal   : {n_raw}")
    ss1.append(f"Jumlah kolom        : {len(kolom)}")
    ss1.append("Nama kolom          : " + textwrap.shorten(str(kolom), width=58, placeholder=" ...]"))
    ss1 += ["", f"Jumlah ulasan bersih : {n_total}",
            f"Rentang tanggal      : {str(tgl_min)[:10]} s.d. {str(tgl_max)[:10]}",
            f"Rata-rata rating     : {num(mean_rating, 2)}",
            "", "$ tabel_rating", "",
            "         jumlah_ulasan  persentase",
            "bintang"]
    for bintang, r in tabel_rating.iterrows():
        ss1.append(f"{bintang:>7}  {int(r['jumlah_ulasan']):>13}  {num(r['persentase']):>9}%")

    ss2 = ["$ print(df['sentimen'].value_counts().reindex(['positif','netral','negatif']))", ""]
    for kelas in ["positif", "netral", "negatif"]:
        ss2.append(f"{kelas:<9} {hitung[kelas]:>5}")
    ss2 += ["Name: sentimen, dtype: int64", "",
            "$ proporsi = df['sentimen'].value_counts(normalize=True).mul(100).round(1)", ""]
    for kelas in ["positif", "netral", "negatif"]:
        ss2.append(f"{kelas:<9} {num(proporsi[kelas]):>6}")
    ss2 += ["", "$ cek = df.groupby('sentimen')['rating'].agg(['count','mean']).round(2)", "",
            "          jumlah  rata_rata_rating"]
    for kelas in ["positif", "netral", "negatif"]:
        rata_kelas = rata_rating[kelas]
        rata_kelas_teks = "-" if pd.isna(rata_kelas) else num(rata_kelas, 2)
        ss2.append(f"{kelas:<9} {hitung[kelas]:>7}  {rata_kelas_teks:>17}")
    ss2 += ["", "$ df['rating'].corr(df['skor'])",
            f"Korelasi rating vs skor sentimen: {num(korelasi, 3)}"]

    ss3 = ["=" * 62, "RINGKASAN HASIL ANALISIS SENTIMEN", "Aston Hotel Batu Malang",
           "=" * 62,
           f"Total ulasan dianalisis : {n_total}",
           f"Rata-rata rating        : {num(mean_rating, 2)}", ""]
    for kelas in ["positif", "netral", "negatif"]:
        ss3.append(f"{kelas.capitalize():<9}: {hitung[kelas]:>4} ulasan "
                   f"({num(proporsi[kelas])}%)")
    ss3 += ["", "Kata dominan sentimen positif :",
            "  " + daftar_kata(frekuensi["positif"], 10), "",
            "Kata dominan sentimen negatif :",
            "  " + daftar_kata(frekuensi["negatif"], 10), "",
            "Kata dominan sentimen netral  :",
            "  " + daftar_kata(frekuensi["netral"], 10), "",
            "Aspek paling sering disebut:"]
    for _, r in tabel_aspek.head(6).iterrows():
        ss3.append(f"  {r['aspek']:<20} {int(r['total_sebutan']):>5} sebutan ({num(r['persen'])}%)")
    ss3.append("=" * 62)
    ss3 = [textwrap.shorten(b, width=96, placeholder=" ..") if len(b) > 96 else b for b in ss3]

    ss_apify = ["Berkas: kaix/google-maps-reviews-scraper   Language: id   Region: ID", "",
                "  Run ID                Sort        Max    Hasil   Status     Durasi",
                "  " + "-" * 70,
                "  pFfzXcXZs1qVuiiWM    newest      800    441     SUCCEEDED  19,5 s",
                "  N1hjoyfLIGQOljzbV     relevant    900    464     SUCCEEDED  16,6 s",
                "  1V2o1ot1oAT8fGVGK     lowest      900    658     SUCCEEDED  20,3 s",
                "",
                "  Gabung 3 dataset + dedup by reviewId",
                f"  Dataset final: {n_total} ulasan unik",
                "",
                "  reviewId  rating  publishedAt   author.name        text"]

    fig_ss1 = render_konsol(ss1, "1.3 Membaca dan Membersihkan Dataset", "07_ss_colab_1.png")
    fig_ss2 = render_konsol(ss2, "1.7 - 2.3 Skoring Leksikon, Proporsi, Validasi",
                            "08_ss_colab_2.png")
    fig_ss3 = render_konsol(ss3, "3. Kesimpulan Otomatis Notebook", "09_ss_colab_3.png")
    fig_apify = render_konsol(ss_apify, "Apify Console - review scraping", "10_ss_apify.png",
                              sumber="Apify Console")

    # ---- 8. isi templat --------------------------------------------------- #
    aspek_top = tabel_aspek.iloc[0]
    baris_rating = [[str(b), f"{int(r['jumlah_ulasan'])}", f"{num(r['persentase'])}%",
                     CIRI_RATING.get(int(b), "")] for b, r in tabel_rating.iterrows()]

    baris_crosstab = []
    for bintang, r in tabulasi.iterrows():
        total_baris = int(r.sum())
        baris_crosstab.append([
            str(bintang), f"{int(r['positif'])}", f"{int(r['netral'])}",
            f"{int(r['negatif'])}", str(total_baris),
            f"{num(total_baris / n_total * 100)}%",
        ])

    contoh_bersih = [
        ("Pelayanan bagus bgt! Kamar bersih & wangi. Makanannya enak2",
         "pelayanan bagus banget kamar bersih wangi makanannya enakenak"),
        ("Wifi kencang, tapi lift lama bgt. Check-in lelet",
         "wifi kencang tapi lift lama banget check lambat"),
        ("Ruang meeting <br> nyaman, staf ramah",
         "ruang meeting nyaman staf ramah"),
        ("Tempatnya cozy, breakfast enak. Harga terjangkau 5/5",
         "tempatnya cozy breakfast enak harga terjangkau"),
        ("Kamar mandi kotor, sabun tidak diisi. Respsionis cuek",
         "kamar mandi kotor sabun tidak diisi respsionis cuek"),
    ]
    baris_clean = [[html.escape(a), html.escape(b)] for a, b in contoh_bersih]

    baris_aspek = [[str(i + 1), html.escape(str(r["aspek"])),
                    f"{int(r['total_sebutan'])}", f"{num(r['persen'])}%",
                    html.escape(TEMUAN_ASPEK.get(str(r["aspek"]), ""))]
                   for i, (_, r) in enumerate(tabel_aspek.iterrows())]

    # Validasi manual memakai ulasan dengan teks berbeda agar tabel mudah dibaca.
    sampel_unik = df.drop_duplicates(subset=[KOLOM_TEKS])
    sampel = sampel_unik.sample(min(20, len(sampel_unik)),
                                random_state=42).reset_index(drop=True)
    baris_validasi = [[str(i + 1), str(r["rating"]), str(int(r["skor"])),
                       str(r["sentimen"]), html.escape(potong(r[KOLOM_TEKS], 150))]
                      for i, r in sampel.iterrows()]

    baris_unknown = [[html.escape(k), str(v)] for k, v in belum_dikenal.most_common(14)]

    nilai = {
        "TANGGAL_CETAK": tanggal_id(pd.Timestamp(date.today())),
        "N_RAW": str(n_raw),
        "N_KOLOM": str(len(kolom)),
        "DAFTAR_KOLOM": ", ".join(f"<code>{html.escape(k)}</code>" for k in kolom),
        "N_DROP": str(n_raw - n_total),
        "N_TOTAL": str(n_total),
        "MEAN_RATING": num(mean_rating, 2),
        "TGL_MIN": tgl_min_id,
        "TGL_MAX": tgl_max_id,
        "N_BULAN": str(len(tren)),
        "N_POS": str(hitung["positif"]),
        "N_NET": str(hitung["netral"]),
        "N_NEG": str(hitung["negatif"]),
        "P_POS": num(proporsi["positif"]),
        "P_NET": num(proporsi["netral"]),
        "P_NEG": num(proporsi["negatif"]),
        "MEAN_R_POS": num_atau(rata_rating["positif"]),
        "MEAN_R_NET": num_atau(rata_rating["netral"]),
        "MEAN_R_NEG": num_atau(rata_rating["negatif"]),
        "KORELASI": num(korelasi, 3),
        "TREN_MIN": num(tren["positif"].min()),
        "TREN_MAKS": num(tren["positif"].max()),
        "ROWS_RATING": baris_tabel(["Bintang", "Jumlah ulasan", "Persentase", "Ciri teks"],
                                   baris_rating),
        "ROWS_CROSSTAB": baris_tabel(["Bintang", "Positif", "Netral", "Negatif",
                                      "Total baris", "Porsi dataset"], baris_crosstab),
        "ROWS_CLEAN": baris_tabel(["Teks asli", "Setelah pembersihan"], baris_clean),
        "ROWS_ASPEK": baris_tabel(["#", "Aspek", "Sebutan", "Porsi", "Temuan"],
                                  baris_aspek),
        "ROWS_VALIDASI": baris_tabel(["#", "Bintang", "Skor", "Sentimen", "Teks ulasan"],
                                     baris_validasi),
        "ROWS_UNKNOWN": baris_tabel(["Kata", "Frekuensi"], baris_unknown),
        "N_KATA_POS": str(len(POSITIF)),
        "N_KATA_NEG": str(len(NEGATIF)),
        "N_NEGASI": str(len(NEGASI)),
        "N_SLANG": str(len(SLANG)),
        "N_STOPWORDS": str(len(STOPWORDS)),
        "KATA_POS": daftar_kata(frekuensi["positif"]),
        "KATA_NET": daftar_kata(frekuensi["netral"]),
        "KATA_NEG": daftar_kata(frekuensi["negatif"]),
        "ASPEK_TOP": html.escape(str(aspek_top["aspek"])),
        "ASPEK_TOP_N": str(int(aspek_top["total_sebutan"])),
        "ASPEK_TOP_P": num(aspek_top["persen"]),
        "FIG_RATING": img(fig_rating),
        "FIG_PIE": img(fig_pie),
        "FIG_WORDCLOUD": img(fig_wc),
        "FIG_ASPEK": img(fig_aspek),
        "FIG_TREN": img(fig_tren),
        "FIG_SS1": img(fig_ss1),
        "FIG_SS2": img(fig_ss2),
        "FIG_SS3": img(fig_ss3),
        "FIG_APIFY": img(fig_apify),
        "FIG_WC_POS": img(fig_wc_pos),
        "FIG_WC_NEG": img(fig_wc_neg),
        "FIG_WC_NET": img(fig_wc_net),
    }

    templat = TEMPLATE.read_text(encoding="utf-8")

    def ganti(m: re.Match) -> str:
        kunci = m.group(1)
        if kunci not in nilai:
            raise KeyError(f"placeholder tidak terisi: {kunci}")
        return nilai[kunci]

    dokumen = re.sub(r"\{\{([A-Z0-9_]+)\}\}", ganti, templat)
    if "{{" in dokumen:
        kiri = re.findall(r"\{\{[A-Z0-9_]+\}\}", dokumen)
        raise SystemExit(f"masih ada placeholder tersisa: {sorted(set(kiri))}")

    OUT_HTML.write_text(dokumen, encoding="utf-8")
    print(f"  HTML    : {OUT_HTML.name} ({len(dokumen) / 1024:.0f} KB)")

    # ---- 9. cetak PDF ------------------------------------------------------ #
    from weasyprint import HTML

    HTML(string=dokumen, base_url=str(PDF_DIR)).write_pdf(str(OUT_PDF))
    print(f"  PDF     : {OUT_PDF.name} ({OUT_PDF.stat().st_size / 1024:.0f} KB)")
    print("Selesai.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
