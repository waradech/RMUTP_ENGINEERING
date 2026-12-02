/* รายงาน: GET /reports, /reports/{key}, /reports/{key}/export (CSV) */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, fmtNumber, toast, table, fillSelect, showError } = RE;
  const keySel = document.getElementById('rp-key');
  const exportLink = document.getElementById('rp-export');
  let catalog = { reports: [], can_export: false };

  const current = () => catalog.reports.find((r) => r.key === keySel.value);
  function params() {
    const p = new URLSearchParams();
    const r = current();
    if (r.filters.includes('date')) { const f = document.getElementById('rp-from').value; const t = document.getElementById('rp-to').value; if (f) p.set('date_from', f); if (t) p.set('date_to', t); }
    if (r.filters.includes('dept') && document.getElementById('rp-dept').value) p.set('dept_id', document.getElementById('rp-dept').value);
    if (r.filters.includes('status') && document.getElementById('rp-status').value) p.set('status', document.getElementById('rp-status').value);
    return p;
  }
  function syncFilters() {
    const r = current();
    if (!r) return;
    document.querySelectorAll('[data-filter]').forEach((f) => { f.hidden = !r.filters.includes(f.dataset.filter); });
    fillSelect(document.getElementById('rp-status'), r.statuses, { value: (s) => s, label: (s) => s, placeholder: 'ทุกสถานะ' });
    exportLink.hidden = true;
  }
  async function show() {
    const r = current();
    if (!r) return;
    const f = document.getElementById('rp-from').value; const t = document.getElementById('rp-to').value;
    if (f && t && t < f) { toast('วันที่สิ้นสุดต้องไม่ก่อนวันที่เริ่ม'); return; }
    try {
      const d = await api(`/reports/${r.key}?${params()}`);
      document.getElementById('rp-count').textContent = `${d.title} · ${fmtNumber(d.count)} แถว${d.count >= 500 ? ' (แสดง 500 แถวแรก ส่งออก CSV ได้ครบ)' : ''}`;
      document.getElementById('rp-table').replaceChildren(table(d.columns.map((c) => ({ label: c.label, key: c.key, num: d.rows.length && typeof d.rows[0][c.key] === 'number' })), d.rows));
      if (catalog.can_export) { exportLink.href = `/reports/${r.key}/export?${params()}`; exportLink.hidden = false; }
    } catch (err) { document.getElementById('rp-table').replaceChildren(el('p', { class: 'form-error', text: err.message })); }
  }

  document.getElementById('rp-form').addEventListener('submit', (e) => { e.preventDefault(); show(); });
  keySel.addEventListener('change', () => { syncFilters(); show(); });
  api('/reports').then((c) => {
    catalog = c;
    fillSelect(keySel, c.reports, { value: (r) => r.key, label: (r) => r.title });
    fillSelect(document.getElementById('rp-dept'), c.departments, { value: (d) => d.dept_id, label: (d) => d.dept_name, placeholder: 'ทุกแผนก' });
    if (!c.reports.length) { document.getElementById('rp-table').replaceChildren(el('p', { class: 'muted', text: 'บัญชีนี้ไม่มีสิทธิ์ของโมดูลใดที่มีรายงาน' })); return; }
    syncFilters(); show();
  }).catch((err) => showError(document.getElementById('rp-table'), err));
});
