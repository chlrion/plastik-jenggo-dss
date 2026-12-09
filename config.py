from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
CLEAN_DIR = DATA_DIR / "clean"
PROCESSED_DIR = DATA_DIR / "processed"
MODELS_DIR = BASE_DIR / "models"
OUTPUT_DIR = BASE_DIR / "output"
DB_PATH = BASE_DIR / "plastik_jenggo_dss.db"
STATE_PATH = OUTPUT_DIR / "state.json"
UPLOAD_MANIFEST_PATH = OUTPUT_DIR / "uploads.json"

for directory in [DATA_DIR, RAW_DIR, CLEAN_DIR, PROCESSED_DIR, MODELS_DIR, OUTPUT_DIR]:
    directory.mkdir(parents=True, exist_ok=True)

REQUIRED_COLUMNS = [
    "No. Pesanan",
    "Waktu Pesanan Dibuat",
    "Nama Produk",
    "Nama Variasi",
    "Jumlah",
]

FEATURE_COLUMNS = [
    "Day", "Lag_1", "Lag_2", "Lag_3", "Lag_7", "Lag_14", "Rolling_7", "Rolling_14"
]
TARGET_COLUMN = "Penjualan"

# Pembagian data otomatis: bulan kalender terakhir yang sudah lengkap menjadi testing.
# Sisanya, hingga akhir bulan sebelum testing, digunakan untuk training.
# Diperlukan >=45 hari training sesudah feature engineering untuk validasi 30 hari.
MIN_TRAIN_DAYS = 45

# Koefisien internal untuk cadangan sebesar 50% dari MAE model terpilih.
ALPHA_BUFFER = 0.5

# Banyak hari prediksi operasional setelah data aktual terakhir.
FORECAST_DAYS = 7
RANDOM_STATE = 42

# Nama produk dan variasi yang dipakai untuk pemetaan data transaksi.
# Variasi ukuran 28 menerima dua penulisan yang ditemukan dalam data historis;
# tidak digunakan pencocokan teks fuzzy.
RESEARCH_PRODUCTS = [
    {
        "short_name": "Kresek Hitam",
        "product_names": [
            "Kantong Plastik Kresek hitam Asoy TEBAL uk 17 | 24 | 28 | 35 | 40 | 50 cm tidak berbau",
        ],
        "variations": [
            ("UK 17X33CM", ["UK 17X33CM"]),
            ("UK 24X40CM", ["UK 24X40CM"]),
            ("UK 28X38CM", ["UK 28X38CM", "UK 28X48CM"]),
            ("UK 35X55CM", ["UK 35X55CM"]),
            ("UK 40X65CM", ["UK 40X65CM"]),
            ("UK 50X75CM", ["UK 50X75CM"]),
        ],
    },
    {
        "short_name": "Kresek Merah",
        "product_names": [
            "KANTONG PLASTIK KRESEK MERAH TEBAL TIDAK BERBAU UKURAN 17X33 | 24X40 | 28X48 | 35X55 | 40X65 | 50X75",
        ],
        "variations": [
            ("UK 17X33CM", ["UK 17X33CM"]),
            ("UK 24X40CM", ["UK 24X40CM"]),
            ("UK 28X38CM", ["UK 28X38CM", "UK 28X48CM"]),
            ("UK 35X55CM", ["UK 35X55CM"]),
            ("UK 40X65CM", ["UK 40X65CM"]),
            ("UK 50X75CM", ["UK 50X75CM"]),
        ],
    },
    {
        "short_name": "Plastik Sampah Hitam",
        "product_names": [
            "Kantong Plastik Sampah hitam TEBAL Berkualitas ukuran 60x100 | 80x120 | 90x120",
        ],
        "variations": [
            ("UK 30X40", ["UK 30X40"]),
            ("UK 60X100", ["UK 60X100"]),
            ("UK 80X100", ["UK 80X100"]),
            ("UK 90X120", ["UK 90X120"]),
            ("UK 100X120", ["UK 100X120"]),
            ("UK 120X180", ["UK 120X180"]),
        ],
    },
]
