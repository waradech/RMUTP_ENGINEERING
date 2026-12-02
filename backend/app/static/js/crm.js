/* CRM & งานขาย: /crm/customers, /crm/contacts, /crm/leads, /crm/opportunities, /crm/quotations, /crm/contracts */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDate, fmtNumber, pill, busy, showError, toast, setupDialog, fillSelect, todayISO, formDialog, lineTotal, percentOf } = RE;
  const CUST_STATUS = { ACTIVE: ['ลูกค้าปัจจุบัน', 'pill pill-strong'], PROSPECT: ['ลูกค้าเป้าหมาย', 'pill pill-dotted'], INACTIVE: ['ไม่ใช้งาน', 'pill pill-muted'] };
  const LEAD_STATUS = { NEW: ['ใหม่', 'pill pill-dotted'], CONTACTED: ['ติดต่อแล้ว', 'pill'], QUALIFIED: ['ผ่านการคัดกรอง', 'pill pill-strong'],
    LOST: ['ไม่สำเร็จ', 'pill pill-muted'], CONVERTED: ['เป็นลูกค้าแล้ว', 'pill pill-solid'] };
  const STAGE_TH = { PROSPECT: 'ลูกค้าเป้าหมาย', QUALIFICATION: 'คัดกรอง', PROPOSAL: 'เสนอราคา', NEGOTIATION: 'เจรจา', WON: 'ปิดการขายได้', LOST: 'ไม่สำเร็จ' };
  const Q_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], SENT: ['ส่งลูกค้าแล้ว', 'pill pill-dotted'], ACCEPTED: ['ลูกค้ายอมรับ', 'pill pill-strong'],
    REJECTED: ['ลูกค้าปฏิเสธ', 'pill pill-muted'], EXPIRED: ['หมดอายุ', 'pill pill-muted'] };
  const K_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], ACTIVE: ['มีผล', 'pill pill-strong'], COMPLETED: ['สิ้นสุดตามสัญญา', 'pill pill-muted'], TERMINATED: ['ยกเลิกสัญญา', 'pill pill-solid'] };
  const APPROVAL_TH = { PENDING: 'รออนุมัติ', APPROVED: 'อนุมัติแล้ว', REJECTED: 'ไม่อนุมัติ', RETURNED: 'ส่งกลับแก้ไข', CANCELLED: 'ยกเลิก' };
  const custDialog = document.getElementById('cust-dialog');
  const quoteDialog = document.getElementById('quote-dialog');
  setupDialog(custDialog); setupDialog(quoteDialog);
  let customers = []; let services = []; let opps = []; let vatRate = 7; let editingQuote = null;
  const dtFmt = new Intl.DateTimeFormat('th-TH', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Bangkok' });
  const custOptions = () => customers.map((c) => [c.customer_id, `${c.customer_code} · ${c.company_name}`]);
  const act = (label, cls, fn) => el('button', { class: `btn btn-sm ${cls}`, type: 'button', text: label, onclick: fn });
  const run = (button, task, message, after) => busy(button, async () => { try { await task(); if (message) toast(message); } catch (err) { toast(err.message); } }).then(after);

  // ---------- ลูกค้า ----------
  async function loadCustomers() {
    const params = new URLSearchParams();
    const q = document.getElementById('cust-q').value.trim(); const st = document.getElementById('cust-status').value;
    if (q) params.set('q', q); if (st) params.set('status', st);
    customers = await api(`/crm/customers?${params}`);
    document.querySelector('#cust-table tbody').replaceChildren(...customers.map((c) => el('tr', {},
      el('td', { class: 'mono', text: c.customer_code }), el('td', { text: c.company_name }), el('td', { text: c.industry || '–' }),
      el('td', {}, pill(CUST_STATUS, c.status)), el('td', { class: 'num', text: fmtNumber(c.contacts) }), el('td', { class: 'num', text: fmtNumber(c.pipeline_value) }),
      el('td', { class: 'num', text: fmtNumber(c.active_contracts) }),
      el('td', { class: 'col-actions' }, act('รายละเอียด', 'btn-secondary', () => openCustomer(c.customer_id))))));
  }
  let custTimer;
  document.getElementById('cust-q').addEventListener('input', () => { clearTimeout(custTimer); custTimer = setTimeout(loadCustomers, 300); });
  document.getElementById('cust-status').addEventListener('change', loadCustomers);

  function customerForm(c) {
    formDialog({ title: c ? `แก้ไขลูกค้า ${c.customer_code}` : 'เพิ่มลูกค้า', fields: [
      { name: 'company_name', label: 'ชื่อบริษัท', required: true, span: true, value: c && c.company_name, maxlength: 200 },
      { name: 'tax_id', label: 'เลขผู้เสียภาษี (สมมติ)', value: c && c.tax_id, maxlength: 20 }, { name: 'industry', label: 'อุตสาหกรรม', value: c && c.industry, maxlength: 80 },
      { name: 'phone', label: 'โทรศัพท์', value: c && c.phone, maxlength: 30 }, { name: 'email', label: 'อีเมล', type: 'email', value: c && c.email, maxlength: 150 },
      { name: 'status', label: 'สถานะ', type: 'select', options: Object.entries(CUST_STATUS).map(([k, [l]]) => [k, l]), value: c ? c.status : 'PROSPECT' },
      { name: 'address', label: 'ที่อยู่', type: 'textarea', span: true, value: c && c.address, max: 1000 }],
    onSubmit: async (v) => {
      const r = await api(c ? `/crm/customers/${c.customer_id}` : '/crm/customers', { method: c ? 'PATCH' : 'POST', body: v });
      toast(c ? 'บันทึกข้อมูลลูกค้าแล้ว' : `เพิ่มลูกค้า ${r.customer_code} แล้ว`); await loadCustomers(); if (c) openCustomer(c.customer_id);
    } });
  }

  async function openCustomer(id) {
    const c = await api(`/crm/customers/${id}`);
    document.getElementById('cd-code').textContent = c.customer_code;
    document.getElementById('cd-title').textContent = c.company_name;
    document.getElementById('cd-sub').replaceChildren(pill(CUST_STATUS, c.status), ` ${c.industry || ''} · ${c.phone || '–'} · ${c.email || '–'}`);
    const section = (title, ...kids) => el('section', {}, el('h3', { text: title }), ...kids);
    const table = (heads, rows, empty) => el('div', { class: 'table-wrap' }, el('table', { class: 'data-table' },
      el('thead', {}, el('tr', {}, heads.map((h) => el('th', { scope: 'col', text: h })))),
      el('tbody', {}, rows.length ? rows : [el('tr', {}, el('td', { colspan: String(heads.length), class: 'muted', text: empty }))])));
    const contacts = table(['ชื่อ', 'ตำแหน่ง', 'อีเมล', 'โทร', ''], c.contacts.map((x) => el('tr', {},
      el('td', {}, x.full_name, x.is_primary ? [' ', el('span', { class: 'pill pill-strong', text: 'ผู้ติดต่อหลัก' })] : null), el('td', { text: x.job_title || '–' }),
      el('td', { text: x.email || '–' }), el('td', { text: x.phone || '–' }),
      el('td', { class: 'col-actions' }, el('div', { class: 'row-actions' },
        can('crm:update') ? act('แก้ไข', 'btn-ghost', () => contactForm(c, x)) : null,
        can('crm:delete') ? act('ยกเลิก', 'btn-ghost', (e) => { if (window.confirm(`ยกเลิกผู้ติดต่อ ${x.full_name}?`)) run(e.currentTarget, () => api(`/crm/contacts/${x.contact_id}`, { method: 'DELETE' }), 'ยกเลิกผู้ติดต่อแล้ว', () => openCustomer(id)); }) : null)))), 'ยังไม่มีผู้ติดต่อ');
    const interactions = el('ol', { class: 'timeline' }, c.interactions.map((i, n) => el('li', { class: n === 0 ? 'is-latest' : '' },
      el('span', { class: 'when', text: `${dtFmt.format(new Date(i.interacted_at))} · ${i.interaction_type} · ${i.emp_name || '–'}${i.contact_name ? ` กับ ${i.contact_name}` : ''}` }),
      el('span', { class: 'what', text: i.subject }), i.detail ? el('span', { class: 'muted small', text: ` · ${i.detail}` }) : null)));
    const head = el('div', { class: 'row-actions' },
      can('crm:update') ? act('แก้ไขข้อมูลลูกค้า', 'btn-secondary', () => customerForm(c)) : null,
      can('crm:create') ? act('เพิ่มผู้ติดต่อ', 'btn-secondary', () => contactForm(c, null)) : null,
      can('crm:create') ? act('บันทึกการติดต่อ', 'btn-primary', () => interactionForm(c)) : null);
    document.getElementById('cd-body').replaceChildren(head,
      section('ผู้ติดต่อ', contacts),
      section('ประวัติการติดต่อ', c.interactions.length ? interactions : el('p', { class: 'muted', text: 'ยังไม่มีประวัติ' })),
      section('โอกาสขาย', table(['เรื่อง', 'ขั้น', 'มูลค่า', 'โอกาส'], c.opportunities.map((o) => el('tr', {}, el('td', { text: o.title }), el('td', { text: STAGE_TH[o.stage] }),
        el('td', { class: 'num', text: fmtNumber(o.expected_value) }), el('td', { class: 'num', text: `${o.probability_pct}%` }))), 'ไม่มี')),
      section('ใบเสนอราคา', table(['เลขที่', 'วันที่', 'รวม VAT', 'สถานะ'], c.quotations.map((q) => el('tr', {}, el('td', { class: 'mono', text: q.quotation_no }),
        el('td', { text: fmtDate(q.issue_date) }), el('td', { class: 'num', text: fmtNumber(q.total_amount) }), el('td', {}, pill(Q_STATUS, q.status)))), 'ไม่มี')),
      section('สัญญาและโครงการ', table(['เลขที่', 'โครงการ', 'มูลค่า', 'สถานะ'], c.contracts.map((k) => el('tr', {}, el('td', { class: 'mono', text: k.contract_no }),
        el('td', { text: k.project_name || '–' }), el('td', { class: 'num', text: fmtNumber(k.contract_value) }), el('td', {}, pill(K_STATUS, k.status)))), 'ไม่มี')));
    if (!custDialog.open) custDialog.showModal();
  }

  function contactForm(c, x) {
    formDialog({ title: x ? 'แก้ไขผู้ติดต่อ' : 'เพิ่มผู้ติดต่อ', sub: c.company_name, fields: [
      { name: 'full_name', label: 'ชื่อ-นามสกุล', required: true, span: true, value: x && x.full_name, maxlength: 150 },
      { name: 'job_title', label: 'ตำแหน่ง', value: x && x.job_title, maxlength: 100 }, { name: 'phone', label: 'โทร', value: x && x.phone, maxlength: 30 },
      { name: 'email', label: 'อีเมล', type: 'email', value: x && x.email, maxlength: 150 }, { name: 'is_primary', label: 'ผู้ติดต่อหลัก', type: 'checkbox', value: x && x.is_primary }],
    onSubmit: async (v) => {
      await api(x ? `/crm/contacts/${x.contact_id}` : `/crm/customers/${c.customer_id}/contacts`, { method: x ? 'PATCH' : 'POST', body: v });
      toast('บันทึกผู้ติดต่อแล้ว'); openCustomer(c.customer_id);
    } });
  }

  function interactionForm(c) {
    formDialog({ title: 'บันทึกการติดต่อ', sub: c.company_name, fields: [
      { name: 'interaction_type', label: 'ประเภท', type: 'select', options: [['CALL', 'โทรศัพท์'], ['EMAIL', 'อีเมล'], ['MEETING', 'ประชุม'], ['NOTE', 'บันทึก']] },
      { name: 'contact_id', label: 'ผู้ติดต่อ', type: 'select', int: true, options: [['', '— ไม่ระบุ —'], ...c.contacts.map((x) => [x.contact_id, x.full_name])] },
      { name: 'subject', label: 'หัวข้อ', required: true, span: true, maxlength: 200 }, { name: 'detail', label: 'รายละเอียด', type: 'textarea', span: true }],
    onSubmit: async (v) => { await api(`/crm/customers/${c.customer_id}/interactions`, { method: 'POST', body: v }); toast('บันทึกการติดต่อแล้ว'); openCustomer(c.customer_id); } });
  }

  // ---------- Leads ----------
  async function loadLeads() {
    const rows = await api('/crm/leads');
    document.querySelector('#lead-table tbody').replaceChildren(...(rows.length ? rows.map((l) => {
      const box = el('div', { class: 'row-actions' });
      const open = !['LOST', 'CONVERTED'].includes(l.status);
      const next = { NEW: 'CONTACTED', CONTACTED: 'QUALIFIED' }[l.status];
      if (open && can('crm:update') && next) box.append(act(LEAD_STATUS[next][0], 'btn-secondary', (e) => run(e.currentTarget, () => api(`/crm/leads/${l.lead_id}`, { method: 'PATCH', body: { status: next } }), 'อัปเดต Lead แล้ว', refreshAll)));
      if (l.status === 'QUALIFIED' && can('crm:create')) box.append(act('แปลงเป็นลูกค้า', 'btn-primary', () => convertForm(l)));
      if (open && can('crm:update')) box.append(act('ไม่สำเร็จ', 'btn-ghost', (e) => run(e.currentTarget, () => api(`/crm/leads/${l.lead_id}`, { method: 'PATCH', body: { status: 'LOST' } }), 'บันทึกว่าไม่สำเร็จ', refreshAll)));
      return el('tr', {}, el('td', { text: l.company_name }), el('td', { text: [l.contact_name, l.phone, l.email].filter(Boolean).join(' · ') || '–' }),
        el('td', { text: l.source || '–' }), el('td', { text: l.owner_name || '–' }),
        el('td', {}, pill(LEAD_STATUS, l.status), l.converted_customer_code ? ` ${l.converted_customer_code}` : ''), el('td', { class: 'col-actions' }, box));
    }) : [el('tr', {}, el('td', { colspan: '6', class: 'muted', text: 'ไม่มี Lead' }))]));
  }

  function leadForm() {
    formDialog({ title: 'เพิ่ม Lead', fields: [
      { name: 'company_name', label: 'บริษัท', required: true, span: true, maxlength: 200 }, { name: 'contact_name', label: 'ผู้ติดต่อ', maxlength: 150 },
      { name: 'phone', label: 'โทร', maxlength: 30 }, { name: 'email', label: 'อีเมล', type: 'email' }, { name: 'source', label: 'ที่มา', maxlength: 50 }],
    onSubmit: async (v) => { await api('/crm/leads', { method: 'POST', body: v }); toast('เพิ่ม Lead แล้ว'); refreshAll(); } });
  }

  function convertForm(l) {
    formDialog({ title: 'แปลง Lead เป็นลูกค้าและ Opportunity', sub: l.company_name, submitText: 'แปลง', fields: [
      { name: 'customer_id', label: 'ลูกค้า', type: 'select', int: true, options: [['', '— สร้างลูกค้าใหม่จาก Lead —'], ...custOptions()], span: true },
      { name: 'title', label: 'ชื่อโอกาสขาย', required: true, span: true, value: `โครงการ ${l.company_name}`, maxlength: 200 },
      { name: 'expected_value', label: 'มูลค่าคาดการณ์ (บาท)', type: 'number', min: 0, step: '1', value: 0 },
      { name: 'probability_pct', label: 'โอกาสปิดการขาย (%)', type: 'number', min: 0, max: 100, int: true, value: 20 },
      { name: 'expected_close_date', label: 'คาดว่าปิดการขาย', type: 'date' }],
    onSubmit: async (v) => { const r = await api(`/crm/leads/${l.lead_id}/convert`, { method: 'POST', body: v }); toast(`แปลงแล้ว (ลูกค้า #${r.customer_id}, Opportunity #${r.opportunity_id})`); refreshAll(); } });
  }

  // ---------- Pipeline ----------
  async function loadPipeline() {
    const data = await api('/crm/opportunities');
    opps = data.opportunities;
    const stat = (label, value) => el('div', { class: 'stat' }, el('span', { class: 'stat-label', text: label }), el('span', { class: 'stat-value', text: value }));
    document.getElementById('crm-stats').replaceChildren(stat('ลูกค้า', fmtNumber(customers.length)),
      stat('โอกาสขายที่เปิดอยู่ (บาท)', fmtNumber(data.open_expected_value)), stat('ถ่วงน้ำหนักตามโอกาสปิด (บาท)', fmtNumber(data.open_weighted_value)));
    document.getElementById('pipe-board').replaceChildren(...data.stages.map((s) => el('section', { class: 'board-col', 'aria-label': STAGE_TH[s.stage] },
      el('h3', {}, el('span', { text: STAGE_TH[s.stage] }), el('small', { text: String(s.count) })),
      el('span', { class: 'pipe-total', text: `${fmtNumber(s.expected_value)} บาท · ถ่วงน้ำหนัก ${fmtNumber(s.weighted_value)}` }),
      ...opps.filter((o) => o.stage === s.stage).map((o) => {
        const card = el('article', { class: `board-card${o.stage === 'WON' ? ' is-done' : ''}` }, el('span', { class: 'card-title', text: o.title }),
          el('span', { class: 'board-meta', text: `${o.customer_name} · ${fmtNumber(o.expected_value)} บาท · ${o.probability_pct}%` }),
          el('span', { class: 'board-meta', text: `ปิดการขาย ${fmtDate(o.expected_close_date)} · ${o.owner_name || '–'}` }));
        if (can('crm:update') && !['WON', 'LOST'].includes(o.stage)) {
          const sel = el('select', { 'aria-label': `ย้ายขั้น ${o.title}` }, Object.entries(STAGE_TH).map(([k, l]) => el('option', { value: k, text: l, selected: k === o.stage })));
          sel.addEventListener('change', () => {
            if (['WON', 'LOST'].includes(sel.value) && !window.confirm(`ปิด Opportunity เป็น "${STAGE_TH[sel.value]}"? (แก้ไขภายหลังไม่ได้)`)) { sel.value = o.stage; return; }
            run(sel, () => api(`/crm/opportunities/${o.opportunity_id}`, { method: 'PATCH', body: { stage: sel.value } }), 'ย้ายขั้นแล้ว', refreshAll);
          });
          card.append(sel);
        }
        return card;
      }))));
  }

  function opportunityForm() {
    formDialog({ title: 'เพิ่ม Opportunity', fields: [
      { name: 'customer_id', label: 'ลูกค้า', type: 'select', int: true, required: true, options: custOptions(), span: true },
      { name: 'title', label: 'เรื่อง', required: true, span: true, maxlength: 200 },
      { name: 'stage', label: 'ขั้น', type: 'select', options: ['PROSPECT', 'QUALIFICATION', 'PROPOSAL', 'NEGOTIATION'].map((k) => [k, STAGE_TH[k]]) },
      { name: 'expected_value', label: 'มูลค่าคาดการณ์ (บาท)', type: 'number', min: 0, step: '1', value: 0 },
      { name: 'probability_pct', label: 'โอกาสปิดการขาย (%)', type: 'number', min: 0, max: 100, int: true, value: 10 },
      { name: 'expected_close_date', label: 'คาดว่าปิดการขาย', type: 'date' }],
    onSubmit: async (v) => { await api('/crm/opportunities', { method: 'POST', body: v }); toast('เพิ่ม Opportunity แล้ว'); refreshAll(); } });
  }

  // ---------- ใบเสนอราคา ----------
  async function loadQuotes() {
    const rows = await api('/crm/quotations');
    if (rows.length) vatRate = Number(rows[0].vat_rate_pct);
    document.querySelector('#quote-table tbody').replaceChildren(...rows.map((q) => {
      const box = el('div', { class: 'row-actions' });
      if (q.editable && can('crm:update')) box.append(act('แก้ไข', 'btn-secondary', () => openQuote(q)));
      if (q.editable && can('crm:create')) box.append(act(q.approval_status === 'RETURNED' ? 'ส่งใหม่' : 'ส่งอนุมัติ', 'btn-primary', (e) => run(e.currentTarget, () => api(`/crm/quotations/${q.quotation_id}/submit`, { method: 'POST' }), 'ส่งใบเสนอราคาเข้า Workflow แล้ว', refreshAll)));
      if (q.status === 'SENT' && can('crm:update')) {
        box.append(act('ลูกค้ายอมรับ', 'btn-primary', (e) => run(e.currentTarget, () => api(`/crm/quotations/${q.quotation_id}/result`, { method: 'POST', body: { status: 'ACCEPTED' } }), 'บันทึกว่าลูกค้ายอมรับ', refreshAll)),
          act('ปฏิเสธ', 'btn-ghost', (e) => run(e.currentTarget, () => api(`/crm/quotations/${q.quotation_id}/result`, { method: 'POST', body: { status: 'REJECTED' } }), 'บันทึกว่าลูกค้าปฏิเสธ', refreshAll)));
      }
      if (q.status === 'ACCEPTED' && can('crm:create')) box.append(act('ทำสัญญา', 'btn-secondary', () => contractForm(q)));
      return el('tr', {}, el('td', { class: 'mono', text: q.quotation_no }), el('td', { text: q.customer_name }), el('td', { text: fmtDate(q.issue_date) }),
        el('td', { class: 'num', text: fmtNumber(q.subtotal) }), el('td', { class: 'num', text: fmtNumber(q.total_amount) }), el('td', {}, pill(Q_STATUS, q.status)),
        el('td', {}, q.approval_request_id ? el('a', { href: `/app/approvals?request=${q.approval_request_id}`, text: APPROVAL_TH[q.approval_status] || '–' }) : '–'),
        el('td', { class: 'col-actions' }, box));
    }));
  }

  function lineRow(it = {}) {
    const svc = el('select', { 'aria-label': 'บริการ' }, el('option', { value: '', text: '— ระบุเอง —' }), services.map((s) => el('option', { value: s.service_id, text: `${s.service_code} ${s.service_name}` })));
    const desc = el('input', { maxlength: 300, 'aria-label': 'รายละเอียด', value: it.description || '' });
    const qty = el('input', { type: 'number', min: '0.01', step: '0.01', 'aria-label': 'จำนวน', value: it.quantity ? Number(it.quantity) : 1 });
    const price = el('input', { type: 'number', min: '0', step: '1', 'aria-label': 'ราคาต่อหน่วย', value: it.unit_price ?? '' });
    const total = el('span', { class: 'line-total' });
    const row = el('div', { class: 'line-row' }, el('div', { class: 'field' }, el('label', { text: 'บริการ' }), svc), el('div', { class: 'field' }, el('label', { text: 'รายละเอียด' }), desc),
      el('div', { class: 'field' }, el('label', { text: 'จำนวน' }), qty), el('div', { class: 'field' }, el('label', { text: 'ราคา/หน่วย' }), price), total,
      el('button', { class: 'btn btn-ghost btn-sm', type: 'button', text: 'ลบ', onclick: () => { row.remove(); recalc(); } }));
    if (it.service_id) svc.value = String(it.service_id);
    svc.addEventListener('change', () => {
      const s = services.find((x) => String(x.service_id) === svc.value);
      if (s) { price.value = s.unit_price; if (!desc.value) desc.value = s.service_name; }
      recalc();
    });
    [qty, price].forEach((i) => i.addEventListener('input', recalc));
    row.read = () => ({ service_id: svc.value ? Number(svc.value) : null, description: desc.value.trim(), quantity: qty.value, unit_price: price.value === '' ? null : price.value });
    row.total = total;
    return row;
  }

  function recalc() {
    let subtotal = 0;
    document.querySelectorAll('#q-lines .line-row').forEach((row) => {
      const it = row.read(); const t = lineTotal(it.quantity, it.unit_price || 0);
      row.total.textContent = fmtNumber(t); subtotal += t;
    });
    const vat = percentOf(subtotal, vatRate);
    const dl = document.getElementById('q-totals');
    dl.replaceChildren(el('dt', { text: 'รวมก่อน VAT' }), el('dd', { text: fmtNumber(subtotal) }), el('dt', { text: `VAT ${vatRate}% (จำลอง)` }), el('dd', { text: fmtNumber(vat) }),
      el('dt', { class: 'grand', text: 'รวมทั้งสิ้น (บาท)' }), el('dd', { class: 'grand', text: fmtNumber(subtotal + vat) }));
    renderQuotePreview(subtotal, vat);
  }

  // Live Preview ใบเสนอราคา: ใช้ยอดเดียวกับ recalc() (ROUND_HALF_UP รายบรรทัด + VAT) อัปเดตทุกครั้งที่พิมพ์
  function renderQuotePreview(subtotal, vat) {
    const val = (id) => document.getElementById(id).value;
    const opt = (id) => { const s = document.getElementById(id); return s.value && s.selectedOptions[0] ? s.selectedOptions[0].textContent : ''; };
    const items = [...document.querySelectorAll('#q-lines .line-row')].map((r) => r.read());
    document.getElementById('qp-no').textContent = editingQuote ? editingQuote.quotation_no : 'ใบเสนอราคาใหม่ (ร่าง)';
    const cust = document.getElementById('qp-customer');
    cust.textContent = opt('q-customer') || 'ยังไม่เลือกลูกค้า';
    cust.classList.toggle('is-placeholder', !opt('q-customer'));
    const issue = val('q-issue'); const valid = val('q-valid');
    const days = issue && valid ? Math.round((Date.parse(valid) - Date.parse(issue)) / 86400000) : null;
    const li = (k, v) => el('li', {}, el('span', { class: 'muted', text: k }), el('span', { text: v }));
    document.getElementById('qp-meta').replaceChildren(li('Opportunity', opt('q-opp') || '–'), li('วันที่ออก', issue ? fmtDate(issue) : '–'),
      li('ใช้ได้ถึง', valid ? `${fmtDate(valid)}${days !== null && days >= 0 ? ` (${days} วัน)` : ''}` : 'ไม่กำหนด'));
    const shown = items.filter((i) => i.description || Number(i.unit_price));
    document.getElementById('qp-lines').replaceChildren(...(shown.length ? shown.map((i) => li(`${i.description || 'ไม่มีรายละเอียด'} × ${fmtNumber(Number(i.quantity) || 0)}`, fmtNumber(lineTotal(i.quantity, i.unit_price || 0))))
      : [el('li', { class: 'muted', text: 'ยังไม่มีรายการ' })]));
    document.getElementById('qp-sum').replaceChildren(li('รวมก่อน VAT', fmtNumber(subtotal)), li(`VAT ${vatRate}% (จำลอง)`, fmtNumber(vat)));
    document.getElementById('qp-total').textContent = `${fmtNumber(subtotal + vat)} บาท`;
    const checks = [
      [Boolean(val('q-customer')), 'เลือกลูกค้า'], [Boolean(issue), 'ระบุวันที่ออก'], [!(issue && valid) || valid >= issue, 'วันหมดอายุไม่ก่อนวันที่ออก'],
      [items.length > 0 && items.every((i) => i.description && Number(i.quantity) > 0), 'ทุกบรรทัดมีรายละเอียดและจำนวนมากกว่า 0'],
    ];
    document.getElementById('qp-check').replaceChildren(...checks.map(([ok, text]) => el('li', { class: ok ? 'is-ok' : null }, RE.icon(ok ? 'check' : 'x-circle'), text)));
  }
  document.getElementById('quote-form').addEventListener('input', recalc);
  document.getElementById('quote-form').addEventListener('change', recalc);

  function openQuote(q) {
    editingQuote = q;
    showError(document.getElementById('q-error'), null);
    const cust = document.getElementById('q-customer');
    fillSelect(cust, customers, { value: (c) => c.customer_id, label: (c) => `${c.customer_code} · ${c.company_name}` });
    cust.disabled = Boolean(q);
    const fillOpps = () => fillSelect(document.getElementById('q-opp'), opps.filter((o) => String(o.customer_id) === cust.value), { value: (o) => o.opportunity_id, label: (o) => o.title, placeholder: '— ไม่ระบุ —' });
    cust.onchange = fillOpps;
    if (q) cust.value = String(q.customer_id);
    fillOpps();
    document.getElementById('q-opp').value = q && q.opportunity_id ? String(q.opportunity_id) : '';
    document.getElementById('qd-title').textContent = q ? `แก้ไข ${q.quotation_no}` : 'สร้างใบเสนอราคา';
    document.getElementById('q-issue').value = q ? q.issue_date : todayISO();
    document.getElementById('q-valid').value = q ? q.valid_until || '' : '';
    document.getElementById('q-lines').replaceChildren(...(q ? q.items.map(lineRow) : [lineRow()]));
    recalc();
    quoteDialog.showModal();
  }
  document.getElementById('q-add-line').addEventListener('click', () => { document.getElementById('q-lines').append(lineRow()); recalc(); });
  document.getElementById('quote-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const err = document.getElementById('q-error');
    const items = [...document.querySelectorAll('#q-lines .line-row')].map((r) => r.read());
    const b = { customer_id: Number(document.getElementById('q-customer').value), opportunity_id: document.getElementById('q-opp').value ? Number(document.getElementById('q-opp').value) : null,
      issue_date: document.getElementById('q-issue').value, valid_until: document.getElementById('q-valid').value || null, items };
    if (!b.customer_id || !b.issue_date) { showError(err, new Error('เลือกลูกค้าและวันที่ออก')); return; }
    if (!items.length || items.some((i) => !i.description || !(Number(i.quantity) > 0))) { showError(err, new Error('ทุกบรรทัดต้องมีรายละเอียดและจำนวนมากกว่า 0')); return; }
    if (b.valid_until && b.valid_until < b.issue_date) { showError(err, new Error('วันหมดอายุต้องไม่ก่อนวันที่ออก')); return; }
    busy(e.submitter, async () => {
      try {
        const r = await api(editingQuote ? `/crm/quotations/${editingQuote.quotation_id}` : '/crm/quotations', { method: editingQuote ? 'PUT' : 'POST', body: b });
        quoteDialog.close(); toast(`บันทึก ${r.quotation_no} ยอดรวม ${fmtNumber(r.total_amount)} บาท`); refreshAll();
      } catch (x) { showError(err, x); }
    });
  });

  // ---------- สัญญา ----------
  async function loadContracts() {
    const rows = await api('/crm/contracts');
    const NEXT = { DRAFT: [['ACTIVE', 'เริ่มสัญญา'], ['TERMINATED', 'ยกเลิก']], ACTIVE: [['COMPLETED', 'สิ้นสุดตามสัญญา'], ['TERMINATED', 'ยกเลิกสัญญา']] };
    document.querySelector('#contract-table tbody').replaceChildren(...rows.map((k) => el('tr', {},
      el('td', { class: 'mono', text: k.contract_no }), el('td', { text: k.customer_name }), el('td', { text: k.project_id ? `${k.project_id} · ${k.project_name}` : '–' }),
      el('td', { text: k.quotation_no || '–' }), el('td', { text: `${fmtDate(k.start_date)} – ${fmtDate(k.end_date)}` }), el('td', { class: 'num', text: fmtNumber(k.contract_value) }),
      el('td', {}, pill(K_STATUS, k.status)),
      el('td', { class: 'col-actions' }, el('div', { class: 'row-actions' }, can('crm:update') ? (NEXT[k.status] || []).map(([s, l]) => act(l, s === 'TERMINATED' ? 'btn-ghost' : 'btn-secondary', (e) => {
        if (s === 'TERMINATED' && !window.confirm(`ยกเลิกสัญญา ${k.contract_no}?`)) return;
        run(e.currentTarget, () => api(`/crm/contracts/${k.contract_id}`, { method: 'PATCH', body: { status: s } }), 'อัปเดตสัญญาแล้ว', refreshAll);
      })) : null)))));
  }

  function contractForm(q) {
    formDialog({ title: 'สร้างสัญญา', sub: q ? `จาก ${q.quotation_no} · ${q.customer_name} (ยอดก่อน VAT ${fmtNumber(q.subtotal)} บาท)` : '', fields: [
      ...(q ? [] : [{ name: 'customer_id', label: 'ลูกค้า', type: 'select', int: true, required: true, options: custOptions(), span: true }]),
      { name: 'project_id', label: 'รหัสโครงการ (ไม่บังคับ เช่น P001)', maxlength: 7 },
      { name: 'contract_value', label: 'มูลค่าสัญญา (บาท)', type: 'number', min: 0, step: '1', value: q ? q.subtotal : '' },
      { name: 'start_date', label: 'เริ่มสัญญา', type: 'date', required: true, value: todayISO() }, { name: 'end_date', label: 'สิ้นสุด', type: 'date' },
      { name: 'status', label: 'สถานะเริ่มต้น', type: 'select', options: [['DRAFT', 'ร่าง'], ['ACTIVE', 'มีผลทันที']] }],
    onSubmit: async (v) => {
      const body = { ...v, ...(q ? { customer_id: q.customer_id, quotation_id: q.quotation_id } : {}) };
      if (body.project_id) body.project_id = body.project_id.toUpperCase();
      const r = await api('/crm/contracts', { method: 'POST', body }); toast(`สร้างสัญญา ${r.contract_no} แล้ว`); refreshAll();
    } });
  }

  // ---------- รวม ----------
  async function refreshAll() {
    try { await loadCustomers(); await Promise.all([loadLeads(), loadPipeline(), loadQuotes(), loadContracts()]); } catch (err) { toast(err.message); }
  }
  document.querySelectorAll('.tab[data-tab]').forEach((tab) => tab.addEventListener('click', () => {
    document.querySelectorAll('.tab[data-tab]').forEach((t) => t.setAttribute('aria-selected', String(t === tab)));
    document.querySelectorAll('[data-panel]').forEach((p) => { p.hidden = p.dataset.panel !== tab.dataset.tab; });
  }));
  if (can('crm:create')) {
    document.getElementById('crm-actions').replaceChildren(act('เพิ่มลูกค้า', 'btn-secondary', () => customerForm(null)), act('เพิ่ม Lead', 'btn-secondary', leadForm),
      act('เพิ่ม Opportunity', 'btn-secondary', opportunityForm), act('สร้างใบเสนอราคา', 'btn-primary', () => openQuote(null)), act('สร้างสัญญา', 'btn-secondary', () => contractForm(null)));
  }
  api('/crm/services').then((s) => { services = s; }).catch(() => {});
  refreshAll();
});
