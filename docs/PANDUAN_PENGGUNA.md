# Panduan Penggunaan

## 1. Memasukkan data

Buka menu **Input Data**. File masukan berupa ekspor transaksi Shopee dalam format Excel (`.xls` atau `.xlsx`) dengan kolom berikut:

| Kolom | Fungsi |
| --- | --- |
| `No. Pesanan` | Identitas pesanan |
| `Waktu Pesanan Dibuat` | Tanggal dan waktu transaksi |
| `Nama Produk` | Nama produk sesuai data penjualan |
| `Nama Variasi` | Ukuran atau variasi produk |
| `Jumlah` | Jumlah produk terjual |

Pilih **Proses Data** setelah file berhasil diunggah. Aplikasi akan menyiapkan data harian, melatih model, menyimpan hasil evaluasi, dan menghasilkan prediksi operasional.

Nama produk serta variasi harus sesuai pemetaan yang didefinisikan dalam `config.py`. Data dengan riwayat terlalu singkat dapat ditolak saat pembagian training dan testing.

## 2. Memeriksa hasil model

Halaman **Dashboard Penelitian** menampilkan periode pengujian, hasil MAE/RMSE/R², grafik aktual terhadap prediksi, dan feature importance. Nilai-nilai tersebut dihitung pada data testing historis.

## 3. Mengelola stok dan rekomendasi

Pada halaman **Prediksi Produk**, pilih produk dan variasi, lalu isi:

- **Stok siap jual** dalam pack.
- **Stok plastik belum dikemas** dalam kilogram.
- **Berat per pack** sesuai variasi yang tersedia.

Sistem menghitung kapasitas kemasan dari berat bahan dan mengurangi kebutuhan yang telah terpenuhi oleh stok siap jual. Tambahan pre-packing dibatasi oleh kapasitas bahan yang tersedia. Cadangan pengaman menggunakan koefisien tetap `0,5` dari MAE model yang digunakan.

Kolom **Penjualan Aktual** tidak wajib diisi. Kolom kosong berarti nilai penjualan pada simulasi diambil dari prediksi; nilai `0` berarti penjualan aktual nol.

Hasil meliputi rekomendasi tambahan pre-packing, proyeksi sisa stok siap jual, dan kekurangan kebutuhan. Rekomendasi pada hari berikutnya menggunakan hasil proyeksi hari sebelumnya dengan asumsi pre-packing yang direkomendasikan telah dilaksanakan.

## 4. Keluaran lokal

- `data/raw/`: file transaksi yang diunggah.
- `data/clean/` dan `data/processed/`: data setelah pengolahan.
- `models/`: model terlatih.
- `output/`: hasil evaluasi, prediksi, dan metadata.
- `plastik_jenggo_dss.db`: basis data SQLite aplikasi.

Folder keluaran di atas tersimpan pada komputer yang menjalankan aplikasi. Data tersebut tidak dipaketkan bersama source code.

## 5. Masalah umum

| Kondisi | Pemeriksaan |
| --- | --- |
| Browser tidak menampilkan aplikasi | Pastikan terminal server aktif dan port `8000` tidak digunakan aplikasi lain. |
| Dependensi belum terpasang | Jalankan `python -m pip install -r requirements.txt` dari direktori proyek. |
| File Excel ditolak | Periksa tipe file dan nama kolom yang diwajibkan. |
| Hasil prediksi belum tersedia | Selesaikan proses pengolahan data sampai status berhasil. |
| Rekomendasi stok tidak muncul | Periksa stok awal pada variasi dan periode data yang sedang dipakai. |
| Rekomendasi berbeda dari angka prediksi | Sistem telah memperhitungkan safety stock, stok siap jual, dan kapasitas bahan. |

Untuk menghentikan server, tekan `Ctrl+C` pada terminal yang menjalankan aplikasi.
