"""Pencatatan penjualan aktual manual *untuk simulasi DSS saja*.

Tidak mengubah dataset Shopee, evaluasi model, atau stok fisik. Nilai kosong
berarti tidak diketahui sehingga simulasi memakai prediksi; nilai 0 adalah
penjualan aktual nol yang sengaja dicatat pengguna.
"""
import json
import os
import threading
from datetime import date, datetime

from config import DATA_DIR
from inventory_dss import stock_key

ACTUAL_PATH = DATA_DIR / 'penjualan_aktual_dss.json'
_LOCK = threading.Lock()


def load_actual_sales() -> dict:
    if not ACTUAL_PATH.exists():
        return {'as_of': None, 'updated_at': None, 'items': {}}
    try:
        data = json.loads(ACTUAL_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError('File penjualan aktual DSS tidak bisa dibaca. Periksa data/penjualan_aktual_dss.json') from exc
    if not isinstance(data, dict) or not isinstance(data.get('items'), dict):
        raise ValueError('Format file penjualan aktual DSS tidak valid')
    return data


def save_actual_sales(as_of: str, product: str, variation: str,
                      days: list[dict], valid_skus: set[str], valid_dates: set[str]) -> dict:
    """Ganti catatan 1 SKU saja; jangan hilangkan input aktual SKU lainnya."""
    key = stock_key(product, variation)
    if key not in valid_skus:
        raise ValueError(f'Produk-variasi tidak ada dalam dataset: {key}')
    if not isinstance(days, list) or not days:
        raise ValueError('Daftar tanggal wajib diisi')
    submitted = {}
    for day in days:
        if not isinstance(day, dict):
            raise ValueError('Format baris penjualan aktual tidak valid')
        dt = str(day.get('date') or '')
        try:
            date.fromisoformat(dt)
        except ValueError as exc:
            raise ValueError(f'Tanggal tidak valid: {dt}') from exc
        if dt not in valid_dates:
            raise ValueError(f'Tanggal bukan rentang prediksi operasional: {dt}')
        if dt in submitted:
            raise ValueError(f'Tanggal duplikat: {dt}')
        value = day.get('actual_packs')
        if value is None or value == '':
            submitted[dt] = None  # hapus override supaya memakai prediksi
        else:
            if isinstance(value, bool):
                raise ValueError(f'Penjualan {dt} harus bilangan bulat tidak negatif')
            try:
                number = float(value)
            except (ValueError, TypeError) as exc:
                raise ValueError(f'Penjualan {dt} bukan angka') from exc
            if not number.is_integer() or not 0 <= number <= 100000000:
                raise ValueError(f'Penjualan {dt} harus bilangan bulat tidak negatif')
            submitted[dt] = int(number)
    with _LOCK:
        existing = load_actual_sales()
        if existing.get('as_of') != as_of:
            existing = {'as_of': as_of, 'updated_at': None, 'items': {}}
        items = existing['items']
        sku_sales = dict(items.get(key, {}))
        for dt, value in submitted.items():
            if value is None:
                sku_sales.pop(dt, None)
            else:
                sku_sales[dt] = value
        if sku_sales:
            items[key] = sku_sales
        else:
            items.pop(key, None)
        result = {'as_of': as_of, 'updated_at': datetime.now().isoformat(timespec='seconds'), 'items': items}
        ACTUAL_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = ACTUAL_PATH.with_suffix('.tmp')
        tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(tmp, ACTUAL_PATH)
    return result
