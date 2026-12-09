import json
import math
import shutil
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import ParameterGrid
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from xgboost import XGBRegressor

from config import (
    ALPHA_BUFFER, CLEAN_DIR, FEATURE_COLUMNS, MODELS_DIR, OUTPUT_DIR, PROCESSED_DIR,
    RANDOM_STATE, RAW_DIR, REQUIRED_COLUMNS, RESEARCH_PRODUCTS, TARGET_COLUMN,
    MIN_TRAIN_DAYS, FORECAST_DAYS,
)
from database import insert_pipeline_results
from utils import normalize_spaces, normalize_text, set_state, write_json


def _normalize_variation(v):
    return normalize_text(v).replace(" ", "")


def _model_factory(name: str):
    if name == "XGBoost":
        return XGBRegressor(
            objective="reg:squarederror",
            n_estimators=300,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.9,
            colsample_bytree=0.9,
            reg_lambda=1.0,
            random_state=RANDOM_STATE,
            n_jobs=4,
        )
    if name == "Random Forest":
        return RandomForestRegressor(
            n_estimators=400,
            min_samples_leaf=2,
            max_features=0.8,
            random_state=RANDOM_STATE,
            n_jobs=-1,
        )
    raise ValueError(f"Model tidak dikenal: {name}")


def clean_raw_file(path: Path) -> pd.DataFrame:
    if path.name.startswith("~$"):
        return pd.DataFrame(columns=REQUIRED_COLUMNS + ["Tanggal"])
    if path.suffix.lower() not in {".xlsx", ".xls"}:
        raise ValueError(f"Format file tidak didukung: {path.name}")

    df = pd.read_excel(path)
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"{path.name}: kolom wajib tidak ditemukan: {', '.join(missing)}")

    df = df[REQUIRED_COLUMNS].copy()
    df["No. Pesanan"] = df["No. Pesanan"].astype("string").str.strip()
    df["Nama Produk"] = df["Nama Produk"].apply(normalize_spaces)
    df["Nama Variasi"] = df["Nama Variasi"].apply(normalize_spaces)
    df["Waktu Pesanan Dibuat"] = pd.to_datetime(df["Waktu Pesanan Dibuat"], errors="coerce")
    df["Jumlah"] = pd.to_numeric(df["Jumlah"], errors="coerce")
    df = df.dropna(subset=["Waktu Pesanan Dibuat", "Nama Produk", "Jumlah"]).copy()
    df["Nama Variasi"] = df["Nama Variasi"].fillna("Tanpa Variasi")
    df = df[df["Jumlah"] >= 0].copy()
    df = df.drop_duplicates().copy()
    df["Tanggal"] = df["Waktu Pesanan Dibuat"].dt.normalize()
    return df


def load_and_clean_raw_files(raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    paths = sorted([p for p in raw_dir.iterdir() if p.suffix.lower() in {".xlsx", ".xls"} and not p.name.startswith("~$")])
    if not paths:
        raise ValueError("Belum ada file Excel raw. Upload file transaksi Shopee terlebih dahulu.")

    parts = []
    for p in paths:
        part = clean_raw_file(p)
        if not part.empty:
            parts.append(part)
    if not parts:
        raise ValueError("Tidak ada data valid yang dapat diproses dari file upload.")

    df = pd.concat(parts, ignore_index=True)
    df = df.drop_duplicates().sort_values("Waktu Pesanan Dibuat").reset_index(drop=True)
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(CLEAN_DIR / "transaksi_bersih_gabungan.csv", index=False)
    df.to_excel(CLEAN_DIR / "transaksi_bersih_gabungan.xlsx", index=False)
    return df


def _build_research_lookup():
    lookup = []
    for product in RESEARCH_PRODUCTS:
        product_norms = {normalize_text(x) for x in product["product_names"]}
        for proposal_label, aliases in product["variations"]:
            alias_norms = {_normalize_variation(a) for a in aliases}
            lookup.append((product["short_name"], product_norms, proposal_label, alias_norms))
    return lookup


def select_research_transactions(df: pd.DataFrame):
    lookup = _build_research_lookup()
    out = []
    warnings = []

    df = df.copy()
    df["_product_norm"] = df["Nama Produk"].apply(normalize_text)
    df["_variation_norm"] = df["Nama Variasi"].apply(_normalize_variation)

    for short_name, product_norms, proposal_label, alias_norms in lookup:
        subset = df[df["_product_norm"].isin(product_norms) & df["_variation_norm"].isin(alias_norms)].copy()
        if subset.empty:
            raise ValueError(
                f"Kombinasi penelitian tidak ditemukan: {short_name} - {proposal_label}. "
                "Periksa nama produk/variasi pada file Excel; sistem tidak melakukan fuzzy matching."
            )
        actual_values = sorted(subset["Nama Variasi"].astype(str).unique().tolist())
        if normalize_text(proposal_label).replace(" ", "") not in {normalize_text(v).replace(" ", "") for v in actual_values}:
            warnings.append(
                f"{short_name} {proposal_label}: data memakai alias {', '.join(actual_values)}. "
                "Alias diterima secara eksplisit, bukan fuzzy matching."
            )
        subset["Nama_Produk"] = short_name
        # Untuk integritas data, label output mengikuti variasi aktual yang ditemukan.
        subset["Nama_Variasi"] = subset["Nama Variasi"].apply(normalize_text)
        subset["Series_ID"] = subset["Nama_Produk"] + " | " + subset["Nama_Variasi"]
        out.append(subset)

    selected = pd.concat(out, ignore_index=True)
    # Pastikan tepat 18 seri.
    if selected["Series_ID"].nunique() != 18:
        raise ValueError(f"Hasil seleksi menghasilkan {selected['Series_ID'].nunique()} seri, seharusnya 18.")
    return selected, warnings


def make_daily_panel(selected: pd.DataFrame, end_date=None) -> pd.DataFrame:
    daily = (
        selected.groupby(["Nama_Produk", "Nama_Variasi", "Series_ID", "Tanggal"], as_index=False)["Jumlah"]
        .sum()
        .rename(columns={"Jumlah": "Penjualan"})
    )
    min_date = selected["Tanggal"].min()
    max_date = selected["Tanggal"].max()
    # Jika pada tanggal terakhir hanya produk di luar 18 variasi yang terjual,
    # gunakan tanggal terakhir dari seluruh transaksi untuk zero-filling panel.
    if end_date is not None:
        max_date = max(max_date, pd.Timestamp(end_date).normalize())
    all_dates = pd.date_range(min_date, max_date, freq="D")

    panels = []
    for (prod, var, series_id), group in daily.groupby(["Nama_Produk", "Nama_Variasi", "Series_ID"], sort=False):
        g = group.set_index("Tanggal").reindex(all_dates)
        g["Nama_Produk"] = prod
        g["Nama_Variasi"] = var
        g["Series_ID"] = series_id
        g["Penjualan"] = g["Penjualan"].fillna(0.0)
        g.index.name = "Tanggal"
        panels.append(g.reset_index()[["Nama_Produk", "Nama_Variasi", "Series_ID", "Tanggal", "Penjualan"]])
    result = pd.concat(panels, ignore_index=True)
    return result.sort_values(["Nama_Produk", "Nama_Variasi", "Tanggal"]).reset_index(drop=True)


def add_features(daily: pd.DataFrame) -> pd.DataFrame:
    df = daily.copy().sort_values(["Series_ID", "Tanggal"])
    df["Day"] = df["Tanggal"].dt.dayofweek
    for lag in [1, 2, 3, 7, 14]:
        df[f"Lag_{lag}"] = df.groupby("Series_ID")["Penjualan"].shift(lag)
    # Leakage guard: rolling selalu dimulai dari t-1, bukan target t.
    df["Rolling_7"] = df.groupby("Series_ID")["Penjualan"].transform(lambda s: s.shift(1).rolling(7, min_periods=7).mean())
    df["Rolling_14"] = df.groupby("Series_ID")["Penjualan"].transform(lambda s: s.shift(1).rolling(14, min_periods=14).mean())
    return df


def split_dataset(feature_df: pd.DataFrame):
    """Pisahkan data secara kronologis memakai 1 bulan kalender penuh terakhir.

    Contoh: data sampai 31 Oktober -> test 1-31 Oktober, train sampai 30 September.
    Jika baru sampai 30 Oktober -> test September (bulan terakhir yang lengkap).
    Semua tanggal tanpa transaksi per seri telah diisi 0 oleh make_daily_panel().
    """
    ml = feature_df.dropna(subset=FEATURE_COLUMNS).copy()
    if ml.empty:
        raise ValueError("Dataset setelah feature engineering kosong.")

    ml["Tanggal"] = pd.to_datetime(ml["Tanggal"]).dt.normalize()
    latest = ml["Tanggal"].max()
    latest_month = latest.to_period("M")

    # Bulan berjalan dipakai jika mencapai tanggal terakhir bulan tersebut.
    # Untuk bulan parsial, mundur satu bulan agar evaluasi tetap mencakup 1 bulan penuh.
    test_month = latest_month if latest.is_month_end else latest_month - 1
    test_start = test_month.start_time.normalize()
    test_end = test_month.end_time.normalize()

    train = ml[ml["Tanggal"] < test_start].copy()
    test = ml[ml["Tanggal"].between(test_start, test_end)].copy()

    if train.empty or test.empty:
        raise ValueError(
            "Data training/testing tidak cukup. Upload histori beberapa bulan "
            "dan data sampai akhir bulan testing."
        )

    n_train_days = train["Tanggal"].nunique()
    if n_train_days < MIN_TRAIN_DAYS:
        raise ValueError(
            f"Training hanya {n_train_days} hari setelah feature engineering; "
            f"dibutuhkan minimal {MIN_TRAIN_DAYS} hari untuk validasi 30 hari."
        )

    expected_days = test_month.days_in_month
    counts = test.groupby("Series_ID")["Tanggal"].nunique()
    if (len(counts) != ml["Series_ID"].nunique()) or not (counts == expected_days).all():
        raise ValueError(
            f"Testing {test_month} belum lengkap untuk semua variasi. "
            "Periksa pembentukan panel kalender harian dan file transaksi."
        )

    split_info = {
        "train_start": str(train["Tanggal"].min().date()),
        "train_end": str(train["Tanggal"].max().date()),
        "test_start": str(test_start.date()),
        "test_end": str(test_end.date()),
        "test_month": str(test_month),
        "latest_data_date": str(latest.date()),
        "latest_month_complete": bool(latest.is_month_end),
    }
    return ml, train, test, split_info


def tune_model(name, train, trial_sink=None):
    # Validasi menggunakan 30 hari terakhir dari periode training.
    validation_start = (
        train["Tanggal"].max() - pd.Timedelta(days=29)
    )

    fit_data = train[
        train["Tanggal"] < validation_start
    ].copy()

    val_data = train[
        train["Tanggal"] >= validation_start
    ].copy()

    if fit_data.empty or val_data.empty:
        raise ValueError("Data training/validasi tidak mencukupi.")

    X_fit = fit_data[FEATURE_COLUMNS]
    y_fit = fit_data[TARGET_COLUMN]

    X_val = val_data[FEATURE_COLUMNS]
    y_val = val_data[TARGET_COLUMN]

    if name == "XGBoost":
        param_grid = {
            "n_estimators": [200, 300, 500],
            "max_depth": [2, 4, 6],
            "learning_rate": [0.02, 0.03, 0.05, 0.07, 0.10],
            "min_child_weight": [1, 3, 5],
        }
    else:
        param_grid = {
            "n_estimators": [200, 400],
            "max_depth": [None, 10, 20],
            "min_samples_leaf": [1, 2, 4],
            "max_features": [0.7, 0.8, 1.0],
            "min_samples_split": [2, 5],
        }

    best_params = None
    best_mae = float("inf")

    for trial_no, params in enumerate(ParameterGrid(param_grid), start=1):
        model = _model_factory(name)
        model.set_params(**params)
        model.fit(X_fit, y_fit)

        predictions = model.predict(X_val)
        mae = mean_absolute_error(y_val, predictions)
        if trial_sink is not None:
            trial_sink.append({
                "Model": name,
                "No_Percobaan": trial_no,
                "Tanggal_Training_Tuning_Awal": str(fit_data["Tanggal"].min().date()),
                "Tanggal_Training_Tuning_Akhir": str(fit_data["Tanggal"].max().date()),
                "Tanggal_Validasi_Awal": str(val_data["Tanggal"].min().date()),
                "Tanggal_Validasi_Akhir": str(val_data["Tanggal"].max().date()),
                "Jumlah_Training": len(fit_data),
                "Jumlah_Validasi": len(val_data),
                "n_estimators": params.get("n_estimators", ""),
                "max_depth": params.get("max_depth", ""),
                "learning_rate": params.get("learning_rate", ""),
                "min_child_weight": params.get("min_child_weight", ""),
                "min_samples_leaf": params.get("min_samples_leaf", ""),
                "max_features": params.get("max_features", ""),
                "MAE_Validasi": float(mae),
                "RMSE_Validasi": float(math.sqrt(mean_squared_error(y_val, predictions))),
                "R2_Validasi": float(r2_score(y_val, predictions)),
                "Asal": "PROSES_DATA_AKTUAL",
            })

        if mae < best_mae:
            best_mae = mae
            best_params = params.copy()

    print(f"{name} - parameter terbaik: {best_params}")
    print(f"{name} - validation MAE: {best_mae:.4f}")

    return best_params

def evaluate_models(train: pd.DataFrame, test: pd.DataFrame, trial_sink=None):
    X_train, y_train = train[FEATURE_COLUMNS], train[TARGET_COLUMN]
    X_test, y_test = test[FEATURE_COLUMNS], test[TARGET_COLUMN]
    eval_rows = []
    pred_rows = []
    fi_rows = []
    models = {}

    for model_name in ["XGBoost", "Random Forest"]:
        best_params = tune_model(model_name, train, trial_sink=trial_sink)
        model = _model_factory(model_name)
        model.set_params(**best_params)
        model.fit(X_train, y_train)
        pred = model.predict(X_test)
        mae = mean_absolute_error(y_test, pred)
        rmse = math.sqrt(mean_squared_error(y_test, pred))
        r2 = r2_score(y_test, pred)
        eval_rows.append({
            "Model": model_name,
            "Periode_Training": f"{train['Tanggal'].min():%Y-%m-%d} s.d. {train['Tanggal'].max():%Y-%m-%d}",
            "Periode_Testing": f"{test['Tanggal'].min():%Y-%m-%d} s.d. {test['Tanggal'].max():%Y-%m-%d}",
            "MAE": mae,
            "RMSE": rmse,
            "R2": r2,
        })
        for base, yhat in zip(test.itertuples(index=False), pred):
            pred_rows.append({
                "Model": model_name,
                "Nama_Produk": base.Nama_Produk,
                "Nama_Variasi": base.Nama_Variasi,
                "Series_ID": base.Series_ID,
                "Tanggal": base.Tanggal,
                "Aktual": float(base.Penjualan),
                "Prediksi": float(yhat),
            })
        importances = getattr(model, "feature_importances_", np.zeros(len(FEATURE_COLUMNS)))
        for feature, value in zip(FEATURE_COLUMNS, importances):
            fi_rows.append({"Model": model_name, "Fitur": feature, "Importance": float(value)})
        models[model_name] = model

    eval_df = pd.DataFrame(eval_rows).sort_values(["MAE", "RMSE", "R2"], ascending=[True, True, False]).reset_index(drop=True)
    selected = eval_df.iloc[0]["Model"]
    eval_df["Model_Terpilih"] = (eval_df["Model"] == selected).astype(int)
    return eval_df, pd.DataFrame(pred_rows), pd.DataFrame(fi_rows), models, selected


def _features_for_next_day(daily: pd.DataFrame) -> pd.DataFrame:
    rows = []
    next_date = daily["Tanggal"].max() + pd.Timedelta(days=1)
    for series_id, g in daily.groupby("Series_ID"):
        g = g.sort_values("Tanggal")
        if len(g) < 14:
            raise ValueError(f"Histori kurang dari 14 hari untuk seri {series_id}")
        sales = g["Penjualan"].astype(float)
        last = g.iloc[-1]
        rows.append({
            "Nama_Produk": last["Nama_Produk"],
            "Nama_Variasi": last["Nama_Variasi"],
            "Series_ID": series_id,
            "Tanggal": next_date,
            "Day": next_date.dayofweek,
            "Lag_1": sales.iloc[-1],
            "Lag_2": sales.iloc[-2],
            "Lag_3": sales.iloc[-3],
            "Lag_7": sales.iloc[-7],
            "Lag_14": sales.iloc[-14],
            "Rolling_7": sales.iloc[-7:].mean(),
            "Rolling_14": sales.iloc[-14:].mean(),
        })
    return pd.DataFrame(rows)


def forecast_next_days(daily: pd.DataFrame, model, horizon: int = FORECAST_DAYS) -> pd.DataFrame:
    """Recursive 7-hari tanpa memasukkan prediksi ke data training.

    Setiap hari: bentuk 8 fitur dari histori aktual + prediksi sebelumnya,
    predict (bukan fit), lalu tambahkan ke panel sementara saja.
    """
    if not 1 <= horizon <= 31:
        raise ValueError("Horizon harus 1 sampai 31 hari.")
    work = daily.copy()
    outputs = []
    series_count = daily["Series_ID"].nunique()

    for _ in range(horizon):
        feature_rows = _features_for_next_day(work)
        prediction = np.maximum(0.0, model.predict(feature_rows[FEATURE_COLUMNS]).astype(float))
        day_rows = feature_rows[["Nama_Produk", "Nama_Variasi", "Series_ID", "Tanggal"]].copy()
        day_rows["Prediksi_Penjualan"] = prediction
        outputs.append(day_rows)

        # Prediksi dipakai HANYA sebagai histori sementara untuk lag/rolling
        # langkah selanjutnya, tidak menjadi sampel latihan model.
        new_history = day_rows.rename(columns={"Prediksi_Penjualan": "Penjualan"})
        work = pd.concat([work, new_history], ignore_index=True)

    out = pd.concat(outputs, ignore_index=True)
    assert len(out) == horizon * series_count, "Jumlah prediksi tidak sesuai horizon x variasi."
    return out


def build_recommendations(
    selected_model_name: str,
    selected_mae: float,
    testing_pred: pd.DataFrame,
    next_pred: pd.DataFrame,
) -> pd.DataFrame:
    selected_test = testing_pred[testing_pred["Model"] == selected_model_name].copy()
    selected_test = selected_test.rename(columns={"Prediksi": "Prediksi_Penjualan"})
    buffer = ALPHA_BUFFER * selected_mae
    chunks = []

    # Penomoran prioritas selalu direset per tanggal, baik testing maupun masa depan.
    for jenis, source in [("Evaluasi Historis", selected_test), ("Prediksi Operasional", next_pred)]:
        for _, day in source.groupby("Tanggal", sort=True):
            day = day.copy()
            day["Saran_PrePacking"] = np.ceil(
                np.maximum(0, day["Prediksi_Penjualan"] + buffer)
            ).astype(int)
            day = day.sort_values(
                ["Saran_PrePacking", "Prediksi_Penjualan"], ascending=[False, False]
            ).reset_index(drop=True)
            day["Prioritas_Packing"] = np.arange(1, len(day) + 1)
            day["Jenis"] = jenis
            chunks.append(day[[
                "Tanggal", "Nama_Produk", "Nama_Variasi", "Prediksi_Penjualan",
                "Saran_PrePacking", "Prioritas_Packing", "Jenis",
            ]])

    return pd.concat(chunks, ignore_index=True)


def run_pipeline_from_clean_dataframe(clean_df: pd.DataFrame, *, update_status: bool = False):
    if update_status:
        set_state(status="processing", progress=15, stage="Seleksi 18 produk-variasi", message="Menyeleksi ruang lingkup penelitian...")
    selected, warnings = select_research_transactions(clean_df)
    daily = make_daily_panel(selected, end_date=clean_df["Tanggal"].max())
    features = add_features(daily)
    ml, train, test, split_info = split_dataset(features)

    if update_status:
        set_state(progress=55, stage="Training model", message="Melatih XGBoost dan Random Forest...")
    evaluations, testing_pred, feature_importance, eval_models, selected_model_name = evaluate_models(
        train, test
    )
    selected_mae = float(evaluations.loc[evaluations["Model"] == selected_model_name, "MAE"].iloc[0])

    # Simpan model evaluasi sebelum refit agar hasil testing tetap sah.
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(eval_models["XGBoost"], MODELS_DIR / "xgboost_evaluation.joblib")
    joblib.dump(eval_models["Random Forest"], MODELS_DIR / "random_forest_evaluation.joblib")

    if update_status:
        set_state(progress=72, stage="Prediksi operasional", message=f"Refit model dan membuat prediksi {FORECAST_DAYS} hari...")

    operational_model = _model_factory(selected_model_name)
    operational_model.fit(ml[FEATURE_COLUMNS], ml[TARGET_COLUMN])
    joblib.dump(operational_model, MODELS_DIR / "selected_operational_model.joblib")

    next_pred = forecast_next_days(daily, operational_model, horizon=FORECAST_DAYS)

    recommendations = build_recommendations(selected_model_name, selected_mae, testing_pred, next_pred)

    # Output files.
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    daily.to_csv(PROCESSED_DIR / "penjualan_harian.csv", index=False)
    features.to_csv(PROCESSED_DIR / "dataset_full.csv", index=False)
    ml.to_csv(PROCESSED_DIR / "dataset_ml.csv", index=False)
    evaluations.to_csv(OUTPUT_DIR / "evaluasi_model.csv", index=False)
    feature_importance.to_csv(OUTPUT_DIR / "feature_importance.csv", index=False)
    testing_pred.to_csv(OUTPUT_DIR / "prediksi_testing.csv", index=False)
    next_pred.to_csv(OUTPUT_DIR / "prediksi_operasional.csv", index=False)
    recommendations.to_csv(OUTPUT_DIR / "rekomendasi_packing.csv", index=False)

    insert_pipeline_results(daily, evaluations, feature_importance, testing_pred, recommendations)

    metadata = {
        "selected_model": selected_model_name,
        "alpha": ALPHA_BUFFER,
        "data_start": str(daily["Tanggal"].min().date()),
        "data_end": str(daily["Tanggal"].max().date()),
        "prediction_date": str(next_pred["Tanggal"].min().date()),
        "forecast_start": str(next_pred["Tanggal"].min().date()),
        "forecast_end": str(next_pred["Tanggal"].max().date()),
        "forecast_days": FORECAST_DAYS,
        "n_series": int(daily["Series_ID"].nunique()),
        "n_daily_rows": int(len(daily)),
        "n_ml_rows": int(len(ml)),
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        **split_info,
        "warnings": warnings,
    }
    write_json(OUTPUT_DIR / "metadata.json", metadata)
    return {
        "metadata": metadata,
        "evaluations": evaluations,
        "feature_importance": feature_importance,
        "testing_predictions": testing_pred,
        "recommendations": recommendations,
    }


def run_pipeline():
    try:
        set_state(status="processing", progress=5, stage="Membaca file", message="Membaca dan memvalidasi file Excel...")
        clean_df = load_and_clean_raw_files()
        set_state(progress=12, stage="Data cleansing", message=f"Data cleansing selesai: {len(clean_df):,} baris bersih.")
        result = run_pipeline_from_clean_dataframe(clean_df, update_status=True)
        set_state(status="success", progress=100, stage="Selesai", message="Pipeline selesai. Dashboard siap digunakan.", error=None)
        return result
    except Exception as exc:
        set_state(status="error", progress=0, stage="Error", message="Proses gagal.", error=str(exc))
        raise
