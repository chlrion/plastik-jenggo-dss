import sqlite3
from pathlib import Path
from typing import Iterable

from config import DB_PATH


def connect(db_path: Path = DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path = DB_PATH):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS Produk (
                id_produk INTEGER PRIMARY KEY AUTOINCREMENT,
                nama_produk TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS Variasi (
                id_variasi INTEGER PRIMARY KEY AUTOINCREMENT,
                id_produk INTEGER NOT NULL,
                nama_variasi TEXT NOT NULL,
                UNIQUE(id_produk, nama_variasi),
                FOREIGN KEY(id_produk) REFERENCES Produk(id_produk) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS Penjualan_Harian (
                id_penjualan INTEGER PRIMARY KEY AUTOINCREMENT,
                id_variasi INTEGER NOT NULL,
                tanggal TEXT NOT NULL,
                penjualan REAL NOT NULL,
                UNIQUE(id_variasi, tanggal),
                FOREIGN KEY(id_variasi) REFERENCES Variasi(id_variasi) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS Evaluasi_Model (
                id_evaluasi INTEGER PRIMARY KEY AUTOINCREMENT,
                nama_model TEXT NOT NULL,
                periode_training TEXT NOT NULL,
                periode_testing TEXT NOT NULL,
                mae REAL NOT NULL,
                rmse REAL NOT NULL,
                r2 REAL NOT NULL,
                model_terpilih INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS Feature_Importance (
                id_importance INTEGER PRIMARY KEY AUTOINCREMENT,
                id_evaluasi INTEGER NOT NULL,
                nama_fitur TEXT NOT NULL,
                nilai_importance REAL NOT NULL,
                UNIQUE(id_evaluasi, nama_fitur),
                FOREIGN KEY(id_evaluasi) REFERENCES Evaluasi_Model(id_evaluasi) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS Prediksi (
                id_prediksi INTEGER PRIMARY KEY AUTOINCREMENT,
                id_variasi INTEGER NOT NULL,
                id_evaluasi INTEGER NOT NULL,
                tanggal_prediksi TEXT NOT NULL,
                nilai_prediksi REAL NOT NULL,
                FOREIGN KEY(id_variasi) REFERENCES Variasi(id_variasi) ON DELETE CASCADE,
                FOREIGN KEY(id_evaluasi) REFERENCES Evaluasi_Model(id_evaluasi) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS Rekomendasi_Packing (
                id_rekomendasi INTEGER PRIMARY KEY AUTOINCREMENT,
                id_prediksi INTEGER NOT NULL UNIQUE,
                saran_prepacking INTEGER NOT NULL,
                prioritas_packing INTEGER NOT NULL,
                FOREIGN KEY(id_prediksi) REFERENCES Prediksi(id_prediksi) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_penjualan_tanggal ON Penjualan_Harian(tanggal);
            CREATE INDEX IF NOT EXISTS idx_prediksi_tanggal ON Prediksi(tanggal_prediksi);
            CREATE INDEX IF NOT EXISTS idx_prediksi_eval ON Prediksi(id_evaluasi);
            CREATE INDEX IF NOT EXISTS idx_rekomendasi_prioritas ON Rekomendasi_Packing(prioritas_packing);
            """
        )


def reset_db(db_path: Path = DB_PATH):
    if db_path.exists():
        db_path.unlink()
    init_db(db_path)


def insert_pipeline_results(daily_df, evaluations_df, feature_df, testing_pred_df, recommendation_df, db_path: Path = DB_PATH):
    reset_db(db_path)
    with connect(db_path) as conn:
        product_ids = {}
        variation_ids = {}

        for product in daily_df["Nama_Produk"].drop_duplicates().tolist():
            cur = conn.execute("INSERT INTO Produk(nama_produk) VALUES (?)", (product,))
            product_ids[product] = cur.lastrowid

        pairs = daily_df[["Nama_Produk", "Nama_Variasi"]].drop_duplicates()
        for row in pairs.itertuples(index=False):
            cur = conn.execute(
                "INSERT INTO Variasi(id_produk, nama_variasi) VALUES (?, ?)",
                (product_ids[row.Nama_Produk], row.Nama_Variasi),
            )
            variation_ids[(row.Nama_Produk, row.Nama_Variasi)] = cur.lastrowid

        conn.executemany(
            "INSERT INTO Penjualan_Harian(id_variasi, tanggal, penjualan) VALUES (?, ?, ?)",
            [
                (variation_ids[(r.Nama_Produk, r.Nama_Variasi)], str(r.Tanggal.date()), float(r.Penjualan))
                for r in daily_df.itertuples(index=False)
            ],
        )

        eval_ids = {}
        for row in evaluations_df.itertuples(index=False):
            cur = conn.execute(
                """INSERT INTO Evaluasi_Model
                (nama_model, periode_training, periode_testing, mae, rmse, r2, model_terpilih)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (row.Model, row.Periode_Training, row.Periode_Testing, float(row.MAE), float(row.RMSE), float(row.R2), int(row.Model_Terpilih)),
            )
            eval_ids[row.Model] = cur.lastrowid

        conn.executemany(
            "INSERT INTO Feature_Importance(id_evaluasi, nama_fitur, nilai_importance) VALUES (?, ?, ?)",
            [(eval_ids[r.Model], r.Fitur, float(r.Importance)) for r in feature_df.itertuples(index=False)],
        )

        # Simpan prediksi testing kedua model. Rekomendasi hanya untuk model terpilih.
        selected_model = evaluations_df.loc[evaluations_df["Model_Terpilih"] == 1, "Model"].iloc[0]
        selected_mae = float(evaluations_df.loc[evaluations_df["Model"] == selected_model, "MAE"].iloc[0])

        testing_pred_ids = {}
        for r in testing_pred_df.itertuples(index=False):
            cur = conn.execute(
                "INSERT INTO Prediksi(id_variasi, id_evaluasi, tanggal_prediksi, nilai_prediksi) VALUES (?, ?, ?, ?)",
                (variation_ids[(r.Nama_Produk, r.Nama_Variasi)], eval_ids[r.Model], str(r.Tanggal.date()), float(r.Prediksi)),
            )
            testing_pred_ids[(r.Model, r.Nama_Produk, r.Nama_Variasi, str(r.Tanggal.date()))] = cur.lastrowid

        # Historical DSS rows for selected model are provided in recommendation_df with Jenis='Evaluasi Historis'.
        for r in recommendation_df.itertuples(index=False):
            key = (selected_model, r.Nama_Produk, r.Nama_Variasi, str(r.Tanggal.date()))
            pred_id = testing_pred_ids.get(key)
            if pred_id is None:
                cur = conn.execute(
                    "INSERT INTO Prediksi(id_variasi, id_evaluasi, tanggal_prediksi, nilai_prediksi) VALUES (?, ?, ?, ?)",
                    (variation_ids[(r.Nama_Produk, r.Nama_Variasi)], eval_ids[selected_model], str(r.Tanggal.date()), float(r.Prediksi_Penjualan)),
                )
                pred_id = cur.lastrowid
            conn.execute(
                "INSERT OR REPLACE INTO Rekomendasi_Packing(id_prediksi, saran_prepacking, prioritas_packing) VALUES (?, ?, ?)",
                (pred_id, int(r.Saran_PrePacking), int(r.Prioritas_Packing)),
            )

        conn.commit()


def rows_to_dicts(rows: Iterable[sqlite3.Row]):
    return [dict(row) for row in rows]
