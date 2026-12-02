/* การลา: GET /leave/balances, /leave/types, /leave/requests · POST /leave/requests, /leave/requests/{id}/submit|cancel */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDate, fmtNumber, pill, busy, showError, toast, todayISO, fillSelect } = RE;
  const LEAVE_STATUS = { DRAFT: ['ร่าง', 'pill pill-dashed'], PENDING: ['รออนุมัติ', 'pill pill-dotted'], APPROVED: ['อนุมัติแล้ว', 'pill pill-strong'],
    REJECTED: ['ไม่อนุมัติ', 'pill pill-solid'], CANCELLED: ['ยกเลิก', 'pill pill-muted'] };
  const FLOW_TH = { APPROVED: 'อนุมัติครบแล้ว', REJECTED: 'ไม่อนุมัติ', RETURNED: 'ส่งกลับแก้ไข', CANCELLED: 'ยกเลิกแล้ว' };
  const year = Number(todayISO().slice(0, 4));
  const yearSel = document.getElementById('bal-year');
  const tbody = document.querySelector('#leave-table tbody');
  const statusSel = document.getElementById('f-status');
  const form = document.getElementById('leave-form');
  let scope = 'mine';
  let types = [];

  const days = (n) => `${fmtNumber(Number(n))} วัน`;

  async function loadBalances() {
    const grid = document.getElementById('bal-grid');
    try {
      const rows = await api(`/leave/balances?year=${yearSel.value}`);
      if (!rows.length) { grid.replaceChildren(el('p', { class: 'muted', text: `ยังไม่มีสิทธิ์วันลาของปี ${yearSel.value}` })); return; }
      grid.replaceChildren(...rows.map((b) => {
        const entitled = Number(b.entitled_days);
        const meter = el('div', { class: `meter${Number(b.available_days) <= 1 ? ' is-low' : ''}`, role: 'img',
          'aria-label': `ใช้ไป ${b.used_days} จาก ${b.entitled_days} วัน` }, el('span'));
        meter.firstChild.style.width = `${entitled ? Math.min(100, (Number(b.used_days) / entitled) * 100) : 0}%`;
        return el('div', { class: 'stat' },
          el('span', { class: 'stat-label', text: b.name_th }),
          el('span', { class: 'stat-value', text: days(b.remaining_days) }),
          meter,
          el('span', { class: 'stat-note', text: `สิทธิ์ ${days(b.entitled_days)} · ใช้ไป ${days(b.used_days)} · รออนุมัติ ${days(b.pending_days)} · ยื่นได้อีก ${days(b.available_days)}` }));
      }));
    } catch (err) { grid.replaceChildren(el('p', { class: 'form-error', text: err.message })); }
  }

  function actions(r) {
    if (scope !== 'mine') return null;
    const box = el('div', { class: 'row-actions' });
    if (r.status === 'DRAFT') {
      box.append(el('button', { class: 'btn btn-primary btn-sm', type: 'button', text: r.approval_status === 'RETURNED' ? 'ส่งใหม่' : 'ส่งขออนุมัติ',
        onclick: (e) => run(e.currentTarget, `/leave/requests/${r.leave_request_id}/submit`, 'ส่งใบลาเพื่ออนุมัติแล้ว') }));
    }
    if (r.status === 'DRAFT' || r.status === 'PENDING') {
      box.append(el('button', { class: 'btn btn-secondary btn-sm', type: 'button', text: 'ยกเลิก',
        onclick: (e) => { if (window.confirm(`ยกเลิกใบลา #${r.leave_request_id}?`)) run(e.currentTarget, `/leave/requests/${r.leave_request_id}/cancel`, 'ยกเลิกใบลาแล้ว'); } }));
    }
    return box;
  }

  function run(button, path, message) {
    busy(button, async () => {
      try { await api(path, { method: 'POST' }); toast(message); } catch (err) { toast(err.message); }
    }).then(refresh);
  }

  async function loadList() {
    const params = new URLSearchParams({ scope });
    if (statusSel.value) params.set('status', statusSel.value);
    tbody.replaceChildren(el('tr', {}, el('td', { colspan: '8', class: 'muted', text: 'กำลังโหลด…' })));
    try {
      const rows = await api(`/leave/requests?${params}`);
      document.getElementById('list-count').textContent = `${fmtNumber(rows.length)} ใบ`;
      tbody.replaceChildren(...(rows.length ? rows.map((r) => el('tr', {},
        el('td', { class: 'mono', text: r.leave_request_id }), el('td', { text: `${r.emp_id} · ${r.full_name}` }), el('td', { text: r.leave_name }),
        el('td', { text: r.start_date === r.end_date ? fmtDate(r.start_date) : `${fmtDate(r.start_date)} – ${fmtDate(r.end_date)}` }),
        el('td', { class: 'num', text: fmtNumber(Number(r.days)) }), el('td', {}, pill(LEAVE_STATUS, r.status)),
        el('td', {}, r.approval_request_id ? el('a', { href: `/app/approvals?request=${r.approval_request_id}`,
          text: `#${r.approval_request_id} · ${r.approval_status === 'PENDING' ? `รอขั้นที่ ${r.current_step_order}` : (FLOW_TH[r.approval_status] || r.approval_status)}` }) : '–'),
        el('td', { class: 'col-actions' }, actions(r)))) : [el('tr', {}, el('td', { colspan: '8', class: 'muted', text: 'ไม่มีใบลา' }))]));
    } catch (err) { tbody.replaceChildren(el('tr', {}, el('td', { colspan: '8', text: err.message }))); }
  }

  const refresh = () => Promise.all([loadBalances(), loadList()]);

  // ประมาณจำนวนวัน (Backend คำนวณจริงโดยหักวันหยุดบริษัทด้วย)
  function preview() {
    const box = document.getElementById('l-preview');
    const s = document.getElementById('l-start').value;
    const e = document.getElementById('l-end').value;
    const t = types.find((x) => String(x.leave_type_id) === document.getElementById('l-type').value);
    if (!s || !e || !t) { box.hidden = true; return; }
    if (s.slice(0, 4) !== e.slice(0, 4)) { box.hidden = false; box.textContent = 'ใบลา 1 ใบต้องอยู่ในปีเดียวกัน กรุณาแยกยื่น 2 ใบ'; return; }
    if (e < s) { box.hidden = false; box.textContent = 'วันสิ้นสุดต้องไม่ก่อนวันเริ่ม'; return; }
    let n = 0;
    for (let d = new Date(`${s}T00:00:00Z`); d <= new Date(`${e}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + 1)) {
      if (t.leave_code === 'MATERNITY' || (d.getUTCDay() !== 0 && d.getUTCDay() !== 6)) n += 1;
    }
    box.hidden = false;
    box.textContent = `ประมาณ ${n} วัน${t.leave_code === 'MATERNITY' ? ' (นับวันปฏิทิน)' : ' (ไม่รวมเสาร์-อาทิตย์ ระบบจะหักวันหยุดบริษัทให้อีกครั้ง)'}`;
  }

  if (form) {
    ['l-type', 'l-start', 'l-end'].forEach((id) => document.getElementById(id).addEventListener('change', preview));
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const errBox = document.getElementById('leave-error');
      const body = { leave_type_id: Number(document.getElementById('l-type').value), start_date: document.getElementById('l-start').value,
        end_date: document.getElementById('l-end').value, reason: document.getElementById('l-reason').value.trim() || null,
        submit: e.submitter ? e.submitter.value !== 'draft' : true };
      if (!body.leave_type_id || !body.start_date || !body.end_date) { showError(errBox, new Error('กรอกประเภทการลาและช่วงวันที่ให้ครบ')); return; }
      if (body.end_date < body.start_date) { showError(errBox, new Error('วันสิ้นสุดต้องไม่ก่อนวันเริ่ม')); return; }
      if (body.start_date.slice(0, 4) !== body.end_date.slice(0, 4)) { showError(errBox, new Error('ใบลา 1 ใบต้องอยู่ในปีปฏิทินเดียวกัน (ลาข้ามปีให้แยกยื่น 2 ใบ)')); return; }
      showError(errBox, null);
      busy(e.submitter, async () => {
        try {
          const r = await api('/leave/requests', { method: 'POST', body });
          toast(body.submit ? `ส่งใบลา #${r.leave_request_id} (${r.days} วัน) เพื่ออนุมัติแล้ว` : `บันทึกร่างใบลา #${r.leave_request_id} แล้ว`);
          form.reset(); preview();
          await refresh();
        } catch (err) { showError(errBox, err); }
      });
    });
    api('/leave/types').then((rows) => {
      types = rows;
      fillSelect(document.getElementById('l-type'), rows, { value: (t) => t.leave_type_id, label: (t) => `${t.name_th}${t.is_paid ? '' : ' (ไม่ได้รับค่าจ้าง)'}` });
    }).catch(() => {});
  }

  document.querySelectorAll('.tab[data-scope]').forEach((tab) => tab.addEventListener('click', () => {
    scope = tab.dataset.scope;
    document.querySelectorAll('.tab[data-scope]').forEach((t) => t.setAttribute('aria-selected', String(t === tab)));
    loadList();
  }));
  statusSel.addEventListener('change', loadList);
  for (const y of [year - 1, year, year + 1]) yearSel.append(el('option', { value: y, text: y }));
  yearSel.value = String(year);
  yearSel.addEventListener('change', loadBalances);
  refresh();
});
