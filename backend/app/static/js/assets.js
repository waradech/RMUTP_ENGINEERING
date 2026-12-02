/* ทรัพย์สิน: /assets, /assets/{id} (+maintenance, transfers, dispose) */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDate, fmtNumber, pill, toast, todayISO, table, btn, stat, viewDialog, formDialog } = RE;
  const STATUS = { IN_USE: ['ใช้งาน', 'pill pill-strong'], IN_STORAGE: ['เก็บในคลัง', 'pill pill-dotted'], UNDER_REPAIR: ['ซ่อมบำรุง', 'pill pill-solid'], DISPOSED: ['จำหน่ายแล้ว', 'pill pill-muted'] };
  let categories = []; let employees = []; let depts = [];

  async function load() {
    const st = document.getElementById('as-status').value;
    const d = await api(`/assets${st ? `?status=${st}` : ''}`);
    categories = d.categories;
    document.getElementById('as-stats').replaceChildren(stat('จำนวนทรัพย์สิน', fmtNumber(d.assets.length)), stat('ราคาทุนรวม (บาท)', fmtNumber(d.total_cost)),
      stat('มูลค่าตามบัญชี (บาท)', fmtNumber(d.total_book_value), 'หลังหักค่าเสื่อมสะสม (จำลอง)'));
    document.getElementById('as-table').replaceChildren(table([{ label: 'รหัส', cls: 'mono', key: 'asset_code' }, { label: 'ทรัพย์สิน', key: 'asset_name' },
      { label: 'หมวด', key: 'category_name' }, { label: 'ผู้ถือครอง', key: 'custodian_name' }, { label: 'แผนก', key: 'dept_name' },
      { label: 'ราคาซื้อ', num: true, key: 'purchase_price' }, { label: 'ค่าเสื่อมสะสม', num: true, key: 'accumulated_depreciation' }, { label: 'มูลค่าตามบัญชี', num: true, key: 'book_value' },
      { label: 'สถานะ', render: (a) => pill(STATUS, a.status) }, { label: '', render: (a) => btn('ดู', 'btn-secondary', () => open(a.asset_id)) }], d.assets));
  }

  async function open(id) {
    const a = await api(`/assets/${id}`);
    const active = a.status !== 'DISPOSED' && can('asset:update');
    viewDialog({ meta: `${a.asset_code} · ${a.category_name}`, title: a.asset_name, sub: [pill(STATUS, a.status), ` ผู้ถือครอง ${a.custodian_name || '–'} · ${a.dept_name || '–'}`],
      body: [el('dl', { class: 'kv' }, ...[['ราคาซื้อ', fmtNumber(a.purchase_price)], ['วันที่ซื้อ', fmtDate(a.purchase_date)], ['มูลค่าซาก', fmtNumber(a.salvage_value)],
        ['อายุใช้งาน', `${a.useful_life_years} ปี (ใช้ไป ${a.months_used} เดือน)`], ['ค่าเสื่อม/เดือน', fmtNumber(a.monthly_depreciation)],
        ['ค่าเสื่อมสะสม', fmtNumber(a.accumulated_depreciation)], ['มูลค่าตามบัญชี', fmtNumber(a.book_value)], ['ผู้ขาย', a.supplier_name || '–']]
        .flatMap(([k, v]) => [el('dt', { text: k }), el('dd', { text: v })])),
      el('h3', { text: 'ประวัติซ่อมบำรุง' }), table([{ label: 'วันที่', render: (m) => fmtDate(m.maintenance_date) }, { label: 'รายละเอียด', key: 'description' },
        { label: 'ค่าใช้จ่าย', num: true, key: 'cost' }, { label: 'ผู้ดำเนินการ', key: 'performed_by' }, { label: 'ครั้งถัดไป', render: (m) => fmtDate(m.next_due_date) }], a.maintenance),
      el('h3', { text: 'ประวัติโอนย้าย' }), table([{ label: 'วันที่', render: (t) => fmtDate(t.transfer_date) }, { label: 'จาก', render: (t) => `${t.from_emp_name || '–'} / ${t.from_dept_name || '–'}` },
        { label: 'ไป', render: (t) => `${t.to_emp_name || '–'} / ${t.to_dept_name || '–'}` }, { label: 'เหตุผล', key: 'reason' }], a.transfers)],
      actions: active ? [btn('บันทึกซ่อมบำรุง', 'btn-secondary', () => maintForm(a)), btn('โอนย้าย', 'btn-primary', () => transferForm(a)),
        btn('จำหน่าย', 'btn-ghost', () => disposeForm(a))] : [] });
  }

  function maintForm(a) {
    formDialog({ title: `ซ่อมบำรุง ${a.asset_code}`, fields: [{ name: 'maintenance_date', label: 'วันที่', type: 'date', required: true, value: todayISO() },
      { name: 'cost', label: 'ค่าใช้จ่าย (บาท)', type: 'number', min: 0, step: '0.01', value: 0 }, { name: 'description', label: 'รายละเอียด', required: true, span: true },
      { name: 'performed_by', label: 'ผู้ดำเนินการ' }, { name: 'next_due_date', label: 'กำหนดครั้งถัดไป', type: 'date' },
      { name: 'set_status', label: 'สถานะหลังบันทึก', type: 'select', options: [['', '— คงเดิม —'], ['UNDER_REPAIR', 'ซ่อมบำรุง'], ['IN_USE', 'ใช้งาน'], ['IN_STORAGE', 'เก็บในคลัง']] }],
    onSubmit: async (v) => { await api(`/assets/${a.asset_id}/maintenance`, { method: 'POST', body: v }); toast('บันทึกซ่อมบำรุงแล้ว'); await load(); open(a.asset_id); } });
  }

  function transferForm(a) {
    formDialog({ title: `โอนย้าย ${a.asset_code}`, sub: `ปัจจุบัน: ${a.custodian_name || '–'} / ${a.dept_name || '–'} · ไม่ระบุแผนก = ใช้แผนกของผู้รับ`, fields: [
      { name: 'to_emp_id', label: 'ผู้ถือครองใหม่', type: 'select', options: [['', '— ไม่เปลี่ยน/ไม่มีผู้ถือครอง —'], ...employees.map((e) => [e.emp_id, `${e.emp_id} · ${e.full_name}`])], span: true },
      { name: 'to_dept_id', label: 'แผนกใหม่', type: 'select', int: true, options: [['', '— ตามผู้ถือครอง —'], ...depts.map((d) => [d.dept_id, d.dept_name])] },
      { name: 'transfer_date', label: 'วันที่โอน', type: 'date', required: true, value: todayISO() }, { name: 'reason', label: 'เหตุผล', required: true, span: true }],
    onSubmit: async (v) => { await api(`/assets/${a.asset_id}/transfers`, { method: 'POST', body: v }); toast('โอนย้ายแล้ว'); await load(); open(a.asset_id); } });
  }

  function disposeForm(a) {
    formDialog({ title: `จำหน่าย ${a.asset_code}`, sub: 'จำหน่ายแล้วแก้ไขต่อไม่ได้', submitText: 'ยืนยันจำหน่าย', fields: [{ name: 'reason', label: 'เหตุผล', required: true, span: true }],
      onSubmit: async (v) => { await api(`/assets/${a.asset_id}/dispose`, { method: 'POST', body: v }); toast('จำหน่ายแล้ว'); await load(); open(a.asset_id); } });
  }

  function createForm() {
    formDialog({ title: 'ขึ้นทะเบียนทรัพย์สิน', fields: [{ name: 'asset_name', label: 'ชื่อทรัพย์สิน', required: true, span: true },
      { name: 'asset_category_id', label: 'หมวด', type: 'select', int: true, options: categories.map((c) => [c.asset_category_id, `${c.category_name} (${c.default_useful_life_years} ปี)`]) },
      { name: 'purchase_price', label: 'ราคาซื้อ (บาท)', type: 'number', min: 1, step: '0.01', required: true }, { name: 'purchase_date', label: 'วันที่ซื้อ', type: 'date', required: true, value: todayISO() },
      { name: 'salvage_value', label: 'มูลค่าซาก (บาท)', type: 'number', min: 0, step: '0.01', value: 0 }, { name: 'useful_life_years', label: 'อายุใช้งาน (ปี) ไม่ระบุ = ตามหมวด', type: 'number', int: true, min: 1, max: 50 },
      { name: 'custodian_emp_id', label: 'ผู้ถือครอง', type: 'select', options: [['', '— ไม่ระบุ —'], ...employees.map((e) => [e.emp_id, `${e.emp_id} · ${e.full_name}`])], span: true },
      { name: 'status', label: 'สถานะ', type: 'select', options: [['IN_USE', 'ใช้งาน'], ['IN_STORAGE', 'เก็บในคลัง']] }],
    onSubmit: async (v) => { const a = await api('/assets', { method: 'POST', body: v }); toast(`ขึ้นทะเบียน ${a.asset_code} แล้ว`); load(); } });
  }

  document.getElementById('as-status').addEventListener('change', load);
  if (can('asset:create')) document.getElementById('as-actions').replaceChildren(btn('ขึ้นทะเบียนทรัพย์สิน', 'btn-primary', createForm));
  api('/assets/lookups').then((l) => { employees = l.employees; depts = l.departments; }).catch(() => {});
  load().catch((err) => toast(err.message));
});
