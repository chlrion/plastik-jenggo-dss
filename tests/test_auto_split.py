"""Tes periode split otomatis. Jalankan dari root proyek: pytest -q tests/test_auto_split.py"""
import numpy as np
import pandas as pd
import pytest
from pipeline import add_features, split_dataset


def panel_sintetis(tanggal_akhir, n_seri=18):
    dates = pd.date_range("2026-01-01", tanggal_akhir)
    frames = []
    for i in range(n_seri):
        frames.append(pd.DataFrame({
            "Series_ID": f"SKU-{i:02d}",
            "Tanggal": dates,
            "Penjualan": (np.arange(len(dates)) + i) % 23,
            "Nama_Produk": "Contoh",
            "Nama_Variasi": f"Var-{i:02d}",
        }))
    return add_features(pd.concat(frames, ignore_index=True))


@pytest.mark.parametrize("end,train_end,test_start,test_end,test_rows", [
    ("2026-07-31", "2026-06-30", "2026-07-01", "2026-07-31", 558),
    ("2026-10-30", "2026-08-31", "2026-09-01", "2026-09-30", 540),
    ("2026-10-31", "2026-09-30", "2026-10-01", "2026-10-31", 558),
    ("2026-11-20", "2026-09-30", "2026-10-01", "2026-10-31", 558),
])
def test_akhir_bulan_otomatis(end, train_end, test_start, test_end, test_rows):
    ml, train, test, info = split_dataset(panel_sintetis(end))
    assert info["train_end"] == train_end
    assert info["test_start"] == test_start
    assert info["test_end"] == test_end
    assert len(test) == test_rows
    assert len(train) + len(test) <= len(ml)
    assert train["Tanggal"].max() < test["Tanggal"].min()


def test_training_tidak_cukup_ditolak():
    df = panel_sintetis("2026-02-28")
    with pytest.raises(ValueError, match="Training hanya"):
        split_dataset(df)
