/* เบิกค่าใช้จ่ายของฉัน: GET /finance/expenses?scope=mine, /finance/expense-accounts · POST/PUT /finance/expenses, POST /finance/expenses/{id}/submit */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, fmtDate, fmtNumber, pill, busy, toast, todayISO, formDialog } = RE;
  const EX_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], SUBMITTED: ['รออนุมัติ', 'pill pill-dotted'], APPROVED: ['อนุมัติแล้ว รอจ่าย', 'pill pill-strong'],
    REJECTED: ['ไม่อนุมัติ', 'pill pill-muted'], PAID: ['จ่ายแล้ว', 'pill pill-solid'] };
  const CATEGORIES = ['ค่าเดินทาง', 'ค่าซอฟต์แวร์และคลาวด์', 'ค่าเลี้ยงรับรอง', 'ค่าวัสดุสำนักงาน', 'อื่น ๆ'];
  let accounts = [];

  function form(x) {
    formDialog({ title: x ? `แก้ไข ${x.expense_no}` : 'เบิกค่าใช้จ่าย', sub: x && x.approval_status === 'RETURNED' ? 'ถูกส่งกลับแก้ไข: แก้แล้วกด "ส่งใหม่" ในตาราง' : 'บันทึกเป็นร่างก่อน แล้วกดส่งอนุมัติ', fields: [
      { name: 'expense_date', label: 'วันที่ค่าใช้จ่าย', type: 'date', required: true, value: x ? x.expense_date : todayISO(), max: todayISO() },
      { name: 'category', label: 'หมวด', type: 'select', options: CATEGORIES.map((c) => [c, c]), value: x ? x.category : CATEGORIES[0] },
      { name: 'account_id', label: 'บัญชีค่าใช้จ่าย', type: 'select', int: true, required: true, options: accounts.map((a) => [a.account_id, `${a.account_code} ${a.account_name}`]), value: x && x.account_id },
      { name: 'amount', label: 'จำนวนเงิน (บาท)', type: 'number', min: 1, step: '0.01', required: true, value: x && x.amount },
      { name: 'project_id', label: 'โครงการ (ไม่บังคับ เช่น P001)', maxlength: 7, value: x && x.project_id },
      { name: 'description', label: 'รายละเอียด', span: true, value: x && x.description }],
    onSubmit: async (v) => {
      if (v.project_id) v.project_id = v.project_id.toUpperCase();
      if (v.expense_date > todayISO()) throw new Error('วันที่ต้องไม่อยู่ในอนาคต');
      const r = await api(x ? `/finance/expenses/${x.expense_id}` : '/finance/expenses', { method: x ? 'PUT' : 'POST', body: v });
      toast(`บันทึก ${r.expense_no} (${fmtNumber(r.amount)} บาท) แล้ว`); load();
    } });
  }

  async function load() {
    const rows = await api('/finance/expenses?scope=mine');
    document.querySelector('#my-ex-table tbody').replaceChildren(...(rows.length ? rows.map((x) => {
      const box = el('div', { class: 'row-actions' });
      if (x.status === 'DRAFT') {
        box.append(el('button', { class: 'btn btn-secondary btn-sm', type: 'button', text: 'แก้ไข', onclick: () => form(x) }),
          el('button', { class: 'btn btn-primary btn-sm', type: 'button', text: x.approval_status === 'RETURNED' ? 'ส่งใหม่' : 'ส่งอนุมัติ', onclick: (e) => busy(e.currentTarget, async () => {
            try { await api(`/finance/expenses/${x.expense_id}/submit`, { method: 'POST' }); toast(`ส่ง ${x.expense_no} เข้า Workflow แล้ว`); } catch (err) { toast(err.message); }
          }).then(load) }));
      }
      return el('tr', {}, el('td', { class: 'mono', text: x.expense_no }), el('td', { text: fmtDate(x.expense_date) }), el('td', { text: x.category }),
        el('td', { text: x.description || '' }), el('td', { text: x.project_id || '–' }), el('td', { class: 'num', text: fmtNumber(x.amount) }),
        el('td', {}, pill(EX_STATUS, x.status), x.approval_request_id ? [' ', el('a', { href: `/app/approvals?request=${x.approval_request_id}`, text: 'ดู Workflow' })] : null),
        el('td', { class: 'col-actions' }, box));
    }) : [el('tr', {}, el('td', { colspan: '8', class: 'muted', text: 'ยังไม่มีรายการเบิก' }))]));
  }

  document.getElementById('ex-new').addEventListener('click', () => form(null));
  api('/finance/expense-accounts').then((a) => { accounts = a; }).catch((err) => toast(err.message));
  load().catch((err) => toast(err.message));
});
