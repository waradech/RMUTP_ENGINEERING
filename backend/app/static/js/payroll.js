/* Payroll Simulator: /payroll/settings, /payroll/tax-brackets, /payroll/runs (+ calculate/approve/pay), /payroll/payslips/{id} */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtNumber, pill, busy, showError, toast, setupDialog, payslipView, fmtPeriod, todayISO } = RE;
  const RUN_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], CALCULATED: ['คำนวณแล้ว', 'pill pill-dotted'], APPROVED: ['อนุมัติแล้ว', 'pill pill-strong'],
    PAID_SIMULATED: ['จ่ายแล้ว (จำลอง)', 'pill pill-solid'] };
  const SETTING_TH = {
    sso_rate_pct: 'ประกันสังคมลูกจ้าง (%)', sso_employer_rate_pct: 'ประกันสังคมนายจ้าง (%)', sso_wage_floor: 'ฐานค่าจ้างขั้นต่ำ (บาท)',
    sso_wage_cap: 'ฐานค่าจ้างสูงสุด (บาท)', sso_monthly_cap: 'เพดานประกันสังคม/เดือน (บาท)', ot_multiplier: 'ตัวคูณ OT วันทำงาน',
    ot_holiday_multiplier: 'ตัวคูณ OT วันหยุด', work_hours_per_month: 'ชั่วโมงทำงาน/เดือน', vat_rate_pct: 'VAT (%)',
    personal_allowance: 'ค่าลดหย่อนส่วนตัว/ปี (บาท)', expense_deduction_pct: 'หักค่าใช้จ่าย (%)', expense_deduction_cap: 'เพดานหักค่าใช้จ่าย/ปี (บาท)',
  };
  const runsBody = document.querySelector('#runs-table tbody');
  const detail = document.getElementById('run-detail');
  const runErr = document.getElementById('run-error');
  const ratesErr = document.getElementById('rates-error');
  const slipDialog = document.getElementById('slip-dialog');
  let brackets = [];
  let openRun = null;
  setupDialog(slipDialog);

  // ---------- runs ----------
  function runButtons(r) {
    const box = el('div', { class: 'row-actions' });
    const act = (label, path, cls, done) => box.append(el('button', { class: `btn btn-sm ${cls}`, type: 'button', text: label,
      onclick: (e) => busy(e.currentTarget, async () => {
        showError(runErr, null);
        try { const d = await api(path, { method: 'POST' }); toast(done); renderDetail(d); } catch (err) { showError(runErr, err); }
      }).then(loadRuns) }));
    box.append(el('button', { class: 'btn btn-sm btn-secondary', type: 'button', text: 'ดู', onclick: () => showRun(r.payroll_run_id) }));
    if (can('payroll:create') && (r.status === 'DRAFT' || r.status === 'CALCULATED')) {
      act(r.status === 'DRAFT' ? 'คำนวณ' : 'คำนวณใหม่', `/payroll/runs/${r.payroll_run_id}/calculate`, 'btn-primary', 'คำนวณเงินเดือนแล้ว');
    }
    if (can('payroll:approve') && r.status === 'CALCULATED') act('อนุมัติ', `/payroll/runs/${r.payroll_run_id}/approve`, 'btn-primary', 'อนุมัติรอบเงินเดือนแล้ว');
    if (can('payroll:approve') && r.status === 'APPROVED') act('บันทึกจ่าย (จำลอง)', `/payroll/runs/${r.payroll_run_id}/pay`, 'btn-dark', 'บันทึกจ่ายแบบจำลองแล้ว');
    return box;
  }

  async function loadRuns() {
    try {
      const rows = await api('/payroll/runs');
      runsBody.replaceChildren(...(rows.length ? rows.map((r) => el('tr', { class: openRun === r.payroll_run_id ? 'is-selected' : '' },
        el('td', { class: 'mono', text: `#${r.payroll_run_id}` }), el('td', { text: fmtPeriod(r.period_year, r.period_month) }),
        el('td', {}, pill(RUN_STATUS, r.status)), el('td', { class: 'num', text: fmtNumber(r.employees) }),
        el('td', { class: 'num', text: fmtNumber(r.total_gross) }), el('td', { class: 'num', text: fmtNumber(r.total_social_security) }),
        el('td', { class: 'num', text: fmtNumber(r.total_withholding_tax) }), el('td', { class: 'num', text: fmtNumber(r.total_net) }),
        el('td', { class: 'col-actions' }, runButtons(r)))) : [el('tr', {}, el('td', { colspan: '9', class: 'muted', text: 'ยังไม่มีรอบเงินเดือน' }))]));
    } catch (err) { runsBody.replaceChildren(el('tr', {}, el('td', { colspan: '9', text: err.message }))); }
  }

  function renderDetail(d) {
    openRun = d.payroll_run_id;
    const deptTable = el('div', { class: 'table-wrap' }, el('table', { class: 'data-table' },
      el('thead', {}, el('tr', {}, el('th', { scope: 'col', text: 'แผนก' }), el('th', { scope: 'col', class: 'num', text: 'คน' }),
        el('th', { scope: 'col', class: 'num', text: 'รวมรายรับ' }), el('th', { scope: 'col', class: 'num', text: 'รวมสุทธิ' }))),
      el('tbody', {}, d.by_department.map((x) => el('tr', {}, el('td', { text: x.department }), el('td', { class: 'num', text: fmtNumber(x.employees) }),
        el('td', { class: 'num', text: fmtNumber(x.total_gross) }), el('td', { class: 'num', text: fmtNumber(x.total_net) })))),
      el('tfoot', {}, el('tr', {}, el('td', { text: 'ทั้งบริษัท' }), el('td', { class: 'num', text: fmtNumber(d.employees) }),
        el('td', { class: 'num', text: fmtNumber(d.total_gross) }), el('td', { class: 'num', text: fmtNumber(d.total_net) })))));
    const slips = el('div', { class: 'table-wrap' }, el('table', { class: 'data-table' },
      el('thead', {}, el('tr', {}, ...['พนักงาน', 'แผนก', 'เงินเดือน', 'OT', 'เพิ่มอื่น', 'ประกันสังคม', 'ภาษี', 'หักอื่น', 'สุทธิ', '']
        .map((h, i) => el('th', { scope: 'col', class: i >= 2 && i <= 8 ? 'num' : '', text: h })))),
      el('tbody', {}, d.payslips.length ? d.payslips.map((s) => el('tr', {},
        el('td', { text: `${s.emp_id} · ${s.full_name}` }), el('td', { text: s.department }), el('td', { class: 'num', text: fmtNumber(s.base_salary) }),
        el('td', { class: 'num', text: fmtNumber(s.ot_pay) }), el('td', { class: 'num', text: fmtNumber(s.allowance + s.bonus + s.commission) }),
        el('td', { class: 'num', text: fmtNumber(s.social_security) }), el('td', { class: 'num', text: fmtNumber(s.withholding_tax) }),
        el('td', { class: 'num', text: fmtNumber(s.other_deduction) }), el('td', { class: 'num', text: fmtNumber(s.net_pay) }),
        el('td', { class: 'col-actions' }, el('button', { class: 'btn btn-sm btn-secondary', type: 'button', text: 'สลิป', onclick: () => openSlip(s.payslip_id) }))))
        : [el('tr', {}, el('td', { colspan: '10', class: 'muted', text: 'ยังไม่ได้คำนวณ (กด "คำนวณ")' }))])));
    detail.replaceChildren(el('section', { class: 'card', 'aria-labelledby': 'detail-title' },
      el('div', { class: 'card-head' }, el('div', {},
        el('h2', { id: 'detail-title', text: `รอบ #${d.payroll_run_id} · ${fmtPeriod(d.period_year, d.period_month)}` }),
        el('p', { class: 'muted', text: `สร้างโดย ${d.run_by || '–'}${d.approved_at ? ` · อนุมัติเมื่อ ${new Date(d.approved_at).toLocaleString('th-TH', { timeZone: 'Asia/Bangkok' })}` : ''}` +
          (d.pending_adjustments ? ` · มีรายการปรับรอคำนวณ ${d.pending_adjustments} รายการ` : '') })), pill(RUN_STATUS, d.status)),
      el('h3', { text: 'ค่าใช้จ่ายเงินเดือนตามแผนก' }), deptTable, el('h3', { text: `สลิปเงินเดือน (${fmtNumber(d.payslips.length)} ใบ)` }), slips));
  }

  async function showRun(id) {
    try { renderDetail(await api(`/payroll/runs/${id}`)); loadRuns(); detail.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (err) { showError(runErr, err); }
  }

  async function openSlip(id) {
    try {
      document.getElementById('slip-body').replaceChildren(payslipView(await api(`/payroll/payslips/${id}`)));
      slipDialog.showModal();
    } catch (err) { toast(err.message); }
  }

  const runForm = document.getElementById('run-form');
  if (runForm) {
    const month = document.getElementById('run-month');
    month.value = todayISO().slice(0, 7); month.max = todayISO().slice(0, 7);
    runForm.addEventListener('submit', (e) => {
      e.preventDefault();
      if (!month.value) { showError(runErr, new Error('เลือกงวดเดือน')); return; }
      if (month.value > todayISO().slice(0, 7)) { showError(runErr, new Error('สร้างรอบล่วงหน้าเกินเดือนปัจจุบันไม่ได้')); return; }
      busy(e.submitter, async () => {
        showError(runErr, null);
        try {
          const d = await api('/payroll/runs', { method: 'POST', body: { period_year: Number(month.value.slice(0, 4)), period_month: Number(month.value.slice(5, 7)) } });
          toast(`สร้างรอบ #${d.payroll_run_id} แล้ว`); renderDetail(d);
        } catch (err) { showError(runErr, err); }
      }).then(loadRuns);
    });
  }

  // ---------- settings ----------
  function renderSettings(data) {
    document.getElementById('pr-disclaimer').firstChild.textContent = `${data.disclaimer} `;
    document.querySelector('#settings-table tbody').replaceChildren(...data.settings.map((s) => {
      const cell = el('td', { class: 'num', text: fmtNumber(Number(s.value)) });
      const edit = can('payroll:update') ? el('button', { class: 'btn btn-sm btn-ghost', type: 'button', text: 'แก้ไข', onclick: (e) => {
        const raw = window.prompt(`${SETTING_TH[s.setting_key] || s.setting_key}\nค่าใหม่${s.value_type === 'AMOUNT' ? ' (บาทเต็ม)' : ''}:`, String(s.value));
        if (raw === null) return;
        const value = raw.trim().replace(/,/g, '');
        if (!/^[0-9]+(\.[0-9]{1,4})?$/.test(value) || (s.value_type === 'AMOUNT' && value.includes('.'))) { showError(ratesErr, new Error('รูปแบบตัวเลขไม่ถูกต้อง')); return; }
        busy(e.currentTarget, async () => {
          try { renderSettings(await api(`/payroll/settings/${s.setting_key}`, { method: 'PUT', body: { value } })); showError(ratesErr, null); toast('บันทึกอัตราจำลองแล้ว'); } catch (err) { showError(ratesErr, err); }
        });
      } }) : null;
      return el('tr', {}, el('td', {}, el('span', { text: SETTING_TH[s.setting_key] || s.setting_key }), el('div', { class: 'muted small mono', text: s.setting_key })), cell, el('td', { class: 'col-actions' }, edit));
    }));
    brackets = data.tax_brackets.map((b) => ({ ...b }));
    renderBrackets();
  }

  function renderBrackets() {
    const editable = can('payroll:update');
    document.querySelector('#brackets-table tbody').replaceChildren(...brackets.map((b, i) => {
      const last = i === brackets.length - 1;
      const maxCell = editable && !last
        ? el('input', { type: 'number', min: '1', step: '1', value: b.max_income ?? '', 'aria-label': `เพดานขั้นที่ ${i + 1}`,
          onchange: (e) => { b.max_income = Number(e.target.value); if (brackets[i + 1]) brackets[i + 1].min_income = b.max_income; renderBrackets(); } })
        : document.createTextNode(b.max_income === null || b.max_income === undefined ? 'ไม่จำกัด' : fmtNumber(b.max_income));
      const rateCell = editable ? el('input', { type: 'number', min: '0', max: '100', step: '0.01', value: b.rate_pct, 'aria-label': `อัตราขั้นที่ ${i + 1}`,
        onchange: (e) => { b.rate_pct = e.target.value; } }) : document.createTextNode(String(Number(b.rate_pct)));
      return el('tr', {}, el('td', { class: 'num', text: fmtNumber(b.min_income) }), el('td', { class: 'num' }, maxCell), el('td', { class: 'num' }, rateCell));
    }));
  }

  if (can('payroll:update')) {
    document.getElementById('br-add').addEventListener('click', () => {
      const last = brackets[brackets.length - 1];
      const start = last ? (last.min_income || 0) + 1000000 : 0;
      if (last) last.max_income = start;
      brackets.push({ min_income: start, max_income: null, rate_pct: last ? last.rate_pct : '0' });
      renderBrackets();
    });
    document.getElementById('br-remove').addEventListener('click', () => {
      if (brackets.length <= 1) return;
      brackets.pop(); brackets[brackets.length - 1].max_income = null; renderBrackets();
    });
    document.getElementById('br-save').addEventListener('click', (e) => busy(e.currentTarget, async () => {
      try {
        renderSettings(await api('/payroll/tax-brackets', { method: 'PUT', body: { brackets: brackets.map((b) => ({ min_income: b.min_income, max_income: b.max_income ?? null, rate_pct: String(b.rate_pct) })) } }));
        showError(ratesErr, null); toast('บันทึกขั้นภาษีจำลองแล้ว');
      } catch (err) { showError(ratesErr, err); }
    }));
  }

  api('/payroll/settings').then(renderSettings).catch((err) => showError(ratesErr, err));
  loadRuns();
});
