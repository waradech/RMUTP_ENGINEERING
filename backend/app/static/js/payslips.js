/* สลิปเงินเดือนของฉัน: GET /payroll/my-payslips, /payroll/payslips/{id} (เฉพาะของตนเองและรอบที่อนุมัติแล้ว) */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, fmtNumber, payslipView, fmtPeriod } = RE;
  const tbody = document.querySelector('#slips-table tbody');
  const view = document.getElementById('slip-view');
  const RUN_TH = { APPROVED: 'อนุมัติแล้ว', PAID_SIMULATED: 'จ่ายแล้ว (จำลอง)' };

  async function open(id, tr) {
    tbody.querySelectorAll('tr').forEach((r) => r.classList.toggle('is-selected', r === tr));
    try { view.replaceChildren(payslipView(await api(`/payroll/payslips/${id}`))); } catch (err) { view.replaceChildren(el('p', { class: 'form-error', text: err.message })); }
  }

  api('/payroll/my-payslips').then((rows) => {
    document.getElementById('slip-count').textContent = rows.length ? `${fmtNumber(rows.length)} งวด` : 'ยังไม่มีสลิปที่อนุมัติแล้ว';
    tbody.replaceChildren(...rows.map((s) => {
      const tr = el('tr', {},
        el('td', {}, el('button', { class: 'btn btn-ghost btn-sm', type: 'button', text: fmtPeriod(s.period_year, s.period_month), onclick: () => open(s.payslip_id, tr) })),
        el('td', { text: RUN_TH[s.run_status] || s.run_status }), el('td', { class: 'num', text: fmtNumber(s.gross_pay) }), el('td', { class: 'num', text: fmtNumber(s.net_pay) }));
      return tr;
    }));
    if (rows.length) open(rows[0].payslip_id, tbody.firstChild);
  }).catch((err) => { document.getElementById('slip-count').textContent = err.message; });
});
