/* คลังสินค้า: /inventory/items, /inventory/movements, /inventory/transfers, /inventory/counts */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDate, fmtNumber, fmtDateTime, toast, todayISO, table, setupTabs, btn, stat, viewDialog, formDialog, busy, showError } = RE;
  const TXN_TH = { RECEIVE: 'รับเข้า', ISSUE: 'เบิกจ่าย', TRANSFER_IN: 'โอนเข้า', TRANSFER_OUT: 'โอนออก', ADJUST_IN: 'ปรับเพิ่ม', ADJUST_OUT: 'ปรับลด' };
  let items = []; let lookups = { warehouses: [], categories: [], units: [] };
  const whOptions = () => lookups.warehouses.map((w) => [w.warehouse_id, `${w.warehouse_code} · ${w.warehouse_name}`]);
  const itemOptions = () => items.map((i) => [i.item_id, `${i.item_code} · ${i.item_name} (คงเหลือ ${i.qty_on_hand})`]);

  async function loadStock() {
    const d = await api('/inventory/items');
    items = d.items;
    document.getElementById('iv-stats').replaceChildren(stat('รายการสินค้า', fmtNumber(items.length)), stat('มูลค่าคงคลัง (บาท)', fmtNumber(d.total_value)),
      stat('ต่ำกว่าจุดสั่งซื้อ', fmtNumber(d.below_reorder)));
    document.getElementById('stock-panel').replaceChildren(table([
      { label: 'รหัส', cls: 'mono', key: 'item_code' }, { label: 'สินค้า', key: 'item_name' }, { label: 'หมวด', key: 'category_name' },
      { label: 'คงเหลือรวม', num: true, render: (i) => `${fmtNumber(Number(i.qty_on_hand))} ${i.unit_name}` },
      { label: 'แยกคลัง', render: (i) => i.by_warehouse.map((b) => `${b.warehouse_code}: ${fmtNumber(Number(b.qty_on_hand))}`).join(' · ') || '–' },
      { label: 'จุดสั่งซื้อ', num: true, render: (i) => fmtNumber(Number(i.reorder_level)) }, { label: 'ต้นทุน/หน่วย', num: true, key: 'unit_cost' },
      { label: 'มูลค่า', num: true, key: 'stock_value' },
      { label: 'สถานะ', render: (i) => (i.below_reorder ? el('span', { class: 'pill pill-solid', text: 'ควรสั่งซื้อ' }) : el('span', { class: 'pill pill-strong', text: 'ปกติ' })) },
      { label: '', render: (i) => btn('ความเคลื่อนไหว', 'btn-ghost', () => loadMoves(i.item_id, true)) }], items));
  }

  async function loadMoves(itemId, focus) {
    const rows = await api(`/inventory/movements${itemId ? `?item_id=${itemId}` : ''}`);
    document.getElementById('moves-panel').replaceChildren(
      itemId ? el('p', { class: 'info-line' }, `เฉพาะสินค้า #${itemId} `, btn('ดูทั้งหมด', 'btn-ghost', () => loadMoves(null))) : null,
      table([{ label: 'เวลา', render: (t) => fmtDateTime(t.txn_date) }, { label: 'สินค้า', render: (t) => `${t.item_code} ${t.item_name}` }, { label: 'คลัง', key: 'warehouse_code' },
        { label: 'ชนิด', render: (t) => TXN_TH[t.txn_type] || t.txn_type },
        { label: 'จำนวน', num: true, render: (t) => `${['ISSUE', 'TRANSFER_OUT', 'ADJUST_OUT'].includes(t.txn_type) ? '-' : '+'}${fmtNumber(Number(t.quantity))}` },
        { label: 'โครงการ', key: 'project_id' }, { label: 'ผู้ทำรายการ', key: 'performed_by' }, { label: 'หมายเหตุ', key: 'note' }], rows, { empty: 'ไม่มีความเคลื่อนไหว' }));
    if (focus) document.querySelector('.tab[data-tab="moves"]').click();
  }

  async function loadCounts() {
    const rows = await api('/inventory/counts');
    document.getElementById('counts-panel').replaceChildren(table([{ label: 'เลขที่', cls: 'mono', key: 'count_no' }, { label: 'วันที่', render: (c) => fmtDate(c.count_date) },
      { label: 'คลัง', key: 'warehouse_code' }, { label: 'รายการ', num: true, key: 'lines' }, { label: 'มีผลต่าง', num: true, key: 'diffs' },
      { label: 'สถานะ', render: (c) => el('span', { class: c.status === 'OPEN' ? 'pill pill-dotted' : 'pill pill-muted', text: c.status === 'OPEN' ? 'กำลังนับ' : 'ปิดแล้ว' }) },
      { label: '', render: (c) => btn(c.status === 'OPEN' ? 'บันทึกผลนับ' : 'ดู', 'btn-secondary', () => openCount(c.count_id)) }], rows, { empty: 'ยังไม่มีการตรวจนับ' }));
  }

  async function openCount(id) {
    const c = await api(`/inventory/counts/${id}`);
    const editable = c.status === 'OPEN' && can('inventory:update');
    const inputs = new Map();
    const body = table([{ label: 'สินค้า', render: (l) => `${l.item_code} ${l.item_name}` }, { label: 'ยอดในระบบ', num: true, render: (l) => fmtNumber(Number(l.system_qty)) },
      { label: 'นับได้', num: true, render: (l) => {
        if (!editable) return fmtNumber(Number(l.counted_qty));
        const i = el('input', { type: 'number', min: '0', step: '0.01', value: Number(l.counted_qty), 'aria-label': `จำนวนนับ ${l.item_code}` });
        inputs.set(l.item_id, i); return i;
      } },
      { label: 'ผลต่าง', num: true, render: (l) => fmtNumber(Number(l.diff_qty)) }, { label: 'มูลค่าผลต่าง', num: true, key: 'diff_value' }], c.lines);
    const save = async () => {
      const lines = [...inputs].map(([item_id, i]) => ({ item_id, counted_qty: i.value || '0' }));
      await api(`/inventory/counts/${id}/lines`, { method: 'PUT', body: { lines } });
    };
    const fail = (err) => showError(document.getElementById('vd-error'), err);
    viewDialog({ meta: `${c.count_no} · ${c.warehouse_code}`, title: `ตรวจนับ ${c.warehouse_name}`, sub: `${fmtDate(c.count_date)} · ผู้นับ ${c.counted_by || '–'}`, body: [body],
      actions: editable ? [btn('บันทึกผลนับ', 'btn-secondary', (e) => busy(e.currentTarget, async () => { try { await save(); toast('บันทึกผลนับแล้ว'); openCount(id); } catch (err) { fail(err); } })),
        btn('ปิดการตรวจนับและปรับยอด', 'btn-primary', (e) => {
          if (!window.confirm('ปิดการตรวจนับ? ระบบจะสร้างรายการปรับยอดตามผลต่าง (แก้ไขภายหลังไม่ได้)')) return;
          busy(e.currentTarget, async () => { try { await save(); await api(`/inventory/counts/${id}/close`, { method: 'POST' }); toast('ปิดการตรวจนับและปรับยอดแล้ว'); refresh(); openCount(id); } catch (err) { fail(err); } });
        })] : [] });
  }

  function moveForm() {
    formDialog({ title: 'เบิกจ่าย / รับเข้า', sub: 'เบิกจ่ายเกินยอดคงเหลือไม่ได้ · รับจากใบสั่งซื้อให้ใช้หน้าจัดซื้อ', fields: [
      { name: 'txn_type', label: 'ชนิด', type: 'select', options: [['ISSUE', 'เบิกจ่าย'], ['RECEIVE', 'รับเข้า (นอกใบสั่งซื้อ)']] },
      { name: 'item_id', label: 'สินค้า', type: 'select', int: true, options: itemOptions(), span: true }, { name: 'warehouse_id', label: 'คลัง', type: 'select', int: true, options: whOptions() },
      { name: 'quantity', label: 'จำนวน', type: 'number', min: 0.01, step: '0.01', required: true }, { name: 'project_id', label: 'โครงการ (ไม่บังคับ)', maxlength: 7 },
      { name: 'note', label: 'เหตุผล/หมายเหตุ', required: true, span: true }],
    onSubmit: async (v) => { if (v.project_id) v.project_id = v.project_id.toUpperCase(); const r = await api('/inventory/movements', { method: 'POST', body: v }); toast(`บันทึกแล้ว คงเหลือ ${r.qty_on_hand}`); refresh(); } });
  }

  function transferForm() {
    formDialog({ title: 'โอนย้ายระหว่างคลัง', fields: [
      { name: 'item_id', label: 'สินค้า', type: 'select', int: true, options: itemOptions(), span: true },
      { name: 'from_warehouse_id', label: 'จากคลัง', type: 'select', int: true, options: whOptions() }, { name: 'to_warehouse_id', label: 'ไปคลัง', type: 'select', int: true, options: whOptions(), value: lookups.warehouses[1] && lookups.warehouses[1].warehouse_id },
      { name: 'quantity', label: 'จำนวน', type: 'number', min: 0.01, step: '0.01', required: true }, { name: 'note', label: 'หมายเหตุ', span: true }],
    onSubmit: async (v) => { if (v.from_warehouse_id === v.to_warehouse_id) throw new Error('คลังต้นทางและปลายทางต้องต่างกัน'); await api('/inventory/transfers', { method: 'POST', body: v }); toast('โอนย้ายแล้ว'); refresh(); } });
  }

  function itemForm() {
    formDialog({ title: 'เพิ่มสินค้าในทะเบียน', fields: [
      { name: 'item_code', label: 'รหัสสินค้า (A-Z 0-9 -)', required: true, maxlength: 30 }, { name: 'item_name', label: 'ชื่อสินค้า', required: true, span: true },
      { name: 'category_id', label: 'หมวด', type: 'select', int: true, options: lookups.categories.map((c) => [c.category_id, c.category_name]) },
      { name: 'unit_id', label: 'หน่วยนับ', type: 'select', int: true, options: lookups.units.map((u) => [u.unit_id, u.unit_name]) },
      { name: 'reorder_level', label: 'จุดสั่งซื้อ', type: 'number', min: 0, step: '0.01', value: 0 }, { name: 'unit_cost', label: 'ต้นทุน/หน่วย (บาท)', type: 'number', min: 0, step: '0.01', value: 0 }],
    onSubmit: async (v) => { v.item_code = v.item_code.toUpperCase(); await api('/inventory/items', { method: 'POST', body: v }); toast('เพิ่มสินค้าแล้ว'); refresh(); } });
  }

  function countForm() {
    formDialog({ title: 'เปิดใบตรวจนับ', sub: 'ระบบบันทึกยอดในระบบ ณ ตอนนี้ของทุกสินค้าในคลัง แล้วให้กรอกจำนวนที่นับได้', fields: [
      { name: 'warehouse_id', label: 'คลัง', type: 'select', int: true, options: whOptions() }, { name: 'count_date', label: 'วันที่ตรวจนับ', type: 'date', required: true, value: todayISO() }],
    onSubmit: async (v) => { const c = await api('/inventory/counts', { method: 'POST', body: v }); toast(`เปิด ${c.count_no} แล้ว`); await refresh(); openCount(c.count_id); } });
  }

  async function refresh() {
    try { await Promise.all([loadStock(), loadMoves(null), loadCounts()]); } catch (err) { toast(err.message); }
  }
  setupTabs();
  document.getElementById('iv-actions').replaceChildren(
    can('inventory:create') ? btn('เบิกจ่าย/รับเข้า', 'btn-primary', moveForm) : null, can('inventory:create') ? btn('โอนย้าย', 'btn-secondary', transferForm) : null,
    can('inventory:update') ? btn('เปิดใบตรวจนับ', 'btn-secondary', countForm) : null, can('inventory:create') ? btn('เพิ่มสินค้า', 'btn-ghost', itemForm) : null);
  api('/inventory/lookups').then((l) => { lookups = l; }).catch(() => {});
  refresh();
});
