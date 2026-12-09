"""Aktual manual mengganti prediksi hanya pada tanggal yang diisi; tidak melatih model."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import actual_dss
import inventory_dss
from inventory_dss import compute_stock_projection, stock_key

PRODUCT = 'Kresek Hitam'
VARIATION = 'UK 17X33CM'
KEY = stock_key(PRODUCT, VARIATION)
AS_OF = '2026-10-31'
DATES = {'2026-11-01', '2026-11-02', '2026-11-03'}
ROWS = [dict(tanggal=f'2026-11-0{day}', nama_produk=PRODUCT,
             nama_variasi=VARIATION, prediksi_penjualan=forecast)
        for day, forecast in [(1, 12), (2, 10), (3, 9)]]
SNAPSHOT = {'as_of': AS_OF, 'items': {KEY: {
    'ready_packs': 30, 'raw_kg': 9, 'weight_g': 300}}}


def test_fallback_without_actual_uses_prediction():
    result = compute_stock_projection(ROWS, 8, SNAPSHOT, AS_OF)
    assert result[0]['stok_akhir_proyeksi'] == 18
    assert result[1]['stok_awal_proyeksi'] == 18
    assert result[0]['sumber_penjualan'] == 'Prediksi (fallback)'


def test_actual_override_used_next_day_only_and_zero_is_valid():
    actual = {'as_of': AS_OF, 'items': {KEY: {
        '2026-11-01': 5, '2026-11-02': 0}}}
    result = compute_stock_projection(ROWS, 8, SNAPSHOT, AS_OF, actual)
    assert [r['penjualan_digunakan'] for r in result] == [5, 0, 9]
    assert [r['sumber_penjualan'] for r in result] == [
        'Aktual manual', 'Aktual manual', 'Prediksi (fallback)']
    assert result[0]['stok_akhir_proyeksi'] == 25
    assert result[1]['stok_awal_proyeksi'] == 25
    assert result[1]['stok_akhir_proyeksi'] == 25
    assert result[2]['stok_awal_proyeksi'] == 25
    assert result[2]['stok_akhir_proyeksi'] == 16


def test_actual_above_available_counts_shortfall_and_raw_stock_rolls():
    stock = {'as_of': AS_OF, 'items': {KEY: {
        'ready_packs': 0, 'raw_kg': 3, 'weight_g': 300}}}
    override = {'as_of': AS_OF, 'items': {KEY: {'2026-11-01': 18}}}
    result = compute_stock_projection(ROWS[:2], 8, stock, AS_OF, override)
    assert result[0]['saran_prepacking'] == 10
    assert result[0]['kekurangan_proyeksi'] == 8
    assert result[1]['stok_los_awal_pack'] == 0
    assert result[1]['saran_prepacking'] == 0


def test_stale_actual_never_used():
    actual = {'as_of': '2026-10-30', 'items': {KEY: {'2026-11-01': 99}}}
    result = compute_stock_projection(ROWS[:1], 8, SNAPSHOT, AS_OF, actual)
    assert result[0]['penjualan_digunakan'] == 12
    assert result[0]['sumber_penjualan'] == 'Prediksi (fallback)'


def test_actual_storage_saves_other_skus_and_can_clear(monkeypatch, tmp_path):
    monkeypatch.setattr(actual_dss, 'ACTUAL_PATH', tmp_path / 'manual.json')
    other = stock_key('Kresek Merah', VARIATION)
    known = {KEY, other}
    result = actual_dss.save_actual_sales(AS_OF, PRODUCT, VARIATION,
        [{'date':'2026-11-01','actual_packs':0},
         {'date':'2026-11-02','actual_packs':15}], known, DATES)
    assert result['items'][KEY] == {'2026-11-01': 0, '2026-11-02': 15}
    result = actual_dss.save_actual_sales(AS_OF, 'Kresek Merah', VARIATION,
        [{'date':'2026-11-03','actual_packs':4}], known, DATES)
    assert KEY in result['items'] and other in result['items']
    result = actual_dss.save_actual_sales(AS_OF, PRODUCT, VARIATION,
        [{'date':'2026-11-01','actual_packs':''}], known, DATES)
    assert result['items'][KEY] == {'2026-11-02': 15}
    with pytest.raises(ValueError):
        actual_dss.save_actual_sales(AS_OF, PRODUCT, VARIATION,
            [{'date':'2026-11-01','actual_packs':-1}],known,DATES)
    with pytest.raises(ValueError):
        actual_dss.save_actual_sales(AS_OF, PRODUCT, VARIATION,
            [{'date':'2026-11-10','actual_packs':1}],known,DATES)
    with pytest.raises(ValueError):
        actual_dss.save_actual_sales(AS_OF, PRODUCT, VARIATION,
            [{'date':'2026-11-01','actual_packs':2.5}],known,DATES)


def test_api_endpoints_without_mutating_original_files(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app import app
    monkeypatch.setattr(actual_dss, 'ACTUAL_PATH', tmp_path / 'actual_ui_test.json')
    monkeypatch.setattr(inventory_dss, 'INVENTORY_PATH', tmp_path / 'inventory_ui_test.json')
    client = TestClient(app)
    dates_response = client.get('/api/dss-actuals')
    if dates_response.status_code == 409 and dates_response.json().get('detail') == 'Data belum selesai diproses':
        pytest.skip('Memerlukan data yang sudah diproses untuk pengujian API terintegrasi')
    assert dates_response.status_code == 200, dates_response.text
    parsed = dates_response.json()
    assert len(parsed['rows']) >= 7
    assert all(x['actual_packs'] is None for x in parsed['rows'])
    first = parsed['rows'][0]
    product, variation = first['product'], first['variation']
    date = first['tanggal']
    skus = client.get('/api/dss-stock').json()
    inventory_payload = {'items': [
        {'product':r['product'], 'variation':r['variation'],
         'ready_packs':30 if (r['product'],r['variation']) == (product,variation) else '',
         'raw_kg':9 if (r['product'],r['variation']) == (product,variation) else '',
         'weight_g':r['weight_g']}
        for r in skus['rows']
    ]}
    assert client.post('/api/dss-stock', json=inventory_payload).status_code == 200
    days = [{'date':r['tanggal'],'actual_packs':(0 if r['tanggal']==date else None)}
            for r in parsed['rows'] if (r['product'],r['variation']) == (product,variation)]
    response = client.post('/api/dss-actuals', json={
        'product':product, 'variation':variation, 'days':days})
    assert response.status_code == 200, response.text
    refreshed = client.get('/api/dss-actuals').json()
    assert next(r for r in refreshed['rows'] if r['product']==product and r['variation']==variation and r['tanggal']==date)['actual_packs'] == 0
    prediction = client.get('/api/predictions',params={'date':date, 'product':product, 'variation':variation})
    assert prediction.status_code==200
    row = prediction.json()[0]
    assert row['sumber_penjualan']=='Aktual manual'
    assert row['penjualan_digunakan']==0
    assert row['stok_awal_proyeksi']==30
    assert row['stok_akhir_proyeksi']==30
    day_2 = sorted(r['tanggal'] for r in parsed['rows'] if r['product']==product and r['variation']==variation)[1]
    row2 = client.get('/api/predictions',params={'date':day_2,'product':product,'variation':variation}).json()[0]
    assert row2['sumber_penjualan']=='Prediksi (fallback)'
    assert row2['stok_awal_proyeksi']==30
    assert len(client.get('/api/owner-priority',params={'date':date}).json())<=5
    # Validasi respons 400, bukan mengubah data yang sudah tersimpan.
    bad = client.post('/api/dss-actuals',json={'product':product,'variation':variation,
         'days':[{'date':date,'actual_packs':-2}]})
    assert bad.status_code == 400
