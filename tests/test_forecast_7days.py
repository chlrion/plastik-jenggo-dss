"""Smoke/logic tests for 7-day forecasting and incremental Excel uploads.
Run: python -m pytest -q tests/test_forecast_7days.py tests/test_auto_split.py
"""
import numpy as np
import pandas as pd
import pipeline
from pipeline import add_features, forecast_next_days, build_recommendations, load_and_clean_raw_files, split_dataset

class FakeModel:
    def __init__(self):
        self.calls=[]
    def predict(self, X):
        self.calls.append(X.copy())
        return X['Lag_1'].to_numpy() + 1
    def fit(self, *args, **kwargs):
        raise AssertionError('forecast MUST NOT fit model')

def sample_panel(end='2026-09-30', n=18):
    dates = pd.date_range('2026-01-01',end)
    parts=[]
    for i in range(n):
        parts.append(pd.DataFrame({'Tanggal':dates, 'Series_ID':f'P{i:02d}',
             'Nama_Produk':'Produk', 'Nama_Variasi':f'Var{i:02d}',
             'Penjualan': np.full(len(dates), 10+i, dtype=float)}))
    return pd.concat(parts,ignore_index=True)

def test_forecast_7_days_is_recursive_without_retraining():
    daily=sample_panel();old=daily.copy(deep=True);model=FakeModel()
    result=forecast_next_days(daily,model,7)
    assert len(result)==18*7
    assert result.Tanggal.min()==pd.Timestamp('2026-10-01')
    assert result.Tanggal.max()==pd.Timestamp('2026-10-07')
    assert result.groupby('Tanggal').size().eq(18).all()
    assert len(model.calls)==7
    # Each forecast uses previous prediction through Lag_1.
    assert model.calls[1]['Lag_1'].tolist()==(model.calls[0]['Lag_1']+1).tolist()
    assert (daily.Penjualan==old.Penjualan).all(), 'histori asli dimodifikasi'

def test_7day_dss_priority_resets_each_date():
    future=forecast_next_days(sample_panel(),FakeModel())
    test=pd.DataFrame({'Tanggal':pd.date_range('2026-09-01',periods=2),
        'Model':['XGBoost','XGBoost'],'Nama_Produk':['Produk','Produk'],
        'Nama_Variasi':['Var00','Var00'],'Prediksi':[5.,6.]})
    rec = build_recommendations('XGBoost', 3.5, test, future)
    ops=rec.query("Jenis == 'Prediksi Operasional'")
    assert len(ops)==126
    assert (ops.groupby('Tanggal')['Prioritas_Packing'].min()==1).all()
    assert (ops.groupby('Tanggal')['Prioritas_Packing'].max()==18).all()
    history = rec.query("Jenis == 'Evaluasi Historis'")
    assert history["Saran_PrePacking"].tolist() == [7, 8]
    assert ops.groupby("Tanggal").head(1)["Saran_PrePacking"].tolist() == list(range(30, 37))

def test_weekly_or_fortnightly_excel_files_merge_without_duplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "CLEAN_DIR", tmp_path / "output_clean")
    cols=['No. Pesanan','Waktu Pesanan Dibuat','Nama Produk','Nama Variasi','Jumlah']
    a=[['A','2026-11-01 10:00','Produk X','UK 1',2],
       ['B','2026-11-07 09:00','Produk X','UK 2',1]]
    b=[['B','2026-11-07 09:00','Produk X','UK 2',1],
       ['C','2026-11-14 09:00','Produk X','UK 1',3]]
    pd.DataFrame(a,columns=cols).to_excel(tmp_path/'minggu1.xlsx',index=False)
    pd.DataFrame(b,columns=cols).to_excel(tmp_path/'dua_minggu.xlsx',index=False)
    cleaned=load_and_clean_raw_files(raw_dir=tmp_path)
    assert len(cleaned)==3
    assert cleaned['Jumlah'].sum()==6
    assert set(cleaned['No. Pesanan'].tolist())=={'A','B','C'}

def test_auto_split_keeps_last_complete_month_when_weekly_november_arrives():
    df=add_features(sample_panel('2026-11-14'))
    _,train,test,info=split_dataset(df)
    assert info['train_end']=='2026-09-30'
    assert info['test_start']=='2026-10-01'
    assert info['test_end']=='2026-10-31'
    assert len(test)==18*31
