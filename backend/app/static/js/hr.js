/* HRM: ประวัติเปลี่ยนตำแหน่ง / ย้ายแผนก  GET /employees/{id}/history, POST /employees/{id}/transfers */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDate, fmtBaht, todayISO, avatar, fillSelect, busy, showError, toast, setupDialog } = RE;
  const select = document.getElementById('hr-emp');
  const result = document.getElementById('hr-result');
  const dialog = document.getElementById('transfer-dialog');
  let employees = new Map();
  let current = null;

  function timeline(title, rows, describe) {
    const list = el('ol', { class: 'timeline' }, rows.map((r, i) => el('li', { class: i === 0 ? 'is-latest' : '' },
      el('span', { class: 'when', text: `มีผล ${fmtDate(r.effective_date)}${i === 0 ? ' · ปัจจุบัน' : ''}` }),
      el('span', { class: 'what', text: describe(r) }),
      r.note || r.reason ? el('span', { class: 'muted small', text: ` · ${r.note || r.reason}` }) : null)));
    return el('section', { class: 'card' }, el('h3', { text: title }),
      rows.length ? list : el('p', { class: 'muted', text: 'ยังไม่มีประวัติ' }));
  }

  function render(h) {
    const emp = employees.get(h.emp_id) || { full_name: h.full_name };
    const head = el('section', { class: 'card' },
      el('div', { class: 'card-head' },
        el('section', { class: 'profile-main' }, avatar(emp, 'md'),
          el('div', { class: 'profile-text' },
            el('span', { class: 'profile-id', text: h.emp_id }),
            el('h2', { class: 'profile-name', text: h.full_name }),
            el('div', { class: 'profile-tags' }, el('span', { class: 'pill pill-strong', text: h.position }), el('span', { class: 'pill', text: h.department })),
            el('p', { class: 'muted small', text: `เริ่มงาน ${fmtDate(h.hire_date)}` }))),
        can('employee:update') ? el('button', { class: 'btn btn-primary', type: 'button', text: 'เปลี่ยนตำแหน่ง / ย้ายแผนก', onclick: openTransfer }) : null));
    const grid = el('div', { class: 'grid-2' },
      timeline('ประวัติตำแหน่ง', h.position_history, (r) => r.name),
      timeline('ประวัติแผนก', h.department_history, (r) => r.name));
    const parts = [head, grid];
    if (h.salary_history) parts.push(timeline('ประวัติเงินเดือน (salary:view)', h.salary_history, (r) => fmtBaht(r.base_salary)));
    result.replaceChildren(...parts);
  }

  async function show(empId) {
    if (!empId) { result.replaceChildren(); return; }
    history.replaceState(null, '', `?emp_id=${encodeURIComponent(empId)}`);
    result.replaceChildren(el('section', { class: 'card' }, el('p', { class: 'muted', text: 'กำลังโหลด…' })));
    try {
      current = await api(`/employees/${encodeURIComponent(empId)}/history`);
      render(current);
    } catch (err) {
      result.replaceChildren(el('section', { class: 'card empty-state' }, el('h2', { text: 'โหลดประวัติไม่สำเร็จ' }), el('p', { text: err.message })));
    }
  }

  async function openTransfer() {
    if (!dialog || !current) return;
    showError(document.getElementById('transfer-error'), null);
    document.getElementById('transfer-target').textContent = `${current.emp_id} · ${current.full_name} · ตอนนี้ ${current.position} / ${current.department}`;
    const [positions, depts] = await Promise.all([api('/positions'), api('/departments')]);
    fillSelect(document.getElementById('t-position'), positions, { value: (p) => p.position_id, label: (p) => p.position_name });
    fillSelect(document.getElementById('t-dept'), depts, { value: (d) => d.dept_id, label: (d) => d.dept_name });
    document.getElementById('t-position').value = String(current.position_id);
    document.getElementById('t-dept').value = String(current.dept_id);
    const date = document.getElementById('t-date');
    date.max = todayISO(); date.value = todayISO();
    document.getElementById('t-note').value = '';
    dialog.showModal();
  }

  if (dialog) {
    setupDialog(dialog);
    document.getElementById('transfer-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const errBox = document.getElementById('transfer-error');
      const pos = Number(document.getElementById('t-position').value);
      const dept = Number(document.getElementById('t-dept').value);
      const date = document.getElementById('t-date').value;
      const body = { effective_date: date, note: document.getElementById('t-note').value.trim() || null };
      if (pos !== current.position_id) body.position_id = pos;
      if (dept !== current.dept_id) body.dept_id = dept;
      if (!body.position_id && !body.dept_id) { showError(errBox, new Error('เลือกตำแหน่งหรือแผนกที่ต่างจากปัจจุบันอย่างน้อย 1 อย่าง')); return; }
      if (!date || date > todayISO()) { showError(errBox, new Error('วันที่มีผลต้องไม่อยู่ในอนาคต')); return; }
      busy(e.submitter, async () => {
        try {
          current = await api(`/employees/${encodeURIComponent(current.emp_id)}/transfers`, { method: 'POST', body });
          dialog.close();
          render(current);
          toast('บันทึกการเปลี่ยนตำแหน่ง/ย้ายแผนกแล้ว');
        } catch (err) { showError(errBox, err); }
      });
    });
  }

  select.addEventListener('change', () => show(select.value));
  (async () => {
    try {
      const rows = await api('/employees');
      employees = new Map(rows.map((r) => [r.emp_id, r]));
      fillSelect(select, rows, { value: (r) => r.emp_id, label: (r) => `${r.emp_id} · ${r.full_name} · ${r.position}`, placeholder: `— เลือกพนักงาน (${rows.length} คน) —` });
      select.disabled = false;
    } catch (err) { select.replaceChildren(el('option', { value: '', text: 'โหลดรายชื่อไม่สำเร็จ' })); }
    const initial = new URLSearchParams(window.location.search).get('emp_id') || document.body.dataset.emp;
    if (initial && /^E[0-9]{3,6}$/.test(initial)) { select.value = initial; show(initial); }
  })();
});
