/* จัดซื้อ: /procurement/requisitions, /procurement/purchase-orders (+submit/send/cancel/receipts), /procurement/goods-receipts */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDate, fmtNumber, pill, toast, todayISO, table, setupTabs, btn, viewDialog, linesDialog, formDialog, busy } = RE;
  const PR_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], PENDING: ['รออนุมัติ', 'pill pill-dotted'], APPROVED: ['อนุมัติแล้ว', 'pill pill-strong'],
    REJECTED: ['ไม่อนุมัติ', 'pill pill-muted'], ORDERED: ['ออก PO แล้ว', 'pill pill-solid'], CANCELLED: ['ยกเลิก', 'pill pill-muted'] };
  const PO_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], APPROVED: ['อนุมัติแล้ว', 'pill pill-strong'], SENT: ['ส่งผู้ขายแล้ว', 'pill pill-dotted'],
    PARTIAL_RECEIVED: ['รับบางส่วน', 'pill'], RECEIVED: ['รับครบ', 'pill pill-solid'], CANCELLED: ['ยกเลิก', 'pill pill-muted'] };
  const APPROVAL_TH = { PENDING: 'รออนุมัติ', APPROVED: 'อนุมัติแล้ว', REJECTED: 'ไม่อนุมัติ', RETURNED: 'ส่งกลับแก้ไข', CANCELLED: 'ยกเลิก' };
  const me = document.body.dataset.emp;
  let catalog = []; let suppliers = []; let warehouses = [];
  const flow = (id, st) => (id ? el('a', { href: `/app/approvals?request=${id}`, text: APPROVAL_TH[st] || '–' }) : '–');
  const run = (button, task, msg) => busy(button, async () => { try { await task(); toast(msg); } catch (err) { toast(err.message); } }).then(refresh);
  const itemsTable = (items, extra = []) => table([{ label: 'รายการ', render: (i) => `${i.item_code ? `${i.item_code} · ` : ''}${i.description}` },
    { label: 'จำนวน', num: true, key: 'quantity' }, { label: 'ราคา/หน่วย', num: true, render: (i) => fmtNumber(i.unit_price ?? i.est_unit_price) },
    { label: 'รวม', num: true, key: 'line_total' }, ...extra], items);

  // ---------- PR ----------
  async function loadPR() {
    const rows = await api('/procurement/requisitions');
    document.getElementById('pr-panel').replaceChildren(table([
      { label: 'เลขที่', cls: 'mono', key: 'pr_no' }, { label: 'วันที่', render: (r) => fmtDate(r.request_date) }, { label: 'ผู้ขอ', key: 'requested_by_name' },
      { label: 'แผนก', key: 'dept_name' }, { label: 'ยอดประมาณการ', num: true, key: 'total_amount' }, { label: 'สถานะ', render: (r) => pill(PR_STATUS, r.status) },
      { label: 'Workflow', render: (r) => flow(r.approval_request_id, r.approval_status) }, { label: 'PO', key: 'po_numbers' },
      { label: '', render: (r) => btn('ดู', 'btn-secondary', () => openPR(r.pr_id)) }], rows, { empty: 'ยังไม่มีใบขอซื้อ' }));
  }

  async function openPR(id) {
    const r = await api(`/procurement/requisitions/${id}`);
    const mine = r.requested_by_emp_id === me;
    viewDialog({ meta: `${r.pr_no} · ${fmtDate(r.request_date)}`, title: `ใบขอซื้อของ ${r.requested_by_name}`, sub: [pill(PR_STATUS, r.status), ` ${r.dept_name || ''} ${r.project_id ? `· ${r.project_id}` : ''} ${r.note ? `· ${r.note}` : ''}`],
      body: [itemsTable(r.items), el('p', { class: 'totals' }, `รวม ${fmtNumber(r.total_amount)} บาท`)],
      actions: [
        mine && r.editable ? btn('แก้ไข', 'btn-secondary', () => prForm(r)) : null,
        mine && r.status === 'DRAFT' ? btn(r.approval_status === 'RETURNED' ? 'ส่งใหม่' : 'ส่งอนุมัติ', 'btn-primary', (e) => run(e.currentTarget, async () => { await api(`/procurement/requisitions/${id}/submit`, { method: 'POST' }); document.getElementById('view-dialog').close(); }, `ส่ง ${r.pr_no} เข้า Workflow แล้ว`)) : null,
        mine && ['DRAFT', 'PENDING'].includes(r.status) ? btn('ยกเลิก', 'btn-ghost', (e) => { if (window.confirm(`ยกเลิก ${r.pr_no}?`)) run(e.currentTarget, async () => { await api(`/procurement/requisitions/${id}/cancel`, { method: 'POST' }); document.getElementById('view-dialog').close(); }, 'ยกเลิกแล้ว'); }) : null,
        r.status === 'APPROVED' && can('procurement:update') ? btn('ออกใบสั่งซื้อ', 'btn-primary', () => { document.getElementById('view-dialog').close(); poForm(null, r); }) : null] });
  }

  function prForm(pr) {
    if (document.getElementById('view-dialog').open) document.getElementById('view-dialog').close();
    linesDialog({ title: pr ? `แก้ไข ${pr.pr_no}` : 'ใบขอซื้อใหม่', catalog,
      head: [{ name: 'request_date', label: 'วันที่ขอซื้อ', type: 'date', value: pr ? pr.request_date : todayISO() },
        { name: 'project_id', label: 'โครงการ (ไม่บังคับ เช่น P001)', value: pr && pr.project_id, maxlength: 7 }, { name: 'note', label: 'วัตถุประสงค์', span: true, value: pr && pr.note }],
      items: pr ? pr.items.map((i) => ({ ...i, unit_price: i.est_unit_price })) : [],
      onSubmit: async (h, items) => {
        const body = { request_date: h.request_date, project_id: h.project_id ? h.project_id.toUpperCase() : null, note: h.note, items };
        const r = await api(pr ? `/procurement/requisitions/${pr.pr_id}` : '/procurement/requisitions', { method: pr ? 'PUT' : 'POST', body });
        toast(`บันทึก ${r.pr_no} (${fmtNumber(r.total_amount)} บาท)`); refresh();
      } });
  }

  // ---------- PO ----------
  async function loadPO() {
    if (!(can('procurement:view') || can('inventory:create'))) { document.getElementById('po-panel').replaceChildren(el('p', { class: 'muted', text: 'บัญชีนี้ยื่นใบขอซื้อได้อย่างเดียว' })); return; }
    const rows = await api('/procurement/purchase-orders');
    document.getElementById('po-panel').replaceChildren(table([
      { label: 'เลขที่', cls: 'mono', key: 'po_no' }, { label: 'วันที่', render: (r) => fmtDate(r.order_date) }, { label: 'ผู้ขาย', key: 'supplier_name' },
      { label: 'อ้าง PR', key: 'pr_no' }, { label: 'ยอดรวม', num: true, key: 'total_amount' }, { label: 'สถานะ', render: (r) => pill(PO_STATUS, r.status) },
      { label: 'Workflow', render: (r) => flow(r.approval_request_id, r.approval_status) }, { label: '', render: (r) => btn('ดู', 'btn-secondary', () => openPO(r.po_id)) }],
    rows, { empty: 'ยังไม่มีใบสั่งซื้อ' }));
  }

  async function openPO(id) {
    const p = await api(`/procurement/purchase-orders/${id}`);
    const upd = can('procurement:update');
    const close = () => document.getElementById('view-dialog').close();
    viewDialog({ meta: `${p.po_no} · ${fmtDate(p.order_date)}`, title: p.supplier_name, sub: [pill(PO_STATUS, p.status), ` ${p.pr_no ? `อ้าง ${p.pr_no} · ` : ''}ผู้ออก ${p.created_by_name || '–'}${p.approver_name ? ` · อนุมัติโดย ${p.approver_name}` : ''}`],
      body: [itemsTable(p.items, [{ label: 'รับแล้ว', num: true, key: 'received_qty' }, { label: 'ค้างรับ', num: true, key: 'remaining_qty' }]),
        el('p', { class: 'totals', text: `รวม ${fmtNumber(p.total_amount)} บาท` }),
        p.receipts.length ? table([{ label: 'ใบรับสินค้า', key: 'gr_no' }, { label: 'วันที่', render: (g) => fmtDate(g.received_date) }, { label: 'คลัง', key: 'warehouse_name' }, { label: 'ผู้รับ', key: 'received_by' }], p.receipts) : null],
      actions: [
        upd && p.editable ? btn('แก้ไข', 'btn-secondary', () => { close(); poForm(p); }) : null,
        upd && p.status === 'DRAFT' && p.approval_status !== 'PENDING' ? btn('ส่งอนุมัติ', 'btn-primary', (e) => run(e.currentTarget, async () => { await api(`/procurement/purchase-orders/${id}/submit`, { method: 'POST' }); close(); }, `ส่ง ${p.po_no} เข้า Workflow แล้ว`)) : null,
        upd && p.status === 'APPROVED' ? btn('ส่งผู้ขาย', 'btn-primary', (e) => run(e.currentTarget, async () => { await api(`/procurement/purchase-orders/${id}/send`, { method: 'POST' }); close(); }, 'บันทึกส่งผู้ขายแล้ว')) : null,
        can('inventory:create') && ['APPROVED', 'SENT', 'PARTIAL_RECEIVED'].includes(p.status) ? btn('รับสินค้า', 'btn-primary', () => { close(); receiveForm(p); }) : null,
        upd && ['DRAFT', 'APPROVED', 'SENT'].includes(p.status) ? btn('ยกเลิก', 'btn-ghost', (e) => { if (window.confirm(`ยกเลิก ${p.po_no}?`)) run(e.currentTarget, async () => { await api(`/procurement/purchase-orders/${id}/cancel`, { method: 'POST' }); close(); }, 'ยกเลิกแล้ว'); }) : null] });
  }

  function poForm(po, fromPr) {
    const items = po ? po.items : fromPr ? fromPr.items.map((i) => ({ ...i, unit_price: i.est_unit_price })) : [];
    linesDialog({ title: po ? `แก้ไข ${po.po_no}` : fromPr ? `ใบสั่งซื้อจาก ${fromPr.pr_no}` : 'ใบสั่งซื้อใหม่', catalog, items,
      head: [{ name: 'supplier_id', label: 'ผู้ขาย', type: 'select', options: suppliers.map((s) => [s.supplier_id, `${s.supplier_code} · ${s.supplier_name}`]), value: po && po.supplier_id, disabled: Boolean(po) },
        { name: 'order_date', label: 'วันที่สั่งซื้อ', type: 'date', value: po ? po.order_date : todayISO() }, { name: 'expected_date', label: 'คาดว่าได้รับ', type: 'date', value: po && po.expected_date }],
      onSubmit: async (h, lines) => {
        const body = { supplier_id: Number(h.supplier_id), order_date: h.order_date, expected_date: h.expected_date, pr_id: po ? po.pr_id : (fromPr ? fromPr.pr_id : null), items: lines };
        const r = await api(po ? `/procurement/purchase-orders/${po.po_id}` : '/procurement/purchase-orders', { method: po ? 'PUT' : 'POST', body });
        toast(`บันทึก ${r.po_no} (${fmtNumber(r.total_amount)} บาท)`); refresh();
      } });
  }

  function receiveForm(p) {
    const open = p.items.filter((i) => Number(i.remaining_qty) > 0);
    formDialog({ title: `รับสินค้า ${p.po_no}`, sub: 'ใส่จำนวนที่รับครั้งนี้ (เว้นว่าง = ไม่รับบรรทัดนั้น) ไม่เกินจำนวนค้างรับ', submitText: 'บันทึกรับสินค้า', fields: [
      { name: 'warehouse_id', label: 'คลังที่รับเข้า', type: 'select', int: true, options: warehouses.map((w) => [w.warehouse_id, `${w.warehouse_code} · ${w.warehouse_name}`]) },
      { name: 'received_date', label: 'วันที่รับ', type: 'date', required: true, value: todayISO() },
      ...open.map((i) => ({ name: `q${i.po_item_id}`, label: `${i.description} (ค้าง ${i.remaining_qty})`, type: 'number', min: 0, step: '0.01', value: i.remaining_qty, span: true })),
      { name: 'note', label: 'หมายเหตุ', span: true }],
    onSubmit: async (v) => {
      const lines = open.map((i) => ({ po_item_id: i.po_item_id, quantity_received: v[`q${i.po_item_id}`] })).filter((l) => l.quantity_received && Number(l.quantity_received) > 0);
      if (!lines.length) throw new Error('ใส่จำนวนรับอย่างน้อย 1 บรรทัด');
      const r = await api(`/procurement/purchase-orders/${p.po_id}/receipts`, { method: 'POST', body: { warehouse_id: v.warehouse_id, received_date: v.received_date, note: v.note, lines } });
      toast(`บันทึก ${r.gr_no} แล้ว · PO ${PO_STATUS[r.purchase_order.status][0]}`); refresh();
    } });
  }

  // ---------- GR ----------
  async function loadGR() {
    if (!(can('procurement:view') || can('inventory:view'))) { document.getElementById('gr-panel').replaceChildren(); return; }
    const rows = await api('/procurement/goods-receipts');
    document.getElementById('gr-panel').replaceChildren(table([{ label: 'เลขที่', cls: 'mono', key: 'gr_no' }, { label: 'วันที่', render: (g) => fmtDate(g.received_date) },
      { label: 'PO', key: 'po_no' }, { label: 'ผู้ขาย', key: 'supplier_name' }, { label: 'คลัง', key: 'warehouse_name' }, { label: 'บรรทัด', num: true, key: 'lines' },
      { label: 'ผู้รับ', key: 'received_by' }], rows, { empty: 'ยังไม่มีการรับสินค้า' }));
  }

  async function refresh() {
    try { await Promise.all([loadPR(), loadPO(), loadGR()]); } catch (err) { toast(err.message); }
  }
  setupTabs();
  document.getElementById('pc-actions').replaceChildren(
    can('procurement:create') ? btn('ยื่นใบขอซื้อ', 'btn-primary', () => prForm(null)) : null,
    can('procurement:update') ? btn('ออกใบสั่งซื้อตรง', 'btn-secondary', () => poForm(null, null)) : null);
  api('/procurement/catalog').then((c) => { catalog = c.map((i) => ({ item_id: i.item_id, label: `${i.item_code} ${i.item_name}`, name: i.item_name, price: i.unit_cost })); }).catch(() => {});
  if (can('procurement:view')) api('/procurement/suppliers').then((s) => { suppliers = s; }).catch(() => {});
  api('/inventory/lookups').then((l) => { warehouses = l.warehouses; }).catch(() => {});
  refresh();
  const prParam = new URLSearchParams(window.location.search).get('pr');
  if (prParam && /^[0-9]+$/.test(prParam)) openPR(prParam).catch(() => {});
});
