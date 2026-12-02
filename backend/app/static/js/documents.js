/* เอกสาร: /documents, /documents/{id}, PUT /documents/{id}/versions?filename=, /documents/versions/{id}/download, submit, archive */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtNumber, fmtDateTime, pill, toast, table, btn, viewDialog, formDialog, busy, showError } = RE;
  const STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], PENDING: ['รออนุมัติ', 'pill pill-dotted'], APPROVED: ['อนุมัติแล้ว', 'pill pill-strong'],
    REJECTED: ['ไม่อนุมัติ', 'pill pill-muted'], RETURNED: ['ส่งกลับแก้ไข', 'pill pill-dashed'], ARCHIVED: ['จัดเก็บแล้ว', 'pill pill-solid'] };
  const me = document.body.dataset.emp;
  let meta = { categories: [], allowed_extensions: [], max_bytes: 10485760 };
  const size = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

  async function load() {
    const p = new URLSearchParams();
    const q = document.getElementById('dc-q').value.trim(); const c = document.getElementById('dc-cat').value; const s = document.getElementById('dc-status').value;
    if (q) p.set('q', q); if (c) p.set('category_id', c); if (s) p.set('status', s);
    const d = await api(`/documents?${p}`);
    if (!meta.categories.length) {
      meta = d;
      d.categories.forEach((x) => document.getElementById('dc-cat').append(el('option', { value: x.category_id, text: x.category_name })));
    }
    document.getElementById('dc-table').replaceChildren(table([{ label: 'เลขที่', cls: 'mono', key: 'document_no' }, { label: 'ชื่อเอกสาร', key: 'title' },
      { label: 'หมวด', key: 'category_name' }, { label: 'โครงการ', key: 'project_id' }, { label: 'ผู้สร้าง', key: 'created_by_name' },
      { label: 'เวอร์ชันล่าสุด', num: true, render: (x) => (x.latest_version ? `v${x.latest_version}` : '–') }, { label: 'สถานะ', render: (x) => pill(STATUS, x.status) },
      { label: '', render: (x) => btn('ดู', 'btn-secondary', () => open(x.document_id)) }], d.documents, { empty: 'ไม่พบเอกสาร' }));
  }

  async function open(id) {
    const d = await api(`/documents/${id}`);
    const mine = d.created_by_emp_id === me;
    const canUpload = (mine || can('document:update')) && ['DRAFT', 'RETURNED', 'APPROVED'].includes(d.status);
    const file = el('input', { type: 'file', accept: meta.allowed_extensions.join(','), 'aria-label': 'เลือกไฟล์' });
    const note = el('input', { maxlength: 300, placeholder: 'บันทึกการเปลี่ยนแปลง', 'aria-label': 'บันทึกการเปลี่ยนแปลง' });
    const upload = el('div', { class: 'toolbar' }, el('div', { class: 'field field-grow' }, el('label', { text: `อัปโหลดเวอร์ชันใหม่ (${meta.allowed_extensions.join(' ')} ≤ ${size(meta.max_bytes)})` }), file),
      el('div', { class: 'field field-grow' }, el('label', { text: 'หมายเหตุ' }), note),
      btn('อัปโหลด', 'btn-primary', (e) => {
        const f = file.files[0]; const err = document.getElementById('vd-error');
        if (!f) { showError(err, new Error('เลือกไฟล์ก่อน')); return; }
        const ext = `.${f.name.split('.').pop().toLowerCase()}`;
        if (!meta.allowed_extensions.includes(ext)) { showError(err, new Error(`ไม่รองรับไฟล์ ${ext}`)); return; }
        if (f.size > meta.max_bytes) { showError(err, new Error(`ไฟล์ใหญ่เกิน ${size(meta.max_bytes)}`)); return; }
        if (!f.size) { showError(err, new Error('ไฟล์ว่าง')); return; }
        const qs = new URLSearchParams({ filename: f.name }); if (note.value.trim()) qs.set('change_note', note.value.trim());
        busy(e.currentTarget, async () => {
          try { await api(`/documents/${id}/versions?${qs}`, { method: 'PUT', file: f }); toast('อัปโหลดแล้ว'); load(); open(id); } catch (x) { showError(err, x); }
        });
      }));
    viewDialog({ meta: `${d.document_no} · ${d.category_name}`, title: d.title, sub: [pill(STATUS, d.status), ` ผู้สร้าง ${d.created_by_name}${d.project_id ? ` · ${d.project_id}` : ''}`,
      d.approval_request_id ? [' · ', el('a', { href: `/app/approvals?request=${d.approval_request_id}`, text: 'ดู Workflow' })] : ''],
      body: [d.description ? el('p', { class: 'ann-body', text: d.description }) : null,
        table([{ label: 'เวอร์ชัน', render: (v) => `v${v.version_no}` }, { label: 'ไฟล์', key: 'file_name' }, { label: 'ขนาด', num: true, render: (v) => size(v.file_size_bytes) },
          { label: 'ผู้อัปโหลด', key: 'uploaded_by' }, { label: 'เวลา', render: (v) => fmtDateTime(v.uploaded_at) }, { label: 'หมายเหตุ', key: 'change_note' },
          { label: '', render: (v) => (v.file_available ? el('a', { class: 'btn btn-sm btn-secondary', href: v.download_url, text: 'ดาวน์โหลด' }) : el('span', { class: 'muted small', text: 'ไม่มีไฟล์ในที่เก็บ' })) }],
        d.versions, { empty: 'ยังไม่มีไฟล์' }),
        canUpload ? upload : null,
        d.status === 'APPROVED' && canUpload ? el('p', { class: 'muted small', text: 'อัปโหลดเวอร์ชันใหม่หลังอนุมัติ เอกสารจะกลับเป็นร่างและต้องส่งอนุมัติใหม่' }) : null],
      actions: [
        mine && ['DRAFT', 'RETURNED'].includes(d.status) ? btn(d.status === 'RETURNED' ? 'ส่งใหม่' : 'ส่งอนุมัติ', 'btn-primary', (e) => busy(e.currentTarget, async () => {
          try { await api(`/documents/${id}/submit`, { method: 'POST' }); toast('ส่งเข้า Workflow แล้ว'); load(); open(id); } catch (x) { showError(document.getElementById('vd-error'), x); }
        })) : null,
        d.status === 'APPROVED' && can('document:approve') ? btn('จัดเก็บ (Archive)', 'btn-secondary', (e) => busy(e.currentTarget, async () => {
          try { await api(`/documents/${id}/archive`, { method: 'POST' }); toast('จัดเก็บแล้ว'); load(); open(id); } catch (x) { showError(document.getElementById('vd-error'), x); }
        })) : null] });
  }

  function createForm() {
    formDialog({ title: 'สร้างเอกสาร', sub: 'สร้างแล้วเปิดเอกสารเพื่ออัปโหลดไฟล์', fields: [{ name: 'title', label: 'ชื่อเอกสาร', required: true, span: true, maxlength: 250 },
      { name: 'category_id', label: 'หมวด', type: 'select', int: true, options: meta.categories.map((c) => [c.category_id, c.category_name]) },
      { name: 'project_id', label: 'โครงการ (ไม่บังคับ)', maxlength: 7 }, { name: 'description', label: 'รายละเอียด', type: 'textarea', span: true }],
    onSubmit: async (v) => { if (v.project_id) v.project_id = v.project_id.toUpperCase(); const d = await api('/documents', { method: 'POST', body: v }); toast(`สร้าง ${d.document_no} แล้ว`); await load(); open(d.document_id); } });
  }

  let t;
  document.getElementById('dc-q').addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 300); });
  ['dc-cat', 'dc-status'].forEach((id) => document.getElementById(id).addEventListener('change', load));
  if (can('document:create')) document.getElementById('dc-actions').replaceChildren(btn('สร้างเอกสาร', 'btn-primary', createForm));
  load().catch((err) => toast(err.message));
  const docParam = new URLSearchParams(window.location.search).get('document');
  if (docParam && /^[0-9]+$/.test(docParam)) open(docParam).catch(() => {});
});
