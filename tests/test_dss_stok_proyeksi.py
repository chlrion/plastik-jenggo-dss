"""Tes unit simulasi stok berantai; penjualan aktual masa depan tidak dipakai."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inventory_dss import compute_stock_projection, stock_key


def test_roll_forward_and_raw_cap():
    rows = [dict(tanggal=f'2026-11-0{i}', nama_produk='Kresek Hitam',
                 nama_variasi='UK 17X33CM', prediksi_penjualan=d)
            for i, d in [(1, 12), (2, 10), (3, 9)]]
    # 9 kg = 30 pack berukuran 300 gram.
    stock = {'as_of': '2026-10-31', 'items': {
        stock_key('Kresek Hitam', 'UK 17X33CM'): {
            'ready_packs': 0, 'raw_kg': 9, 'weight_g': 300,
        }
    }}
    result = compute_stock_projection(rows, mae=8, inventory=stock, as_of='2026-10-31')
    assert [x['saran_prepacking'] for x in result] == [16, 10, 4]
    assert [x['stok_awal_proyeksi'] for x in result] == [0, 4, 4]
    assert [x['stok_akhir_proyeksi'] for x in result] == [4, 4, 0]
    assert [x['stok_los_akhir_pack'] for x in result] == [14, 4, 0]
    assert result[2]['kekurangan_proyeksi'] == 1


def test_no_stock_is_unknown_not_zero():
    row = [{'tanggal': '2026-11-01', 'nama_produk': 'Kresek Hitam',
            'nama_variasi': 'UK17', 'prediksi_penjualan': 12}]
    r = compute_stock_projection(row, 8, {'as_of': None, 'items': {}}, '2026-10-31')[0]
    assert r['saran_prepacking'] is None
    assert r['stok_akhir_proyeksi'] is None


def test_asof_mismatch_prevents_stale_stock():
    row = [{'tanggal': '2026-11-08', 'nama_produk': 'Kresek Hitam',
            'nama_variasi': 'UK17', 'prediksi_penjualan': 12}]
    stale = {'as_of': '2026-10-31', 'items': {stock_key('Kresek Hitam','UK17'):
             {'ready_packs': 40, 'raw_kg': 1, 'weight_g': 300}}}
    r = compute_stock_projection(row, 8, stale, '2026-11-07')[0]
    assert r['saran_prepacking'] is None


def test_30_minus_predicted_12_equals_18_next_day_start():
    rows = [dict(tanggal=f'2026-11-0{i}',nama_produk='Kresek Hitam',
                 nama_variasi='UK17',prediksi_penjualan=d)
            for i,d in [(1,12),(2,10)]]
    snapshot={'as_of':'2026-10-31','items':{
        stock_key('Kresek Hitam','UK17'):{'ready_packs':30,'raw_kg':9,'weight_g':300}
    }}
    result=compute_stock_projection(rows,mae=8,inventory=snapshot,as_of='2026-10-31')
    assert result[0]['saran_prepacking']==0
    assert result[0]['stok_akhir_proyeksi']==18
    assert result[1]['stok_awal_proyeksi']==18
