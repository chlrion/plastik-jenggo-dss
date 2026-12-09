const $=s=>document.querySelector(s); let charts={};
async function api(url,options={}){const r=await fetch(url,options);let data;try{data=await r.json()}catch{data={}}if(!r.ok)throw new Error(data.detail||data.error||`HTTP ${r.status}`);return data}
function fmt(n,d=2){return Number(n).toLocaleString('id-ID',{maximumFractionDigits:d})}function fmtBytes(b){if(b<1024)return b+' B';if(b<1048576)return (b/1024).toFixed(1)+' KB';return (b/1048576).toFixed(1)+' MB'}
function showGlobal(text,error=false){const e=$('#global-state');if(!e)return;e.textContent=text;e.classList.remove('hidden','error');if(error)e.classList.add('error')}function hideGlobal(){const e=$('#global-state');if(e)e.classList.add('hidden')}
function confirmDialog(title,message){return new Promise(resolve=>{const m=$('#confirm-modal');$('#confirm-title').textContent=title;$('#confirm-message').textContent=message;m.classList.remove('hidden');const done=v=>{m.classList.add('hidden');$('#confirm-ok').onclick=null;$('#confirm-cancel').onclick=null;resolve(v)};$('#confirm-ok').onclick=()=>done(true);$('#confirm-cancel').onclick=()=>done(false)})}
async function status(){return api('/api/status')}
async function requireSuccess(emptyId,contentId){const s=await status();const empty=$(emptyId),content=$(contentId);if(s.status!=='success'){if(content)content.classList.add('hidden');if(empty){empty.classList.remove('hidden');empty.textContent=s.status==='processing'?`Sedang diproses: ${s.stage||''}`:(s.status==='error'?`Proses terakhir gagal: ${s.error||s.message}`:(s.status==='uploaded'?'Data telah di-upload. Klik Proses Data pada halaman Input Data.':'Belum ada data. Upload file transaksi terlebih dahulu.'))}return false}if(empty)empty.classList.add('hidden');if(content)content.classList.remove('hidden');return true}
function fillSelect(el,items,allLabel){el.innerHTML='';if(allLabel!==undefined){const o=document.createElement('option');o.value='';o.textContent=allLabel;el.appendChild(o)}items.forEach(x=>{const o=document.createElement('option');o.value=x;o.textContent=x;el.appendChild(o)})}
async function loadProducts(productEl,variationEl,allowAll=false){const p=await api('/api/products');const products=Object.keys(p);fillSelect(productEl,products,allowAll?'Semua Produk':undefined);const update=()=>{const key=productEl.value;let vars=key?p[key]:Object.values(p).flat();fillSelect(variationEl,[...new Set(vars)],allowAll?'Semua Variasi':undefined)};productEl.onchange=update;update();return p}
function makeLineChart(id,labels,datasets){if(charts[id])charts[id].destroy();charts[id]=new Chart($(id),{type:'line',data:{labels,datasets},options:{responsive:true,maintainAspectRatio:false,interaction:{mode:'index',intersect:false},plugins:{legend:{position:'top'}},scales:{y:{beginAtZero:true}}}})}
function makeBarChart(id,labels,data,label){if(charts[id])charts[id].destroy();charts[id]=new Chart($(id),{type:'bar',data:{labels,datasets:[{label,data,backgroundColor:'rgba(37,99,235,.65)',borderColor:'#2563eb',borderWidth:1}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{y:{beginAtZero:true}}}})}
async function initInput(){let picked=[];const zone=$('#drop-zone'),input=$('#file-input');$('#pick-files').onclick=()=>input.click();input.onchange=()=>{picked=[...input.files];$('#selected-files').textContent=picked.map(x=>x.name).join(', ')};['dragenter','dragover'].forEach(e=>zone.addEventListener(e,ev=>{ev.preventDefault();zone.classList.add('dragover')}));['dragleave','drop'].forEach(e=>zone.addEventListener(e,ev=>{ev.preventDefault();zone.classList.remove('dragover')}));zone.addEventListener('drop',e=>{picked=[...e.dataTransfer.files].filter(f=>/\.xlsx?$|\.xls$/i.test(f.name));$('#selected-files').textContent=picked.map(x=>x.name).join(', ')});
  async function refreshUploads(){const data=await api('/api/uploads');$('#uploads-body').innerHTML=data.length?data.map((x,i)=>`<tr><td>${i+1}</td><td>${x.original_name}</td><td>${x.period||'-'}</td><td>${fmtBytes(x.size)}</td><td><span class="badge">${x.status}</span></td><td><button class="btn danger delete-upload" data-id="${x.id}">Hapus</button></td></tr>`).join(''):'<tr><td colspan="6" class="muted">Belum ada file.</td></tr>';document.querySelectorAll('.delete-upload').forEach(b=>b.onclick=async()=>{if(await confirmDialog('Hapus file?','File Excel mentah ini akan dihapus dari riwayat upload.')){await api('/api/uploads/'+b.dataset.id,{method:'DELETE'});refreshUploads()}})}
  if(picked.length){/* no-op */}refreshUploads();
  $('#process-btn').onclick = async () => {
    try {
      if (picked.length) {
        const form = new FormData();
        picked.forEach(file => form.append('files', file));
        await api('/api/upload', {method: 'POST', body: form});
        picked = [];
        input.value = '';
        $('#selected-files').textContent = '';
        await refreshUploads();
      }
      await api('/api/process', {method: 'POST'});
      poll();
    } catch (error) {
      showGlobal(error.message, true);
    }
  };
  $('#reset-btn').onclick=async()=>{if(await confirmDialog('Reset seluruh hasil proses?','File Excel mentah tidak akan dihapus. Model, hasil cleansing/processed, output, dan database hasil proses akan dihapus.')){await api('/api/reset',{method:'POST'});showGlobal('Hasil proses berhasil di-reset. File upload tetap tersedia.');refreshUploads()}};
  async function poll(){const w=$('#progress-wrap');w.classList.remove('hidden');const t=setInterval(async()=>{const s=await status();$('#progress-bar').style.width=(s.progress||0)+'%';$('#progress-text').textContent=`${s.stage||''} — ${s.message||''}`;if(s.status==='success'||s.status==='error'){clearInterval(t);if(s.status==='success'){showGlobal('Pipeline selesai. Dashboard siap digunakan.');refreshUploads()}else showGlobal(s.error||s.message,true)}},800)}
  const s=await status();if(s.status==='processing')poll();
}
function checkSevenDayForecast(summary, dates){
  const onlyFuture=dates.filter(x=>x.jenis==='Prediksi Operasional');
  const count=summary.forecast_days_stored??onlyFuture.length;
  if(summary.forecast_ready===false || onlyFuture.length!==7 || (summary.forecast_days??1)!==7){
    showGlobal(`Hasil yang tersimpan baru ${count} dari 7 hari prediksi. Ini hasil proses lama, bukan error dropdown. Tutup aplikasi lalu jalankan UPDATE_PREDIKSI_7_HARI.bat, atau klik Proses Data lagi dan tunggu selesai.`,true);
    return false;
  }
  return true;
}
async function initOwner(){
  if(!await requireSuccess('#owner-empty','#owner-content'))return;
  const s=await api('/api/summary');
  $('#owner-model').textContent=s.model;
  $('#owner-count').textContent=s.n_products+' Kombinasi';
  $('#owner-period').textContent=s.period;
  $('#owner-pred-date').textContent=s.forecast_start===s.forecast_end?s.forecast_start:`${s.forecast_start} s.d. ${s.forecast_end}`;
  // Fokus grafik pada 30 hari aktual terakhir + 7 hari ramalan agar garis forecast terbaca.
  // Pengguna dapat menghapus/mengubah filter tanggal untuk melihat seluruh histori.
  if(s.forecast_start && s.forecast_end){
    const start=new Date(s.forecast_start+'T00:00:00Z');
    start.setUTCDate(start.getUTCDate()-30);
    $('#owner-start').value=start.toISOString().slice(0,10);
    $('#owner-end').value=s.forecast_end;
  }
  await loadProducts($('#owner-product'),$('#owner-variation'),false);
  const allDates=await api('/api/prediction-dates');
  checkSevenDayForecast(s,allDates);
  const dates=allDates.filter(x=>x.jenis==='Prediksi Operasional').map(x=>x.tanggal).sort();
  fillSelect($('#owner-priority-date'),dates);
  $('#owner-priority-date').value=s.forecast_start;
  async function chart(){
    const p=$('#owner-product').value,v=$('#owner-variation').value;if(!p||!v)return;
    const q=new URLSearchParams({product:p,variation:v});
    if($('#owner-start').value)q.set('start',$('#owner-start').value);
    if($('#owner-end').value)q.set('end',$('#owner-end').value);
    const d=await api('/api/chart/history?'+q);
    const history=d.history||[],future=d.predictions||[];
    const labels=[...history.map(x=>x.tanggal),...future.map(x=>x.tanggal)];
    const actual=[...history.map(x=>x.penjualan),...future.map(()=>null)];
    const predicted=[...history.map(()=>null),...future.map(x=>x.prediksi)];
    const actualManual=[...history.map(()=>null),...future.map(x=>x.actual_manual??null)];
    const selected=$('#owner-priority-date').value;
    makeLineChart('#owner-chart',labels,[
      {label:'Aktual dataset Shopee',data:actual,borderColor:'#2563eb',backgroundColor:'rgba(37,99,235,.1)',tension:.2},
      {label:'Prediksi 7 Hari',data:predicted,borderColor:'#f97316',backgroundColor:'#f97316',pointRadius:labels.map(x=>x===selected?7:3),tension:.2},
      {label:'Aktual manual DSS (bukan data training)',data:actualManual,borderColor:'#16a34a',backgroundColor:'#16a34a',showLine:false,pointRadius:6}
    ]);
  }
  async function pri(){
    const date=$('#owner-priority-date').value;
    const d=await api('/api/owner-priority?date='+encodeURIComponent(date));
    $('#owner-priority-body').innerHTML=d.map((x,i)=>`<tr><td>${i+1}</td><td>${x.prioritas_packing??'—'}</td><td>${esc(x.nama_produk)}</td><td>${esc(x.nama_variasi)}</td><td>${fmt(x.prediksi_penjualan)}</td><td>${x.penjualan_digunakan??'—'}</td><td class="${x.sumber_penjualan==='Aktual manual'?'source-actual':'source-prediction'}">${esc(x.sumber_penjualan||'—')}</td><td>${x.saran_prepacking??'—'}</td><td>${x.stok_akhir_proyeksi??'—'}</td></tr>`).join('');
  }
  ['owner-product','owner-variation','owner-start','owner-end'].forEach(id=>$('#'+id).addEventListener('change',chart));
  $('#owner-priority-date').onchange=async()=>{await pri();await chart()};
  await chart();await pri();
}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function initPrediction(){
  if(!await requireSuccess('#prediction-empty','#prediction-content'))return;
  const s=await api('/api/summary');
  $('#pred-period').textContent=s.period;
  $('#pred-model').textContent=s.model;
  $('#pred-count').textContent=s.n_products+' Kombinasi';
  const pd=await api('/api/prediction-dates');
  checkSevenDayForecast(s,pd);
  const dateEl=$('#pred-date');
  const futureDates=pd.filter(x=>x.jenis==='Prediksi Operasional').sort((a,b)=>a.tanggal.localeCompare(b.tanggal));
  const historyDates=pd.filter(x=>x.jenis!=='Prediksi Operasional').sort((a,b)=>b.tanggal.localeCompare(a.tanggal));
  const opts=arr=>arr.map(x=>`<option value="${esc(x.tanggal)}" data-jenis="${esc(x.jenis)}">${esc(x.tanggal)} — ${esc(x.jenis)}</option>`).join('');
  dateEl.innerHTML=`<optgroup label="Prediksi Operasional (7 Hari)">${opts(futureDates)}</optgroup><optgroup label="Evaluasi Historis">${opts(historyDates)}</optgroup>`;
  dateEl.value=s.forecast_start||s.prediction_date;
  await loadProducts($('#pred-product'),$('#pred-variation'),true);
  // Aktual harian disimpan TERPISAH dari dataset training/testing.
  // Tiap variasi memiliki 7 input: kosong = fallback prediksi, angka 0 = aktual nol.
  const actualProducts=await loadProducts($('#actual-product'),$('#actual-variation'),false);
  let actualRows=[];
  async function refreshActualCache(){
    const data=await api('/api/dss-actuals');
    actualRows=data.rows||[];
    $('#actual-feedback').textContent=data.valid ?
      `Data aktual manual tersimpan: ${data.updated_at||'—'}` :
      'Belum ada input aktual untuk periode prediksi terbaru.';
  }
  function drawActualRows(){
    const p=$('#actual-product').value,v=$('#actual-variation').value;
    const selected=actualRows.filter(x=>x.product===p&&x.variation===v);
    $('#actual-body').innerHTML=selected.length ? selected.map(x=>{
      const hasActual=x.actual_packs!==null && x.actual_packs!==undefined;
      return `<tr data-date="${esc(x.tanggal)}"><td>${esc(x.tanggal)}</td><td>${fmt(x.predicted)}</td>`+
        `<td><input type="number" min="0" step="1" class="actual-packs" value="${hasActual?x.actual_packs:''}" placeholder="Kosong = prediksi" aria-label="Penjualan aktual ${esc(x.tanggal)}"></td>`+
        `<td class="${hasActual?'source-actual':'source-prediction'}">${hasActual?'Aktual manual':'Prediksi (fallback)'}</td></tr>`;
    }).join('') : '<tr><td colspan="4">Belum ada prediksi untuk variasi ini.</td></tr>';
    document.querySelectorAll('#actual-body .actual-packs').forEach(input=>{
      input.addEventListener('input',()=>{
        const td=input.closest('tr').lastElementChild;
        td.textContent=input.value.trim()===''?'Prediksi (fallback)':'Aktual manual (belum disimpan)';
        td.className=input.value.trim()===''?'source-prediction':'source-actual';
      });
    });
  }
  $('#actual-product').onchange=()=>{
    fillSelect($('#actual-variation'),actualProducts[$('#actual-product').value]||[]);
    drawActualRows();
  };
  $('#actual-variation').onchange=drawActualRows;
  $('#actual-clear').onclick=()=>{
    document.querySelectorAll('#actual-body .actual-packs').forEach(el=>{el.value='';el.dispatchEvent(new Event('input'))});
    $('#actual-feedback').textContent='Isian dikosongkan. Klik Simpan agar input aktual sebelumnya dihapus.';
  };
  $('#actual-save').onclick=async()=>{
    const btn=$('#actual-save'); btn.disabled=true;
    try{
      const days=[...document.querySelectorAll('#actual-body tr[data-date]')].map(tr=>{
        const value=tr.querySelector('.actual-packs').value.trim();
        if(value!==''&&(!/^\d+$/.test(value)||!Number.isSafeInteger(Number(value))))
          throw new Error(`Aktual ${tr.dataset.date} harus angka bulat tidak negatif atau dikosongkan.`);
        return {date:tr.dataset.date,actual_packs:value===''?null:Number(value)};
      });
      if(!days.length)throw new Error('Tidak ada baris tanggal untuk disimpan.');
      const result=await api('/api/dss-actuals',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({product:$('#actual-product').value,variation:$('#actual-variation').value,days})});
      await refreshActualCache();drawActualRows();await load();
      $('#actual-feedback').textContent=`Tersimpan ${result.saved_dates} tanggal aktual untuk variasi ini. Tanggal kosong menggunakan prediksi.`;
    }catch(e){showGlobal(e.message,true)}finally{btn.disabled=false}
  };
  let stockData=[];
  async function loadStock(){
    const d=await api('/api/dss-stock');
    stockData=d.rows;
    $('#stok-asof').textContent='Stok per '+d.as_of;
    $('#stok-feedback').textContent=d.valid?`Snapshot tersimpan: ${d.updated_at||'-'}`:
      'Belum ada stok terverifikasi untuk akhir periode data ini.';
    $('#stok-body').innerHTML=stockData.map((x,i)=>`<tr class="stok-line" data-index="${i}">
      <td>${esc(x.product)}</td><td>${esc(x.variation)}</td>
      <td><input type="number" min="0" step="1" class="ready" aria-label="Stok siap jual ${esc(x.variation)}" value="${x.ready_packs??''}" placeholder="Belum diisi"></td>
      <td><input type="number" min="0" step="0.001" class="raw" aria-label="Stok los pack kg ${esc(x.variation)}" value="${x.raw_kg??''}" placeholder="Belum diisi"></td>
      <td><input type="number" min="1" step="1" class="weight" aria-label="Berat pack gram ${esc(x.variation)}" value="${x.weight_g}"></td>
    </tr>`).join('');
  }
  const disp=x=>x==null?'—':fmt(x);
  async function load(){
    const q=new URLSearchParams({date:dateEl.value});
    if($('#pred-product').value)q.set('product',$('#pred-product').value);
    if($('#pred-variation').value)q.set('variation',$('#pred-variation').value);
    const data=await api('/api/predictions?'+q);
    const jenis=dateEl.selectedOptions[0]?.dataset.jenis||'-';
    const historical=jenis==='Evaluasi Historis';
    $('#pred-badge').textContent=historical?'Evaluasi historis (rumus lama)':'Prediksi Operasional · Proyeksi stok';
    $('#pred-badge').className='badge '+(historical?'history':'success');
    $('#pred-explanation').textContent=historical?
      'Nilai historis memakai rumus lama tanpa stok historis dan bukan evaluasi keputusan berbasis stok.':
      'Untuk setiap hari: pemakaian stok berasal dari AKTUAL MANUAL jika diisi; jika kosong memakai PREDIKSI (dibulatkan ke atas). Sisa simulasi hari sebelumnya menjadi stok awal hari berikutnya. Asumsi: seluruh rekomendasi pre-packing dijalankan.';
    $('#prediction-body').innerHTML=data.map(x=>`<tr>
      <td>${disp(x.prioritas_packing)}</td><td>${esc(x.tanggal)}</td><td>${esc(x.nama_produk)}</td><td>${esc(x.nama_variasi)}</td>
      <td>${fmt(x.prediksi_penjualan)}</td>
      <td>${historical?'—':disp(x.penjualan_digunakan)}</td>
      <td class="${x.sumber_penjualan==='Aktual manual'?'source-actual':'source-prediction'}">${historical?'Evaluasi historis':esc(x.sumber_penjualan||'—')}</td>
      <td>${historical?'—':disp(x.safety_stock)}</td>
      <td>${disp(x.stok_awal_proyeksi)}</td><td>${disp(x.saran_prepacking)}</td>
      <td>${disp(x.stok_akhir_proyeksi)}</td><td>${disp(x.kekurangan_proyeksi)}</td></tr>`).join('') || '<tr><td colspan="12">Tidak ada data</td></tr>';
  }
  $('#stok-ready-zero').onclick=()=>{
    document.querySelectorAll('#stok-body .ready').forEach(el=>{el.value='0'});
  };
  $('#stok-save').onclick=async()=>{
    const btn=$('#stok-save');btn.disabled=true;
    try{
      const items=[...document.querySelectorAll('#stok-body .stok-line')].map(tr=>{
        const x=stockData[Number(tr.dataset.index)];
        return {product:x.product, variation:x.variation,
          ready_packs:tr.querySelector('.ready').value,
          raw_kg:tr.querySelector('.raw').value,
          weight_g:tr.querySelector('.weight').value};
      });
      const result=await api('/api/dss-stock',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({items})});
      await loadStock();await load();
      $('#stok-feedback').textContent=`Tersimpan ${result.saved} kombinasi. Sisa H+1 menjadi stok awal proyeksi H+2.`;
    }catch(e){showGlobal(e.message,true)}finally{btn.disabled=false}
  };
  dateEl.onchange=load;
  $('#pred-product').onchange=async()=>{
    const products=await api('/api/products');
    const vars=$('#pred-product').value?products[$('#pred-product').value]:Object.values(products).flat();
    fillSelect($('#pred-variation'),[...new Set(vars)],'Semua Variasi');await load();
  };
  $('#pred-variation').onchange=load;
  await loadStock();await refreshActualCache();drawActualRows();await load();
}
async function initResearch(){if(!await requireSuccess('#research-empty','#research-content'))return;const summary=await api('/api/summary');
  const displayRange=(start,end)=>(start&&end)?`${start} s.d. ${end}`:'Periode belum tersedia';
  $('#research-train-period').textContent=displayRange(summary.train_start,summary.train_end);
  $('#research-test-period').textContent=displayRange(summary.test_start,summary.test_end);
  if(summary.test_start)$('#research-start').value=summary.test_start;
  if(summary.test_end)$('#research-end').value=summary.test_end;
  // Dropdown tanggal hanya untuk bulan testing aktual; bukan ramalan 7 hari ke depan.
  const testDaySelect=$('#research-testing-date');
  if(summary.test_start&&summary.test_end){
    const start=new Date(summary.test_start+'T12:00:00');
    const end=new Date(summary.test_end+'T12:00:00');
    const days=[];
    for(let d=new Date(start);d<=end;d.setDate(d.getDate()+1)){
      const y=d.getFullYear(),m=String(d.getMonth()+1).padStart(2,'0'),day=String(d.getDate()).padStart(2,'0');
      days.push(`${y}-${m}-${day}`);
    }
    testDaySelect.innerHTML='<option value="">Seluruh bulan testing</option>'+days.map(d=>`<option value="${d}">${d}</option>`).join('');
  }

  if(!summary.train_start||!summary.train_end||!summary.test_start||!summary.test_end){showGlobal('Metadata periode training/testing belum tersedia. Pastikan app.py dan pipeline.py patch Auto Split sudah terpasang, lalu klik Proses Data lagi.',true)};
  const ev=await api('/api/evaluations');const selected=ev.find(x=>x.model_terpilih===1);$('#research-model').textContent=selected?.nama_model||'-';$('#evaluation-body').innerHTML=ev.map(x=>`<tr><td>${x.nama_model}</td><td>${fmt(x.mae,4)}</td><td>${fmt(x.rmse,4)}</td><td>${fmt(x.r2,4)}</td><td>${x.model_terpilih?'<span class="badge success">Terpilih</span>':'-'}</td></tr>`).join('');await loadProducts($('#research-product'),$('#research-variation'),false);async function tc(){const day=testDaySelect.value;const q=new URLSearchParams({model:$('#research-chart-model').value,product:$('#research-product').value,variation:$('#research-variation').value,start:day||$('#research-start').value,end:day||$('#research-end').value});const d=await api('/api/chart/testing?'+q);makeLineChart('#testing-chart',d.map(x=>x.tanggal),[{label:'Aktual',data:d.map(x=>x.actual),borderColor:'#2563eb',tension:.2},{label:'Prediksi',data:d.map(x=>x.prediction),borderColor:'#f97316',borderDash:[6,4],tension:.2}])}async function fi(){const d=await api('/api/feature-importance?model='+encodeURIComponent($('#fi-model').value));makeBarChart('#fi-chart',d.map(x=>x.fitur),d.map(x=>x.importance),'Feature Importance')}['research-chart-model','research-product','research-variation','research-start','research-end'].forEach(id=>$('#'+id).addEventListener('change',tc));testDaySelect.onchange=tc;['research-start','research-end'].forEach(id=>$('#'+id).addEventListener('change',()=>{testDaySelect.value=''}));$('#fi-model').onchange=fi;await tc();await fi()}
(async()=>{try{const page=document.body.dataset.page;if(page==='input')await initInput();if(page==='owner')await initOwner();if(page==='prediction')await initPrediction();if(page==='research')await initResearch()}catch(e){showGlobal(e.message,true)}})();
