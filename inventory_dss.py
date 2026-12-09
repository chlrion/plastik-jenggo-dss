"""Simulasi rencana pre-packing 7 hari: bukan stok aktual atau transaksi gudang.

Persediaan awal dicatat manual per produk-variasi pada akhir tanggal data terakhir.
Untuk hari H+2 dst, stok proyeksi = stok setelah rencana pre-packing -
perkiraan unit terjual (dibulatkan ke atas). Tidak memakai penjualan masa depan.
"""
import json
import math
import os
import threading
from datetime import datetime
from pathlib import Path

from config import ALPHA_BUFFER, DATA_DIR

INVENTORY_PATH = DATA_DIR / 'stok_awal_dss.json'
_LOCK = threading.Lock()


def default_weight_g(product: str) -> int:
    return 500 if 'sampah' in product.lower() else 300


def stock_key(product: str, variation: str) -> str:
    return f'{product} | {variation}'


def load_inventory() -> dict:
    if not INVENTORY_PATH.exists():
        return {'as_of': None, 'items': {}, 'updated_at': None}
    try:
        data = json.loads(INVENTORY_PATH.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return {'as_of': None, 'items': {}, 'updated_at': None}
    if not isinstance(data.get('items'), dict):
        raise ValueError('Berkas inventori tidak valid')
    return data


def _valid_number(value, field, *, integer=False, positive=False):
    if isinstance(value, bool):
        raise ValueError(f'{field} harus berupa angka')
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError(f'{field} harus berupa angka')
    if not math.isfinite(n) or n < 0 or (positive and n == 0) or (integer and not n.is_integer()):
        raise ValueError(f'{field} tidak valid')
    return int(n) if integer else n


def save_inventory(as_of: str, items: list[dict], valid_skus: set[str]) -> dict:
    """Simpan stok snapshot aktual dari input manual; tidak mengubah saldo simulasi."""
    if not as_of or not isinstance(items, list):
        raise ValueError('Tanggal dan data stok diperlukan')
    result = {}
    for item in items:
        product, variation = str(item.get('product', '')), str(item.get('variation', ''))
        key = stock_key(product, variation)
        if key not in valid_skus or key in result:
            raise ValueError(f'SKU tidak terdaftar atau duplikat: {key}')
        # Isian kosong berarti stok belum diverifikasi, JANGAN anggap nol.
        if item.get('ready_packs') in ('', None) or item.get('raw_kg') in ('', None):
            continue
        result[key] = {
            'ready_packs': _valid_number(item['ready_packs'], 'Stok siap jual', integer=True),
            'raw_kg': _valid_number(item['raw_kg'], 'Stok los pack (kg)'),
            'weight_g': _valid_number(item.get('weight_g', default_weight_g(product)), 'Berat per pack', integer=True, positive=True),
        }
    snapshot = {'as_of': as_of, 'updated_at': datetime.now().isoformat(timespec='seconds'), 'items': result}
    INVENTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        tmp = INVENTORY_PATH.with_suffix('.tmp')
        tmp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(tmp, INVENTORY_PATH)
    return snapshot


def compute_stock_projection(forecast_rows: list[dict], mae: float, inventory: dict, as_of: str, actual_sales: dict | None = None) -> list[dict]:
    """Hitung stok proyeksi berantai per SKU. Input rows berupa prediksi 7 hari."""
    buffer = math.ceil(ALPHA_BUFFER * max(0.0, float(mae)))
    stocks = inventory.get('items', {}) if inventory.get('as_of') == as_of else {}
    actual_items = (actual_sales or {}).get('items', {}) if (actual_sales or {}).get('as_of') == as_of else {}
    grouped = {}
    for row in forecast_rows:
        key = stock_key(row['nama_produk'], row['nama_variasi'])
        grouped.setdefault(key, []).append(row)

    results = []
    for key, days in grouped.items():
        days = sorted(days, key=lambda r: r['tanggal'])
        info = stocks.get(key)
        valid = info is not None
        if valid:
            ready = int(info['ready_packs'])
            raw_packs = math.floor(float(info['raw_kg']) * 1000 / int(info['weight_g']) + 1e-9)
        else:
            ready, raw_packs = None, None
        for row in days:
            yhat = max(0, float(row['prediksi_penjualan']))
            demand_packs = math.ceil(yhat)
            actual_row = actual_items.get(key, {}).get(row['tanggal'])
            has_actual = actual_row is not None
            consumed_packs = int(actual_row) if has_actual else demand_packs
            sales_source = 'Aktual manual' if has_actual else 'Prediksi (fallback)'
            if valid:
                before = ready
                raw_before = raw_packs
                # Target siap jual = estimasi permintaan harian + buffer.
                desired = max(0, math.ceil(yhat + buffer - ready))
                qty = min(raw_packs, desired)
                ready += qty
                raw_packs -= qty
                after_packing = ready
                # Untuk masa depan, penjualan aktual BELUM diketahui. Ini hanya proyeksi.
                shortfall = max(0, consumed_packs - ready)
                ready = max(0, ready - consumed_packs)
            else:
                before = raw_before = after_packing = qty = shortfall = None
            results.append({
                **row,
                'safety_stock': buffer,
                'prediksi_pack_bulat': demand_packs,
                'penjualan_digunakan': consumed_packs,
                'penjualan_aktual_manual': consumed_packs if has_actual else None,
                'sumber_penjualan': sales_source,
                'stok_awal_proyeksi': before,
                'saran_prepacking': qty,
                'stok_setelah_packing': after_packing,
                'stok_akhir_proyeksi': ready,
                'stok_los_awal_pack': raw_before,
                'stok_los_akhir_pack': raw_packs,
                'kekurangan_proyeksi': shortfall,
                'basis': 'Simulasi stok (asumsi semua saran packing dilaksanakan)' if valid else 'Stok awal belum diinput',
                'jenis': 'Prediksi Operasional',
            })
    # Per tanggal, prioritaskan jumlah pack baru yang disarankan.
    ordered = []
    for date in sorted(set(r['tanggal'] for r in results)):
        day = [r for r in results if r['tanggal'] == date]
        day.sort(key=lambda r: (
            r['saran_prepacking'] is None,
            -(r['saran_prepacking'] or 0),
            -float(r['prediksi_penjualan']),
        ))
        for i, r in enumerate(day, start=1):
            r['prioritas_packing'] = i if r['saran_prepacking'] is not None else None
        ordered.extend(day)
    return ordered
