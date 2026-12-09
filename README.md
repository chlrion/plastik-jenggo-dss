# Plastik Jenggo DSS

Aplikasi web untuk pengolahan transaksi penjualan, prediksi kebutuhan produk plastik, dan perencanaan pre-packing berdasarkan persediaan.

## Fitur

- Impor transaksi Shopee dari Excel (`.xlsx` atau `.xls`).
- Pengolahan penjualan harian dan pembentukan fitur historis.
- Evaluasi model XGBoost dan Random Forest menggunakan MAE, RMSE, dan R².
- Prediksi penjualan untuk tujuh hari berikutnya.
- Rekomendasi tambahan pre-packing berdasarkan prediksi, safety stock, stok siap jual, dan stok plastik yang belum dikemas.
- Pencatatan penjualan aktual harian secara opsional serta proyeksi sisa persediaan.
- Dashboard operasional dan dashboard evaluasi model.

## Kebutuhan sistem

- Windows 10/11 (untuk launcher `.bat`), atau sistem operasi dengan Python yang didukung.
- Python 3.11 atau 3.12.
- Koneksi internet untuk pemasangan dependensi pertama kali.
- Browser modern.

## Instalasi

### Windows

1. Unduh source code dan ekstrak ke folder lokal.
2. Jalankan `START_WEB.bat`. Lingkungan Python (`.venv`) dan dependensi akan dipasang saat pertama kali dijalankan.
3. Buka `http://127.0.0.1:8000`.

### Melalui terminal

Windows (PowerShell atau Command Prompt):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

macOS / Linux:

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

## Penggunaan

1. Buka **Input Data**, unggah file Excel transaksi, kemudian pilih **Proses Data**.
2. Buka **Dashboard Owner** untuk melihat ringkasan penjualan dan prioritas kebutuhan kemasan.
3. Buka **Dashboard Penelitian** untuk melihat perbandingan hasil model.
4. Buka **Prediksi Produk** untuk mengisi stok siap jual (pack), stok plastik belum dikemas (kg), dan—jika tersedia—penjualan aktual.
5. Pilih tanggal prediksi untuk melihat jumlah tambahan pre-packing dan proyeksi stok.

Proses pengolahan membutuhkan data historis yang mencukupi. File source code tidak menyertakan transaksi toko maupun model yang sudah dilatih. Panduan format data, fitur, dan arti keluaran tersedia di [docs/PANDUAN_PENGGUNA.md](docs/PANDUAN_PENGGUNA.md).

## Struktur proyek

```text
app.py                 API dan halaman FastAPI
pipeline.py            Pengolahan data, training, evaluasi, prediksi
inventory_dss.py       Rekomendasi pre-packing dan proyeksi stok
actual_dss.py          Pencatatan penjualan aktual
database.py            Penyimpanan SQLite
config.py              Konfigurasi sistem
templates/             Halaman HTML
static/                CSS dan JavaScript
tests/                 Pengujian fungsi aplikasi
docs/                  Panduan penggunaan
data/, models/, output/ Data dan berkas hasil yang dibuat saat aplikasi digunakan
```

## Pengujian

Dependensi pengujian dapat dipasang dengan:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q tests
```

Pada macOS / Linux, gunakan `./.venv/bin/python` sebagai pengganti `.venv\Scripts\python.exe`.

## Catatan penggunaan

- Aplikasi berjalan secara lokal dan tidak menyediakan autentikasi pengguna. Hindari membuka server ke jaringan publik.
- Data transaksi, basis data lokal, model terlatih, dan hasil pengolahan tidak disertakan dalam repository.
- Data stok pada tanggal mendatang merupakan hasil proyeksi; stok fisik perlu diperiksa sebelum menjalankan rekomendasi.
- Hasil prediksi tujuh hari menggunakan pembaruan fitur secara rekursif. Nilai evaluasi historis tidak menunjukkan ketepatan setiap horizon prediksi secara terpisah.

Pengembang: Charles (535220232), Teknik Informatika, Universitas Tarumanagara.
