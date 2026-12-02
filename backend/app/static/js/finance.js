/* บัญชีและการเงิน: /finance/summary, accounts, fiscal-years, trial-balance, journals, invoices, receipts, bills, payment-vouchers, expenses */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDate, fmtNumber, pill, busy, showError, toast, setupDialog, todayISO, formDialog } = RE;
  const JV_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], POSTED: ['POSTED', 'pill pill-strong'] };
  const INV_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], ISSUED: ['ออกแล้ว', 'pill pill-dotted'], PARTIAL: ['ชำระบางส่วน', 'pill'], PAID: ['ชำระครบ', 'pill pill-strong'],
    OVERDUE: ['เกินกำหนด', 'pill pill-solid'], CANCELLED: ['ยกเลิก', 'pill pill-muted'] };
  const BILL_STATUS = { OPEN: ['ค้างจ่าย', 'pill pill-dotted'], PARTIAL: ['จ่ายบางส่วน', 'pill'], PAID: ['จ่ายครบ', 'pill pill-strong'], CANCELLED: ['ยกเลิก', 'pill pill-muted'] };
  const EX_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], SUBMITTED: ['รออนุมัติ', 'pill pill-dotted'], APPROVED: ['อนุมัติแล้ว รอจ่าย', 'pill pill-strong'],
    REJECTED: ['ไม่อนุมัติ', 'pill pill-muted'], PAID: ['จ่ายแล้ว', 'pill pill-solid'] };
  const APPROVAL_TH = { PENDING: 'รออนุมัติ', APPROVED: 'อนุมัติแล้ว', REJECTED: 'ไม่อนุมัติ', RETURNED: 'ส่งกลับแก้ไข', CANCELLED: 'ยกเลิก' };
  const METHOD = [['TRANSFER', 'โอนเงิน'], ['CASH', 'เงินสด'], ['CHEQUE', 'เช็ค']];
  const jvDialog = document.getElementById('jv-dialog');
  const viewDialog = document.getElementById('view-dialog');
  setupDialog(jvDialog); setupDialog(viewDialog);
  let accounts = []; let customers = []; let suppliers = []; let editingJv = null;
  const act = (label, cls, fn) => el('button', { class: `btn btn-sm ${cls}`, type: 'button', text: label, onclick: fn });
  const run = (button, task, message) => busy(button, async () => { try { await task(); toast(message); } catch (err) { toast(err.message); } }).then(refreshAll);
  const postable = () => accounts.filter((a) => a.is_postable && a.is_active);
  const approvalLink = (id, st) => (id ? el('a', { href: `/app/approvals?request=${id}`, text: APPROVAL_TH[st] || '–' }) : '–');

  // ---------- สรุป / ผังบัญชี / งบทดลอง ----------
  async function loadSummary() {
    const s = await api('/finance/summary');
    const stat = (label, value) => el('div', { class: 'stat' }, el('span', { class: 'stat-label', text: label }), el('span', { class: 'stat-value', text: value }));
    document.getElementById('fin-stats').replaceChildren(stat('เงินสดและเงินฝาก (บาท)', fmtNumber(s.cash_balance)), stat('ลูกหนี้คงค้าง (บาท)', fmtNumber(s.ar_outstanding)),
      stat('ใบแจ้งหนี้เกินกำหนด', fmtNumber(s.ar_overdue)), stat('เจ้าหนี้คงค้าง (บาท)', fmtNumber(s.ap_outstanding)), stat('สมุดรายวันร่าง', fmtNumber(s.draft_journals)),
      stat('เบิกรอจ่าย', fmtNumber(s.expenses_to_pay)));
  }
  async function loadAccounts() {
    accounts = await api('/finance/accounts');
    document.querySelector('#acct-table tbody').replaceChildren(...accounts.map((a) => el('tr', { class: a.is_postable ? '' : 'is-selected' },
      el('td', { class: 'mono', text: a.account_code }), el('td', { text: a.is_postable ? `  ${a.account_name}` : a.account_name }), el('td', { text: a.account_type }),
      el('td', { class: 'num', text: fmtNumber(a.balance) }))));
    const fy = await api('/finance/fiscal-years');
    document.querySelector('#fy-table tbody').replaceChildren(...fy.map((f) => el('tr', {}, el('td', { text: f.year_no }), el('td', { text: `${fmtDate(f.start_date)} – ${fmtDate(f.end_date)}` }),
      el('td', {}, el('span', { class: f.is_closed ? 'pill pill-muted' : 'pill pill-strong', text: f.is_closed ? 'ปิดแล้ว (ลงบัญชีไม่ได้)' : (f.is_current ? 'เปิด · ปีปัจจุบัน' : 'เปิด') })),
      el('td', { class: 'num', text: fmtNumber(f.posted_entries) }), el('td', { class: 'num', text: fmtNumber(f.draft_entries) }))));
  }
  async function loadTrialBalance() {
    const tb = await api('/finance/trial-balance');
    document.querySelector('#tb-table tbody').replaceChildren(...tb.rows.map((r) => el('tr', {}, el('td', { class: 'mono', text: r.account_code }), el('td', { text: r.account_name }),
      el('td', { class: 'num', text: r.debit_balance ? fmtNumber(r.debit_balance) : '' }), el('td', { class: 'num', text: r.credit_balance ? fmtNumber(r.credit_balance) : '' }))));
    document.getElementById('tb-dr').textContent = fmtNumber(tb.total_debit); document.getElementById('tb-cr').textContent = fmtNumber(tb.total_credit);
    const flag = document.getElementById('tb-flag');
    flag.textContent = tb.balanced ? 'รวม · สมดุล' : 'รวม · ไม่สมดุล'; flag.className = `balance-flag${tb.balanced ? '' : ' is-off'}`;
  }

  // ---------- สมุดรายวัน ----------
  async function loadJournals() {
    const params = new URLSearchParams();
    const st = document.getElementById('jv-status').value; const src = document.getElementById('jv-source').value;
    if (st) params.set('status', st); if (src) params.set('source_type', src);
    const rows = await api(`/finance/journals?${params}`);
    document.querySelector('#jv-table tbody').replaceChildren(...rows.map((j) => el('tr', {},
      el('td', { class: 'mono', text: j.entry_no }), el('td', { text: fmtDate(j.entry_date) }),
      el('td', {}, j.description, j.reversed_by_entry_no ? el('div', { class: 'muted small', text: `ถูกกลับรายการโดย ${j.reversed_by_entry_no}` }) : null,
        j.reverses_entry_no ? el('div', { class: 'muted small', text: `กลับรายการของ ${j.reverses_entry_no}` }) : null),
      el('td', { text: j.source_type }), el('td', { class: 'num', text: fmtNumber(j.total_debit) }), el('td', { class: 'num', text: fmtNumber(j.total_credit) }),
      el('td', {}, pill(JV_STATUS, j.status), j.status === 'DRAFT' && !j.is_balanced ? el('span', { class: 'balance-flag is-off small', text: ' ไม่สมดุล' }) : null),
      el('td', { class: 'col-actions' }, act('ดู', 'btn-secondary', () => viewJournal(j.journal_entry_id))))));
  }
  ['jv-status', 'jv-source'].forEach((id) => document.getElementById(id).addEventListener('change', loadJournals));

  async function viewJournal(id) {
    const j = await api(`/finance/journals/${id}`);
    document.getElementById('vd-meta').textContent = `${j.entry_no} · ${j.source_type}${j.source_id ? ` #${j.source_id}` : ''}`;
    document.getElementById('vd-title').textContent = j.description;
    document.getElementById('vd-sub').replaceChildren(`${fmtDate(j.entry_date)} · สร้างโดย ${j.created_by || '–'} · `, pill(JV_STATUS, j.status));
    document.getElementById('vd-body').replaceChildren(el('div', { class: 'table-wrap' }, el('table', { class: 'data-table' },
      el('thead', {}, el('tr', {}, ['บัญชี', 'โครงการ', 'คำอธิบาย', 'เดบิต', 'เครดิต'].map((h, i) => el('th', { scope: 'col', class: i > 2 ? 'num' : '', text: h })))),
      el('tbody', {}, j.lines.map((l) => el('tr', {}, el('td', { text: `${l.account_code} ${l.account_name}` }), el('td', { text: l.project_id || '' }), el('td', { text: l.description || '' }),
        el('td', { class: 'num', text: l.debit ? fmtNumber(l.debit) : '' }), el('td', { class: 'num', text: l.credit ? fmtNumber(l.credit) : '' })))),
      el('tfoot', {}, el('tr', {}, el('td', { colspan: '3', class: `balance-flag${j.is_balanced ? '' : ' is-off'}`, text: j.is_balanced ? 'สมดุล' : 'ไม่สมดุล' }),
        el('td', { class: 'num', text: fmtNumber(j.total_debit) }), el('td', { class: 'num', text: fmtNumber(j.total_credit) }))))));
    const actions = [];
    if (j.status === 'DRAFT') {
      if (can('finance:update') && j.source_type === 'MANUAL') actions.push(act('แก้ไข', 'btn-secondary', () => { viewDialog.close(); openJournal(j); }),
        act('ลบร่าง', 'btn-ghost', (e) => { if (window.confirm(`ลบ ${j.entry_no}?`)) run(e.currentTarget, async () => { await api(`/finance/journals/${j.journal_entry_id}`, { method: 'DELETE' }); viewDialog.close(); }, 'ลบร่างแล้ว'); }));
      if (can('finance:approve')) actions.push(act('POST', 'btn-primary', (e) => run(e.currentTarget, async () => { await api(`/finance/journals/${j.journal_entry_id}/post`, { method: 'POST' }); viewDialog.close(); }, `POST ${j.entry_no} แล้ว`)));
    } else if (can('finance:approve') && j.source_type !== 'REVERSAL' && !j.reversed_by_entry_no) {
      actions.push(act('กลับรายการ (Reversal)', 'btn-dark', () => {
        viewDialog.close();
        formDialog({ title: `กลับรายการ ${j.entry_no}`, sub: 'ระบบสร้างรายการใหม่ที่สลับเดบิต/เครดิตทุกบรรทัด แล้ว POST ทันที (รายการเดิมไม่ถูกแก้)', submitText: 'สร้าง Reversal', fields: [
          { name: 'entry_date', label: 'วันที่กลับรายการ', type: 'date', required: true, value: todayISO() }, { name: 'description', label: 'คำอธิบาย', span: true, value: `กลับรายการ ${j.entry_no}` }],
        onSubmit: async (v) => { const r = await api(`/finance/journals/${j.journal_entry_id}/reverse`, { method: 'POST', body: v }); toast(`สร้าง ${r.entry_no} แล้ว`); refreshAll(); } });
      }));
    }
    actions.push(el('button', { class: 'btn btn-secondary', type: 'button', text: 'ปิด', onclick: () => viewDialog.close() }));
    document.getElementById('vd-actions').replaceChildren(...actions);
    if (!viewDialog.open) viewDialog.showModal();
  }

  function jvLine(l = {}) {
    const acc = el('select', { 'aria-label': 'บัญชี' }, el('option', { value: '', text: '— เลือกบัญชี —' }), postable().map((a) => el('option', { value: a.account_id, text: `${a.account_code} ${a.account_name}` })));
    const dr = el('input', { type: 'number', min: '0', step: '1', 'aria-label': 'เดบิต', value: l.debit || '' });
    const cr = el('input', { type: 'number', min: '0', step: '1', 'aria-label': 'เครดิต', value: l.credit || '' });
    const proj = el('input', { maxlength: 7, 'aria-label': 'โครงการ', placeholder: 'P001', value: l.project_id || '' });
    const desc = el('input', { maxlength: 300, 'aria-label': 'คำอธิบาย', value: l.description || '' });
    const row = el('div', { class: 'line-row is-journal' }, el('div', { class: 'field' }, el('label', { text: 'บัญชี' }), acc), el('div', { class: 'field' }, el('label', { text: 'เดบิต' }), dr),
      el('div', { class: 'field' }, el('label', { text: 'เครดิต' }), cr), el('div', { class: 'field' }, el('label', { text: 'โครงการ' }), proj),
      el('div', { class: 'field' }, el('label', { text: 'คำอธิบาย' }), desc), el('button', { class: 'btn btn-ghost btn-sm', type: 'button', text: 'ลบ', onclick: () => { row.remove(); jvTotals(); } }));
    if (l.account_id) acc.value = String(l.account_id);
    [dr, cr].forEach((i) => i.addEventListener('input', jvTotals));
    row.read = () => ({ account_id: Number(acc.value), debit: dr.value || '0', credit: cr.value || '0', project_id: proj.value.trim().toUpperCase() || null, description: desc.value.trim() || null });
    return row;
  }
  function jvTotals() {
    const rows = [...document.querySelectorAll('#jv-lines .line-row')].map((r) => r.read());
    const d = rows.reduce((s, r) => s + Math.round(Number(r.debit) || 0), 0); const c = rows.reduce((s, r) => s + Math.round(Number(r.credit) || 0), 0);
    document.getElementById('jv-totals').replaceChildren(el('dt', { text: 'รวมเดบิต' }), el('dd', { text: fmtNumber(d) }), el('dt', { text: 'รวมเครดิต' }), el('dd', { text: fmtNumber(c) }),
      el('dt', { class: 'grand', text: 'ผลต่าง' }), el('dd', { class: `grand balance-flag${d === c && d > 0 ? '' : ' is-off'}`, text: d === c && d > 0 ? 'สมดุล' : fmtNumber(d - c) }));
  }
  function openJournal(j) {
    editingJv = j;
    showError(document.getElementById('jv-error'), null);
    document.getElementById('jd-title').textContent = j ? `แก้ไข ${j.entry_no}` : 'สร้างสมุดรายวัน';
    document.getElementById('jv-date').value = j ? j.entry_date : todayISO();
    document.getElementById('jv-desc').value = j ? j.description : '';
    document.getElementById('jv-lines').replaceChildren(...(j ? j.lines.map(jvLine) : [jvLine(), jvLine()]));
    jvTotals(); jvDialog.showModal();
  }
  document.getElementById('jv-add').addEventListener('click', () => { document.getElementById('jv-lines').append(jvLine()); jvTotals(); });
  document.getElementById('jv-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const err = document.getElementById('jv-error');
    const lines = [...document.querySelectorAll('#jv-lines .line-row')].map((r) => r.read());
    const b = { entry_date: document.getElementById('jv-date').value, description: document.getElementById('jv-desc').value.trim(), lines };
    if (!b.entry_date || !b.description) { showError(err, new Error('กรอกวันที่และคำอธิบาย')); return; }
    if (lines.length < 2 || lines.some((l) => !l.account_id || ((Number(l.debit) > 0) === (Number(l.credit) > 0)))) { showError(err, new Error('ต้องมีอย่างน้อย 2 บรรทัด และแต่ละบรรทัดใส่เดบิตหรือเครดิตอย่างใดอย่างหนึ่ง')); return; }
    busy(e.submitter, async () => {
      try {
        const r = await api(editingJv ? `/finance/journals/${editingJv.journal_entry_id}` : '/finance/journals', { method: editingJv ? 'PUT' : 'POST', body: b });
        jvDialog.close(); toast(`บันทึกร่าง ${r.entry_no}${r.is_balanced ? '' : ' (ยังไม่สมดุล)'}`); refreshAll();
      } catch (x) { showError(err, x); }
    });
  });

  // ---------- ลูกหนี้ ----------
  async function loadAR() {
    const rows = await api('/finance/invoices');
    document.querySelector('#inv-table tbody').replaceChildren(...rows.map((i) => {
      const box = el('div', { class: 'row-actions' });
      if (i.status === 'DRAFT' && can('finance:create')) box.append(act('ออกใบแจ้งหนี้', 'btn-primary', () => issueForm(i)));
      if (['ISSUED', 'PARTIAL', 'OVERDUE'].includes(i.status) && can('finance:create')) box.append(act('รับเงิน', 'btn-primary', () => receiptForm(i)));
      if (['DRAFT', 'ISSUED', 'OVERDUE'].includes(i.status) && can('finance:approve')) box.append(act('ยกเลิก', 'btn-ghost', (e) => {
        if (window.confirm(`ยกเลิก ${i.invoice_no}? (ถ้าออกแล้วระบบจะกลับรายการบัญชีให้)`)) run(e.currentTarget, () => api(`/finance/invoices/${i.invoice_id}/cancel`, { method: 'POST' }), 'ยกเลิกใบแจ้งหนี้แล้ว');
      }));
      return el('tr', {}, el('td', { class: 'mono', text: i.invoice_no }), el('td', { text: i.customer_name }),
        el('td', {}, fmtDate(i.issue_date), el('div', { class: 'muted small', text: `ครบ ${fmtDate(i.due_date)}` })),
        el('td', { class: 'num', text: fmtNumber(i.subtotal) }), el('td', { class: 'num', text: fmtNumber(i.vat_amount) }), el('td', { class: 'num', text: fmtNumber(i.total_amount) }),
        el('td', { class: 'num', text: i.outstanding_amount === null ? '–' : fmtNumber(i.outstanding_amount) }),
        el('td', {}, pill(INV_STATUS, i.status), i.is_overdue && i.status !== 'OVERDUE' ? [' ', el('span', { class: 'pill pill-solid', text: 'เกินกำหนด' })] : null),
        el('td', { class: 'col-actions' }, box));
    }));
    const rc = await api('/finance/receipts');
    document.querySelector('#rc-table tbody').replaceChildren(...rc.map((r) => el('tr', {}, el('td', { class: 'mono', text: r.receipt_no }), el('td', { text: fmtDate(r.received_date) }),
      el('td', { text: r.customer_name }), el('td', { text: r.invoice_no || 'ไม่อ้างใบแจ้งหนี้' }), el('td', { text: r.method }), el('td', { class: 'num', text: fmtNumber(r.amount) }))));
  }
  function invoiceForm() {
    formDialog({ title: 'สร้างใบแจ้งหนี้ (ร่าง)', sub: 'VAT จำลองคำนวณที่ Backend ด้วย ROUND_HALF_UP', fields: [
      { name: 'customer_id', label: 'ลูกค้า', type: 'select', int: true, required: true, span: true, options: customers.map((c) => [c.customer_id, `${c.customer_code} · ${c.company_name}`]) },
      { name: 'project_id', label: 'โครงการ (ไม่บังคับ เช่น P001)', maxlength: 7 }, { name: 'contract_id', label: 'เลข contract_id (ไม่บังคับ)', type: 'number', int: true, min: 1 },
      { name: 'issue_date', label: 'วันที่ออก', type: 'date', required: true, value: todayISO() }, { name: 'due_date', label: 'ครบกำหนด', type: 'date', required: true },
      { name: 'subtotal', label: 'ยอดก่อน VAT (บาท)', type: 'number', min: 1, step: '0.01', required: true }, { name: 'vat_exempt', label: 'ไม่คิด VAT', type: 'checkbox' },
      { name: 'description', label: 'รายละเอียด', span: true }],
    onSubmit: async (v) => { if (v.project_id) v.project_id = v.project_id.toUpperCase(); const r = await api('/finance/invoices', { method: 'POST', body: v }); toast(`สร้าง ${r.invoice_no} ยอดรวม ${fmtNumber(r.total_amount)} บาท`); refreshAll(); } });
  }
  function issueForm(i) {
    formDialog({ title: `ออก ${i.invoice_no}`, sub: `${i.customer_name} · รวม ${fmtNumber(i.total_amount)} บาท · ระบบลงบัญชี Dr ลูกหนี้ / Cr รายได้ + ภาษีขาย`, submitText: 'ออกและลงบัญชี', fields: [
      { name: 'revenue_account_id', label: 'บัญชีรายได้', type: 'select', int: true, options: [[4100, '4100 รายได้ค่าพัฒนาซอฟต์แวร์'], [4200, '4200 รายได้ค่าบริการดูแลระบบ']] }],
    onSubmit: async (v) => { await api(`/finance/invoices/${i.invoice_id}/issue`, { method: 'POST', body: v }); toast(`ออก ${i.invoice_no} แล้ว`); refreshAll(); } });
  }
  function receiptForm(i) {
    formDialog({ title: `รับเงิน ${i.invoice_no}`, sub: `${i.customer_name} · ค้างชำระ ${fmtNumber(i.outstanding_amount)} บาท`, submitText: 'บันทึกรับเงิน', fields: [
      { name: 'received_date', label: 'วันที่รับ', type: 'date', required: true, value: todayISO() },
      { name: 'amount', label: 'จำนวน (บาท)', type: 'number', min: 1, step: '0.01', required: true, value: i.outstanding_amount },
      { name: 'method', label: 'วิธีรับ', type: 'select', options: METHOD }, { name: 'reference_no', label: 'เลขอ้างอิง', maxlength: 40 }],
    onSubmit: async (v) => { const r = await api('/finance/receipts', { method: 'POST', body: { ...v, invoice_id: i.invoice_id, customer_id: i.customer_id } }); toast(`บันทึก ${r.receipt_no} แล้ว`); refreshAll(); } });
  }

  // ---------- เจ้าหนี้ ----------
  async function loadAP() {
    const bills = await api('/finance/bills');
    document.querySelector('#bill-table tbody').replaceChildren(...bills.map((b) => el('tr', {},
      el('td', { class: 'mono', text: b.bill_no }), el('td', { text: b.supplier_name }), el('td', {}, fmtDate(b.bill_date), el('div', { class: 'muted small', text: `ครบ ${fmtDate(b.due_date)}` })),
      el('td', { class: 'num', text: fmtNumber(b.amount) }), el('td', { class: 'num', text: fmtNumber(b.paid_amount) }), el('td', { class: 'num', text: fmtNumber(b.pending_vouchers) }),
      el('td', { class: 'num', text: fmtNumber(b.outstanding_amount) }), el('td', {}, pill(BILL_STATUS, b.status)),
      el('td', { class: 'col-actions' }, ['OPEN', 'PARTIAL'].includes(b.status) && b.outstanding_amount > 0 && can('finance:create') ? act('ทำใบสำคัญจ่าย', 'btn-primary', () => voucherForm(b)) : null))));
    const pv = await api('/finance/payment-vouchers');
    document.querySelector('#pv-table tbody').replaceChildren(...pv.map((v) => el('tr', {}, el('td', { class: 'mono', text: v.voucher_no }), el('td', { text: fmtDate(v.pay_date) }),
      el('td', { text: v.supplier_name }), el('td', { text: v.bill_no || '–' }), el('td', { class: 'num', text: fmtNumber(v.amount) }),
      el('td', {}, approvalLink(v.approval_request_id, v.approval_status)),
      el('td', { class: 'col-actions' }, v.approval_status === 'RETURNED' && can('finance:create') ? act('แก้ไขแล้วส่งใหม่', 'btn-secondary', () => voucherForm(null, v)) : null))));
  }
  function billForm() {
    formDialog({ title: 'ตั้งเจ้าหนี้', sub: 'ระบบลงบัญชี Dr ค่าใช้จ่าย / Cr เจ้าหนี้การค้า อัตโนมัติ', fields: [
      { name: 'supplier_id', label: 'ผู้ขาย', type: 'select', int: true, required: true, span: true, options: suppliers.map((s) => [s.supplier_id, `${s.supplier_code} · ${s.supplier_name}`]) },
      { name: 'bill_no', label: 'เลขที่บิลของผู้ขาย', required: true, maxlength: 20 }, { name: 'po_id', label: 'po_id (ไม่บังคับ)', type: 'number', int: true, min: 1 },
      { name: 'bill_date', label: 'วันที่บิล', type: 'date', required: true, value: todayISO() }, { name: 'due_date', label: 'ครบกำหนด', type: 'date', required: true },
      { name: 'amount', label: 'จำนวน (บาท)', type: 'number', min: 1, step: '0.01', required: true },
      { name: 'expense_account_id', label: 'บัญชีค่าใช้จ่าย', type: 'select', int: true, options: postable().filter((a) => a.account_type === 'EXPENSE').map((a) => [a.account_id, `${a.account_code} ${a.account_name}`]) }],
    onSubmit: async (v) => { await api('/finance/bills', { method: 'POST', body: v }); toast('ตั้งเจ้าหนี้แล้ว'); refreshAll(); } });
  }
  function voucherForm(b, v) {
    formDialog({ title: v ? `แก้ไข ${v.voucher_no}` : `ใบสำคัญจ่าย ${b.bill_no}`, sub: v ? `${v.supplier_name} · บิล ${v.bill_no}` : `${b.supplier_name} · ค้างจ่าย ${fmtNumber(b.outstanding_amount)} บาท · ลงบัญชีเมื่ออนุมัติครบ`,
      submitText: 'ส่งอนุมัติ', fields: [
        { name: 'pay_date', label: 'วันที่จ่าย', type: 'date', required: true, value: v ? v.pay_date : todayISO() },
        { name: 'amount', label: 'จำนวน (บาท)', type: 'number', min: 1, step: '0.01', required: true, value: v ? v.amount : b.outstanding_amount },
        { name: 'method', label: 'วิธีจ่าย', type: 'select', options: METHOD, value: v ? v.method : 'TRANSFER' }, { name: 'note', label: 'หมายเหตุ', span: true, value: v && v.note }],
      onSubmit: async (x) => {
        const r = await api(v ? `/finance/payment-vouchers/${v.voucher_id}/resubmit` : '/finance/payment-vouchers', { method: 'POST', body: v ? x : { ...x, bill_id: b.bill_id } });
        toast(`ส่ง ${r.voucher_no} เข้า Workflow อนุมัติแล้ว`); refreshAll();
      } });
  }

  // ---------- เบิกค่าใช้จ่าย ----------
  async function loadExpenses() {
    const rows = await api('/finance/expenses?scope=all');
    document.querySelector('#ex-table tbody').replaceChildren(...rows.map((x) => el('tr', {}, el('td', { class: 'mono', text: x.expense_no }), el('td', { text: fmtDate(x.expense_date) }),
      el('td', { text: x.claimed_by_name || '–' }), el('td', { text: x.category }), el('td', { text: x.account_code ? `${x.account_code} ${x.account_name}` : '–' }),
      el('td', { class: 'num', text: fmtNumber(x.amount) }), el('td', {}, pill(EX_STATUS, x.status), ' ', approvalLink(x.approval_request_id, x.approval_status)),
      el('td', { class: 'col-actions' }, x.status === 'APPROVED' && can('finance:create') && x.claimed_by_emp_id !== document.body.dataset.emp
        ? act('จ่ายเงิน', 'btn-primary', (e) => { if (window.confirm(`จ่าย ${x.expense_no} จำนวน ${fmtNumber(x.amount)} บาท?`)) run(e.currentTarget, () => api(`/finance/expenses/${x.expense_id}/pay`, { method: 'POST' }), `จ่าย ${x.expense_no} แล้ว`); })
        : null))));
  }

  // ---------- รวม ----------
  async function refreshAll() {
    try { await loadAccounts(); await Promise.all([loadSummary(), loadJournals(), loadAR(), loadAP(), loadExpenses(), loadTrialBalance()]); } catch (err) { toast(err.message); }
  }
  document.querySelectorAll('.tab[data-tab]').forEach((tab) => tab.addEventListener('click', () => {
    document.querySelectorAll('.tab[data-tab]').forEach((t) => t.setAttribute('aria-selected', String(t === tab)));
    document.querySelectorAll('[data-panel]').forEach((p) => { p.hidden = p.dataset.panel !== tab.dataset.tab; });
  }));
  if (can('finance:create')) {
    document.getElementById('fin-actions').replaceChildren(act('สร้างสมุดรายวัน', 'btn-primary', () => openJournal(null)), act('สร้างใบแจ้งหนี้', 'btn-secondary', invoiceForm),
      act('ตั้งเจ้าหนี้', 'btn-secondary', billForm));
    if (can('crm:view')) api('/crm/customers').then((c) => { customers = c; }).catch(() => {});
    api('/finance/suppliers').then((s) => { suppliers = s; }).catch(() => {});
  }
  refreshAll();
});
