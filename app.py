import json
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from config import (
    BASE_DIR, CLEAN_DIR, DB_PATH, MODELS_DIR, OUTPUT_DIR, PROCESSED_DIR,
    RAW_DIR, FORECAST_DAYS,
)
from database import connect, init_db, rows_to_dicts
from inventory_dss import (load_inventory, save_inventory, stock_key, default_weight_g, compute_stock_projection)
from actual_dss import load_actual_sales, save_actual_sales
from pipeline import run_pipeline
from utils import get_state, get_upload_manifest, safe_filename, save_upload_manifest, set_state

app = FastAPI(title="DSS Toko Plastik Jenggo", version="1.0.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
init_db()
_process_lock = threading.Lock()


def render(request: Request, page: str):
    return templates.TemplateResponse(request=request, name=f"{page}.html", context={"page": page})


@app.get("/", response_class=HTMLResponse)
def root(request: Request):
    return render(request, "input")


@app.get("/input", response_class=HTMLResponse)
def input_page(request: Request):
    return render(request, "input")


@app.get("/owner", response_class=HTMLResponse)
def owner_page(request: Request):
    return render(request, "owner")


@app.get("/prediction", response_class=HTMLResponse)
def prediction_page(request: Request):
    return render(request, "prediction")


@app.get("/research", response_class=HTMLResponse)
def research_page(request: Request):
    return render(request, "research")


@app.get("/api/status")
def api_status():
    return get_state()


@app.post("/api/upload")
async def api_upload(files: list[UploadFile] = File(...)):
    manifest = get_upload_manifest()
    added = []
    for upload in files:
        original = upload.filename or "upload.xlsx"
        if original.startswith("~$"):
            continue
        suffix = Path(original).suffix.lower()
        if suffix not in {".xlsx", ".xls"}:
            raise HTTPException(status_code=400, detail=f"Format tidak didukung: {original}")
        safe = safe_filename(original)
        stored = f"{uuid.uuid4().hex[:8]}_{safe}"
        target = RAW_DIR / stored
        content = await upload.read()
        target.write_bytes(content)
        item = {
            "id": uuid.uuid4().hex,
            "original_name": original,
            "stored_name": stored,
            "size": len(content),
            "uploaded_at": datetime.now().isoformat(timespec="seconds"),
        }
        manifest.append(item)
        added.append(item)
    save_upload_manifest(manifest)
    if added:
        set_state(status="uploaded", progress=0, stage=None, message="Data telah di-upload. Klik Proses Data.", error=None)
    return {"uploaded": added}


@app.get("/api/uploads")
def api_uploads():
    manifest = get_upload_manifest()
    rows = []
    for item in manifest:
        path = RAW_DIR / item["stored_name"]
        if not path.exists():
            continue
        period = None
        try:
            # Baca kolom waktu saja untuk informasi periode. Tidak menjalankan pipeline.
            df = pd.read_excel(path, usecols=["Waktu Pesanan Dibuat"])
            dt = pd.to_datetime(df["Waktu Pesanan Dibuat"], errors="coerce").dropna()
            if not dt.empty:
                period = f"{dt.min().date()} s.d. {dt.max().date()}"
        except Exception:
            period = "Tidak terbaca"
        rows.append({**item, "period": period, "status": "Siap diproses"})
    return rows


@app.delete("/api/uploads/{upload_id}")
def api_delete_upload(upload_id: str):
    manifest = get_upload_manifest()
    found = next((x for x in manifest if x["id"] == upload_id), None)
    if not found:
        raise HTTPException(status_code=404, detail="Upload tidak ditemukan")
    path = RAW_DIR / found["stored_name"]
    if path.exists():
        path.unlink()
    manifest = [x for x in manifest if x["id"] != upload_id]
    save_upload_manifest(manifest)
    return {"deleted": True}


def _worker():
    try:
        run_pipeline()
    except Exception:
        # run_pipeline mencatat kesalahan pada status proses.
        pass
    finally:
        _process_lock.release()


@app.post("/api/process")
def api_process():
    if get_state().get("status") == "processing" or not _process_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Proses sedang berjalan")
    try:
        if not any(p for p in RAW_DIR.iterdir() if p.suffix.lower() in {".xlsx", ".xls"} and not p.name.startswith("~$")):
            raise HTTPException(status_code=400, detail="Belum ada file Excel. Upload data terlebih dahulu.")
        threading.Thread(target=_worker, daemon=True).start()
    except BaseException:
        _process_lock.release()
        raise
    return JSONResponse(status_code=202, content={"started": True})


@app.post("/api/reset")
def api_reset():
    # Raw upload tidak dihapus. Hanya hasil proses/model/database yang di-reset.
    for folder in [CLEAN_DIR, PROCESSED_DIR, MODELS_DIR]:
        for p in folder.iterdir():
            if p.is_file():
                p.unlink()
            elif p.is_dir():
                shutil.rmtree(p)
    for p in OUTPUT_DIR.iterdir():
        if p.name == "uploads.json":
            continue
        if p.is_file():
            p.unlink()
        elif p.is_dir():
            shutil.rmtree(p)
    if DB_PATH.exists():
        DB_PATH.unlink()
    init_db()
    set_state(status="uploaded" if get_upload_manifest() else "idle", progress=0, stage=None,
              message="Hasil proses telah di-reset. File Excel mentah tidak dihapus.", error=None)
    return {"reset": True}


def _require_processed():
    state = get_state()
    if state.get("status") != "success":
        raise HTTPException(status_code=409, detail="Data belum selesai diproses")


@app.get("/api/summary")
def api_summary():
    _require_processed()
    metadata = json.loads((OUTPUT_DIR / "metadata.json").read_text(encoding="utf-8"))
    # Kebenaran jumlah prediksi dibaca dari database, bukan hanya metadata lama.
    with connect() as conn:
        forecast_row = conn.execute("""
            SELECT COUNT(*) AS n_rows, COUNT(DISTINCT pr.tanggal_prediksi) AS n_days
            FROM Prediksi pr JOIN Rekomendasi_Packing rp ON rp.id_prediksi=pr.id_prediksi
            WHERE pr.tanggal_prediksi > (SELECT MAX(tanggal) FROM Penjualan_Harian)
        """).fetchone()
    forecast_rows = int(forecast_row["n_rows"])
    forecast_days_stored = int(forecast_row["n_days"])
    forecast_ready = (
        forecast_days_stored == FORECAST_DAYS
        and forecast_rows == FORECAST_DAYS * int(metadata["n_series"])
        and int(metadata.get("forecast_days", 1)) == FORECAST_DAYS
    )
    return {
        "forecast_ready": forecast_ready,
        "forecast_rows_stored": forecast_rows,
        "forecast_days_stored": forecast_days_stored,
        "forecast_days_expected": FORECAST_DAYS,
        "model": metadata["selected_model"],
        "n_products": metadata["n_series"],
        "period": f"{metadata['data_start']} s.d. {metadata['data_end']}",
        "prediction_date": metadata["prediction_date"],
        "forecast_start": metadata.get("forecast_start", metadata["prediction_date"]),
        "forecast_end": metadata.get("forecast_end", metadata["prediction_date"]),
        "forecast_days": metadata.get("forecast_days", 1),
        "train_start": metadata.get("train_start"),
        "train_end": metadata.get("train_end"),
        "test_start": metadata.get("test_start"),
        "test_end": metadata.get("test_end"),
        "warnings": metadata.get("warnings", []),
    }


@app.get("/api/products")
def api_products():
    _require_processed()
    with connect() as conn:
        rows = conn.execute(
            """SELECT p.nama_produk, v.nama_variasi
               FROM Variasi v JOIN Produk p ON p.id_produk=v.id_produk
               ORDER BY p.nama_produk, v.nama_variasi"""
        ).fetchall()
    data = {}
    for r in rows:
        data.setdefault(r["nama_produk"], []).append(r["nama_variasi"])
    return data


@app.get("/api/evaluations")
def api_evaluations():
    _require_processed()
    with connect() as conn:
        rows = conn.execute("SELECT * FROM Evaluasi_Model ORDER BY mae ASC").fetchall()
    return rows_to_dicts(rows)


@app.get("/api/feature-importance")
def api_feature_importance(model: str = "XGBoost"):
    _require_processed()
    with connect() as conn:
        rows = conn.execute(
            """SELECT em.nama_model AS model, fi.nama_fitur AS fitur, fi.nilai_importance AS importance
               FROM Feature_Importance fi JOIN Evaluasi_Model em ON em.id_evaluasi=fi.id_evaluasi
               WHERE em.nama_model=? ORDER BY fi.nilai_importance DESC""", (model,)
        ).fetchall()
    return rows_to_dicts(rows)



def _get_operational_projections():
    # Rekomendasi stok proyeksi tidak mengubah angka prediksi model.
    with connect() as conn:
        as_of = conn.execute('SELECT MAX(tanggal) AS d FROM Penjualan_Harian').fetchone()['d']
        if not as_of:
            return []
        selected = conn.execute('SELECT mae FROM Evaluasi_Model WHERE model_terpilih=1 LIMIT 1').fetchone()
        if not selected:
            return []
        rows = rows_to_dicts(conn.execute('''
            SELECT pr.tanggal_prediksi AS tanggal, p.nama_produk, v.nama_variasi,
                   pr.nilai_prediksi AS prediksi_penjualan
            FROM Rekomendasi_Packing rp
            JOIN Prediksi pr ON pr.id_prediksi=rp.id_prediksi
            JOIN Variasi v ON v.id_variasi=pr.id_variasi
            JOIN Produk p ON p.id_produk=v.id_produk
            WHERE pr.tanggal_prediksi > ?
            ORDER BY pr.tanggal_prediksi ASC, p.nama_produk, v.nama_variasi
        ''', (as_of,)).fetchall())
    return compute_stock_projection(rows, float(selected['mae']), load_inventory(), as_of, load_actual_sales())


@app.get('/api/dss-stock')
def api_dss_stock():
    _require_processed()
    with connect() as conn:
        as_of = conn.execute('SELECT MAX(tanggal) AS d FROM Penjualan_Harian').fetchone()['d']
        skus = rows_to_dicts(conn.execute('''
          SELECT p.nama_produk AS product, v.nama_variasi AS variation
          FROM Variasi v JOIN Produk p ON p.id_produk=v.id_produk
          ORDER BY p.nama_produk, v.nama_variasi
        ''').fetchall())
    snapshot = load_inventory()
    # Snapshot bulan lama jangan ditampilkan sebagai stok saat ini.
    entries = snapshot.get('items', {}) if snapshot.get('as_of') == as_of else {}
    return {
        'as_of': as_of,
        'stored_as_of': snapshot.get('as_of'),
        'valid': snapshot.get('as_of') == as_of,
        'updated_at': snapshot.get('updated_at'),
        'rows': [{**s,
                  'ready_packs': entries.get(stock_key(s['product'], s['variation']), {}).get('ready_packs'),
                  'raw_kg': entries.get(stock_key(s['product'], s['variation']), {}).get('raw_kg'),
                  'weight_g': entries.get(stock_key(s['product'], s['variation']), {}).get('weight_g', default_weight_g(s['product']))}
                 for s in skus],
    }


@app.post('/api/dss-stock')
async def api_save_dss_stock(request: Request):
    _require_processed()
    with connect() as conn:
        as_of = conn.execute('SELECT MAX(tanggal) AS d FROM Penjualan_Harian').fetchone()['d']
        rows = conn.execute('''
            SELECT p.nama_produk, v.nama_variasi FROM Variasi v
            JOIN Produk p ON p.id_produk=v.id_produk
        ''').fetchall()
    known = {stock_key(r['nama_produk'], r['nama_variasi']) for r in rows}
    payload = await request.json()
    try:
        if not isinstance(payload, dict):
            raise ValueError('Format payload harus objek JSON')
        saved = save_inventory(as_of, payload.get('items'), known)
    except (ValueError, AttributeError, TypeError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {'saved': len(saved['items']), 'as_of': as_of}


@app.get('/api/dss-actuals')
def api_dss_actuals():
    """Aktual manual per SKU dan tanggal; kosong -> otomatis memakai prediksi."""
    _require_processed()
    with connect() as conn:
        as_of = conn.execute('SELECT MAX(tanggal) AS d FROM Penjualan_Harian').fetchone()['d']
        rows = rows_to_dicts(conn.execute('''
            SELECT DISTINCT pr.tanggal_prediksi AS tanggal, p.nama_produk AS product,
                   v.nama_variasi AS variation, pr.nilai_prediksi AS predicted
            FROM Rekomendasi_Packing rp
            JOIN Prediksi pr ON pr.id_prediksi=rp.id_prediksi
            JOIN Variasi v ON v.id_variasi=pr.id_variasi
            JOIN Produk p ON p.id_produk=v.id_produk
            WHERE pr.tanggal_prediksi > ?
            ORDER BY p.nama_produk, v.nama_variasi, pr.tanggal_prediksi
        ''', (as_of,)).fetchall())
    snapshot = load_actual_sales()
    valid = snapshot.get('as_of') == as_of
    items = snapshot.get('items', {}) if valid else {}
    return {
        'as_of': as_of, 'valid': valid, 'stored_as_of': snapshot.get('as_of'),
        'updated_at': snapshot.get('updated_at'),
        'rows': [{**r, 'actual_packs': items.get(stock_key(r['product'], r['variation']), {}).get(r['tanggal'])}
                 for r in rows],
    }


@app.post('/api/dss-actuals')
async def api_save_dss_actuals(request: Request):
    """Catat aktual dari pengguna, TANPA melatih ulang model atau mengubah dataset."""
    _require_processed()
    with connect() as conn:
        as_of = conn.execute('SELECT MAX(tanggal) AS d FROM Penjualan_Harian').fetchone()['d']
        sku_rows = conn.execute('''
            SELECT p.nama_produk AS product, v.nama_variasi AS variation
            FROM Variasi v JOIN Produk p ON p.id_produk=v.id_produk
        ''').fetchall()
        future_rows = conn.execute('''
            SELECT DISTINCT tanggal_prediksi AS d FROM Prediksi
            WHERE tanggal_prediksi > ?
        ''', (as_of,)).fetchall()
    known = {stock_key(r['product'], r['variation']) for r in sku_rows}
    future_dates = {r['d'] for r in future_rows}
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError('Input harus objek JSON')
        saved = save_actual_sales(as_of, payload.get('product'), payload.get('variation'),
                                  payload.get('days'), known, future_dates)
    except (ValueError, AttributeError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    key = stock_key(payload['product'], payload['variation'])
    return {'as_of': as_of, 'saved_dates': len(saved['items'].get(key, {})),
            'updated_at': saved['updated_at']}


@app.get('/api/dss-projection')
def api_dss_projection():
    _require_processed()
    return _get_operational_projections()


@app.get("/api/predictions")
def api_predictions(date: str | None = None, product: str | None = None, variation: str | None = None):
    _require_processed()
    sql = """
        SELECT rp.prioritas_packing, pr.tanggal_prediksi AS tanggal,
               p.nama_produk, v.nama_variasi, pr.nilai_prediksi AS prediksi_penjualan,
               rp.saran_prepacking,
               CASE WHEN pr.tanggal_prediksi > (SELECT MAX(tanggal) FROM Penjualan_Harian)
                    THEN 'Prediksi Operasional' ELSE 'Evaluasi Historis' END AS jenis
        FROM Rekomendasi_Packing rp
        JOIN Prediksi pr ON pr.id_prediksi=rp.id_prediksi
        JOIN Variasi v ON v.id_variasi=pr.id_variasi
        JOIN Produk p ON p.id_produk=v.id_produk
        WHERE 1=1
    """
    params = []
    if date:
        sql += " AND pr.tanggal_prediksi=?"; params.append(date)
    if product:
        sql += " AND p.nama_produk=?"; params.append(product)
    if variation:
        sql += " AND v.nama_variasi=?"; params.append(variation)
    sql += " ORDER BY pr.tanggal_prediksi DESC, rp.prioritas_packing ASC"
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    original = rows_to_dicts(rows)
    projections = {
        (r['tanggal'], r['nama_produk'], r['nama_variasi']): r
        for r in _get_operational_projections()
    }
    merged = []
    for row in original:
        key = (row['tanggal'], row['nama_produk'], row['nama_variasi'])
        if key in projections:
            row.update(projections[key])
        else:
            row['basis'] = 'Evaluasi Historis - rumus sebelumnya (tanpa stok)'
            row['stok_akhir_proyeksi'] = None
            row['safety_stock'] = None
        merged.append(row)
    # Antarmuka meminta tanggal tertentu: urutkan prioritas 1,2,3 dst.
    merged.sort(key=lambda r: (r['tanggal'], -(r['prioritas_packing'] if r['prioritas_packing'] is not None else 99999)), reverse=True)
    return merged


@app.get("/api/prediction-dates")
def api_prediction_dates():
    _require_processed()
    with connect() as conn:
        max_hist = conn.execute("SELECT MAX(tanggal) AS d FROM Penjualan_Harian").fetchone()["d"]
        rows = conn.execute(
            """SELECT DISTINCT pr.tanggal_prediksi AS tanggal
               FROM Rekomendasi_Packing rp JOIN Prediksi pr ON pr.id_prediksi=rp.id_prediksi
               ORDER BY tanggal DESC"""
        ).fetchall()
    return [{"tanggal": r["tanggal"], "jenis": "Prediksi Operasional" if r["tanggal"] > max_hist else "Evaluasi Historis"} for r in rows]


@app.get("/api/owner-priority")
def api_owner_priority(date: str | None = None):
    _require_processed()
    if not date:
        with connect() as conn:
            date = conn.execute(
                "SELECT MIN(tanggal_prediksi) AS d FROM Prediksi WHERE tanggal_prediksi > (SELECT MAX(tanggal) FROM Penjualan_Harian)"
            ).fetchone()["d"]
    data = api_predictions(date=date)
    return data[:5]


@app.get("/api/chart/history")
def api_history_chart(product: str, variation: str, start: str | None = None, end: str | None = None):
    _require_processed()
    sql = """
        SELECT ph.tanggal, ph.penjualan
        FROM Penjualan_Harian ph
        JOIN Variasi v ON v.id_variasi=ph.id_variasi
        JOIN Produk p ON p.id_produk=v.id_produk
        WHERE p.nama_produk=? AND v.nama_variasi=?
    """
    params = [product, variation]
    if start: sql += " AND ph.tanggal>=?"; params.append(start)
    if end: sql += " AND ph.tanggal<=?"; params.append(end)
    sql += " ORDER BY ph.tanggal"
    with connect() as conn:
        hist = rows_to_dicts(conn.execute(sql, params).fetchall())
        forecast_sql = """
            SELECT pr.tanggal_prediksi AS tanggal, pr.nilai_prediksi AS prediksi
            FROM Rekomendasi_Packing rp
            JOIN Prediksi pr ON pr.id_prediksi=rp.id_prediksi
            JOIN Variasi v ON v.id_variasi=pr.id_variasi
            JOIN Produk p ON p.id_produk=v.id_produk
            WHERE p.nama_produk=? AND v.nama_variasi=?
              AND pr.tanggal_prediksi > (SELECT MAX(tanggal) FROM Penjualan_Harian)
        """
        forecast_params = [product, variation]
        if start:
            forecast_sql += " AND pr.tanggal_prediksi>=?"; forecast_params.append(start)
        if end:
            forecast_sql += " AND pr.tanggal_prediksi<=?"; forecast_params.append(end)
        forecast_sql += " ORDER BY pr.tanggal_prediksi ASC"
        future = rows_to_dicts(conn.execute(forecast_sql, forecast_params).fetchall())
    # Penjualan aktual manual ditampilkan sebagai titik tersendiri di grafik owner.
    # Tidak digabungkan ke data historis Penjualan_Harian atau training model.
    overrides = load_actual_sales()
    with connect() as conn:
        as_of = conn.execute('SELECT MAX(tanggal) AS d FROM Penjualan_Harian').fetchone()['d']
    sku_dates = overrides.get('items', {}).get(stock_key(product, variation), {}) if overrides.get('as_of') == as_of else {}
    for item in future:
        item['actual_manual'] = sku_dates.get(item['tanggal'])
    # prediction disertakan untuk kompatibilitas klien lama; klien baru memakai predictions.
    return {"history": hist, "predictions": future, "prediction": future[0] if future else None}



@app.get("/api/chart/testing")
def api_testing_chart(model: str, product: str, variation: str, start: str | None = None, end: str | None = None):
    _require_processed()
    sql = """
        SELECT pr.tanggal_prediksi AS tanggal, ph.penjualan AS actual, pr.nilai_prediksi AS prediction
        FROM Prediksi pr
        JOIN Evaluasi_Model em ON em.id_evaluasi=pr.id_evaluasi
        JOIN Variasi v ON v.id_variasi=pr.id_variasi
        JOIN Produk p ON p.id_produk=v.id_produk
        LEFT JOIN Penjualan_Harian ph ON ph.id_variasi=v.id_variasi AND ph.tanggal=pr.tanggal_prediksi
        WHERE em.nama_model=? AND p.nama_produk=? AND v.nama_variasi=?
          AND pr.tanggal_prediksi BETWEEN ? AND ?
    """
    # Rentang evaluasi dari output pipeline terbaru, bukan tanggal Juli yang di-hardcode.
    metadata = json.loads((OUTPUT_DIR / "metadata.json").read_text(encoding="utf-8"))
    params = [model, product, variation, metadata["test_start"], metadata["test_end"]]
    if start: sql += " AND pr.tanggal_prediksi>=?"; params.append(start)
    if end: sql += " AND pr.tanggal_prediksi<=?"; params.append(end)
    sql += " ORDER BY pr.tanggal_prediksi"
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return rows_to_dicts(rows)
