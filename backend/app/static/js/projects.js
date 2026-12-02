/* หน้าจัดการโครงการและมอบหมายงาน
   GET /projects · GET /projects/{id} · POST /projects · POST /projects/{id}/members · PATCH /projects/{id}/status */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtNumber, fmtDate, pill, personCell, PROJECT_STATUS, toast, showError, busy, fillSelect, nextCode, setupDialog } = RE;
  const tbody = document.querySelector('#proj-table tbody');
  const count = document.getElementById('proj-count');
  const filter = document.getElementById('p-status-filter');
  const detail = document.getElementById('project-detail');
  const CLOSED = ['COMPLETED', 'CANCELLED'];
  let projects = [];
  let selected = new URLSearchParams(window.location.search).get('project');
  let employeesCache = null;

  async function activeEmployees() {
    if (!employeesCache) employeesCache = can('employee:view') ? await api('/employees?status=ACTIVE') : [];
    return employeesCache;
  }

  async function loadList() {
    tbody.replaceChildren(el('tr', {}, el('td', { colspan: '9', class: 'muted', text: 'กำลังโหลด…' })));
    try {
      const qs = filter.value ? `?status=${encodeURIComponent(filter.value)}` : '';
      projects = await api(`/projects${qs}`);
      if (!filter.value) window.allProjectIds = projects.map((p) => p.project_id);
      count.textContent = `${projects.length} โครงการ${filter.value ? ' (ตามตัวกรอง)' : ''}`;
      if (!projects.length) {
        tbody.replaceChildren(el('tr', {}, el('td', { colspan: '9', class: 'muted', text: 'ไม่พบโครงการตามเงื่อนไข' })));
        return;
      }
      tbody.replaceChildren(...projects.map((p) => el('tr', { class: p.project_id === selected ? 'is-selected' : null, dataset: { pid: p.project_id } },
        el('td', { class: 'mono', text: p.project_id }),
        el('td', { text: p.project_name }),
        el('td', { text: p.customer_name || 'โครงการภายใน' }),
        el('td', { text: p.manager_name || '–' }),
        el('td', { class: 'num', text: fmtNumber(p.project_value) }),
        el('td', { text: `${fmtDate(p.start_date)} – ${fmtDate(p.end_date)}` }),
        el('td', { class: 'num', text: fmtNumber(p.active_members) }),
        el('td', {}, pill(PROJECT_STATUS, p.status), p.is_late ? [' ', el('span', { class: 'pill pill-solid', text: 'ล่าช้า' })] : null),
        el('td', { class: 'col-actions' }, el('button', { class: 'btn btn-secondary btn-sm', type: 'button', text: 'รายละเอียด', onclick: () => loadDetail(p.project_id) })))));
    } catch (err) {
      count.textContent = 'โหลดไม่สำเร็จ';
      tbody.replaceChildren(el('tr', {}, el('td', { colspan: '9', text: err.message })));
    }
  }

  function markSelected() {
    tbody.querySelectorAll('tr').forEach((tr) => tr.classList.toggle('is-selected', tr.dataset.pid === selected));
  }

  async function loadDetail(pid) {
    selected = pid;
    markSelected();
    history.replaceState(null, '', `?project=${encodeURIComponent(pid)}`);
    detail.replaceChildren(el('div', { class: 'card empty-state' }, el('p', { class: 'muted', text: `กำลังโหลด ${pid}…` })));
    try {
      renderDetail(await api(`/projects/${encodeURIComponent(pid)}`));
      detail.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch (err) {
      detail.replaceChildren(el('div', { class: 'card empty-state' }, el('h2', { text: 'โหลดรายละเอียดไม่สำเร็จ' }), el('p', { text: err.message })));
    }
  }

  function renderDetail(p) {
    const closed = CLOSED.includes(p.status);
    const open = p.members.filter((m) => !m.end_date);
    const info = el('dl', { class: 'detail-grid' },
      ...[['ลูกค้า', p.customer_name || 'โครงการภายใน'], ['ผู้จัดการโครงการ', p.manager_name || '–'], ['มูลค่าโครงการ', `${fmtNumber(p.project_value)} บาท`],
        ['งบประมาณ', p.budget_amount === null ? '–' : `${fmtNumber(p.budget_amount)} บาท`], ['ระยะเวลา', `${fmtDate(p.start_date)} – ${fmtDate(p.end_date)}`],
        ['ความคืบหน้า', `${p.progress_pct}%`]].map(([k, v]) => el('div', {}, el('dt', { text: k }), el('dd', { text: v }))));

    const memberTable = p.members.length === 0
      ? el('p', { class: 'info-line', text: 'ยังไม่มีการมอบหมายพนักงาน' })
      : el('div', { class: 'table-wrap' }, el('table', { class: 'data-table' },
        el('thead', {}, el('tr', {}, ...['รหัส', 'ชื่อ-นามสกุล', 'บทบาท', 'สัดส่วน', 'เริ่มมอบหมาย', 'สิ้นสุด'].map((h, i) => el('th', { scope: 'col', class: i === 3 ? 'num' : null, text: h })))),
        el('tbody', {}, p.members.map((m) => el('tr', { class: m.end_date ? 'is-closed' : null },
          el('td', { class: 'mono', text: m.emp_id }), el('td', {}, personCell(m)), el('td', { text: m.role }),
          el('td', { class: 'num', text: `${m.allocation_pct}%` }), el('td', { text: fmtDate(m.assigned_date) }),
          el('td', {}, m.end_date ? `${fmtDate(m.end_date)} (ปิดแล้ว)` : el('span', { class: 'pill pill-strong', text: 'ยังรับผิดชอบอยู่' })))))));

    const head = el('div', { class: 'card-head' },
      el('div', {}, el('span', { class: 'profile-id', text: p.project_id }), el('h2', { text: p.project_name }),
        el('p', {}, pill(PROJECT_STATUS, p.status), p.is_late ? [' ', el('span', { class: 'pill pill-solid', text: 'ล่าช้า' })] : null)),
      el('div', { class: 'row-actions' },
        can('task:view') ? el('a', { class: 'btn btn-secondary', href: `/app/project-work?project=${encodeURIComponent(p.project_id)}`, text: 'Milestones · Tasks · Timesheets' }) : null,
        can('project:create') && !closed
          ? el('button', { class: 'btn btn-primary', type: 'button', text: 'มอบหมายพนักงาน', onclick: () => openAssign(p) })
          : null));

    const card = el('section', { class: 'card', 'aria-label': `รายละเอียดโครงการ ${p.project_id}` }, head, info,
      el('h3', { text: `สมาชิกโครงการ (ยังรับผิดชอบ ${open.length} คน · รวมประวัติ ${p.members.length} รายการ)` }), memberTable);
    if (can('project:update')) card.append(statusForm(p, open.length));
    detail.replaceChildren(card);
  }

  function statusForm(p, openCount) {
    const select = el('select', { id: 'status-select' }, ...Object.entries(PROJECT_STATUS).map(([code, [label]]) =>
      el('option', { value: code, text: label, selected: code === p.status })));
    const error = el('p', { class: 'form-error', role: 'alert', hidden: true });
    const confirmBox = el('div', { class: 'confirm-box', hidden: true });
    const submit = el('button', { class: 'btn btn-primary', type: 'submit', text: 'บันทึกสถานะ' });
    const form = el('form', { class: 'status-form', novalidate: true },
      el('div', { class: 'field' }, el('label', { for: 'status-select', text: 'เปลี่ยนสถานะโครงการ' }), select), submit);

    async function apply(target) {
      await busy(submit, async () => {
        try {
          const r = await api(`/projects/${encodeURIComponent(p.project_id)}/status`, { method: 'PATCH', body: { status: target } });
          toast(`${p.project_id}: ${PROJECT_STATUS[r.old_status][0]} → ${PROJECT_STATUS[r.status][0]}`
            + (r.closed_assignments ? ` · ปิดการมอบหมายอัตโนมัติ ${r.closed_assignments} รายการ` : ''));
          await loadList();
          await loadDetail(p.project_id);
        } catch (err) { showError(error, err); }
      });
    }

    form.addEventListener('submit', (e) => {
      e.preventDefault();
      showError(error, null);
      const target = select.value;
      if (target === p.status) { showError(error, new Error('สถานะเดิมอยู่แล้ว')); return; }
      if (CLOSED.includes(target) && openCount > 0) {
        // ยืนยันในหน้าเว็บ (ไม่ใช้ confirm() ของ browser)
        confirmBox.replaceChildren(
          el('p', {}, el('strong', { text: `เปลี่ยนเป็น "${PROJECT_STATUS[target][0]}" ` }),
            `ระบบจะปิดการมอบหมายที่ยังเปิดอยู่ ${openCount} รายการ โดยใส่วันสิ้นสุดเป็นวันนี้ ประวัติยังเก็บไว้ครบ และจะมอบหมายพนักงานเพิ่มในโครงการนี้ไม่ได้อีก`),
          el('div', { class: 'confirm-actions' },
            el('button', { class: 'btn btn-primary btn-sm', type: 'button', text: 'ยืนยันเปลี่ยนสถานะ', onclick: () => { confirmBox.hidden = true; apply(target); } }),
            el('button', { class: 'btn btn-secondary btn-sm', type: 'button', text: 'ยกเลิก', onclick: () => { confirmBox.hidden = true; select.value = p.status; } })));
        confirmBox.hidden = false;
        return;
      }
      apply(target);
    });
    return el('div', {}, form, confirmBox, error);
  }

  // ---------------- สร้างโครงการ ----------------
  const addDialog = document.getElementById('add-project-dialog');
  if (addDialog) {
    setupDialog(addDialog);
    const form = document.getElementById('add-project-form');
    const error = document.getElementById('add-project-error');
    document.getElementById('open-add-project').addEventListener('click', async () => {
      form.reset();
      showError(error, null);
      try {
        const [customers, emps] = await Promise.all([api('/customers'), activeEmployees()]);
        fillSelect(document.getElementById('n-customer'), customers, { value: (c) => c.customer_id, label: (c) => `${c.customer_code} · ${c.company_name}`, placeholder: '— โครงการภายใน —' });
        fillSelect(document.getElementById('n-manager'), emps, { value: (e) => e.emp_id, label: (e) => `${e.emp_id} · ${e.full_name} (${e.position})`, placeholder: '— ยังไม่กำหนด —' });
      } catch (err) { showError(error, err); }
      document.getElementById('n-id').value = nextCode(window.allProjectIds || projects.map((p) => p.project_id), 'P');
      renderPreview();
      addDialog.showModal();
    });

    // Live Preview ของโครงการที่กำลังกรอก (คำนวณในเครื่อง ยังไม่ส่ง server)
    const optText = (id) => { const s = document.getElementById(id); return s.value && s.selectedOptions[0] ? s.selectedOptions[0].textContent : ''; };
    function renderPreview() {
      const v = (id) => document.getElementById(id).value.trim();
      const pid = v('n-id').toUpperCase();
      const name = v('n-name');
      const value = Math.max(0, Math.round(Number(v('n-value') || 0)));
      const budget = v('n-budget') === '' ? null : Math.max(0, Math.round(Number(v('n-budget'))));
      const start = v('n-start'); const end = v('n-end');
      const days = start && end ? Math.round((Date.parse(end) - Date.parse(start)) / 86400000) + 1 : null;
      document.getElementById('pp-id').textContent = pid || 'P—';
      const nameBox = document.getElementById('pp-name');
      nameBox.textContent = name || 'ชื่อโครงการ';
      nameBox.classList.toggle('is-placeholder', !name);
      document.getElementById('pp-tags').replaceChildren(pill(PROJECT_STATUS, v('n-status')), el('span', { class: 'pill', text: optText('n-customer') ? 'โครงการลูกค้า' : 'โครงการภายใน' }));
      document.getElementById('pp-list').replaceChildren(...[
        ['ลูกค้า', optText('n-customer') || 'ภายในบริษัท'], ['ผู้จัดการ', optText('n-manager') || 'ยังไม่กำหนด'],
        ['ระยะเวลา', start || end ? `${start ? fmtDate(start) : '?'} – ${end ? fmtDate(end) : '?'}${days && days > 0 ? ` (${fmtNumber(days)} วัน)` : ''}` : '–'],
        ['งบประมาณ', budget === null ? '–' : `${fmtNumber(budget)} บาท`],
      ].map(([k, val]) => el('li', {}, el('span', { class: 'muted', text: k }), el('span', { text: val }))));
      document.getElementById('pp-value').textContent = `${fmtNumber(value)} บาท`;
      const pct = budget !== null && value > 0 ? Math.round((budget / value) * 100) : null;
      const bar = document.getElementById('pp-meter-bar');
      bar.style.width = `${Math.min(100, pct || 0)}%`;
      document.getElementById('pp-meter').classList.toggle('is-low', pct !== null && pct > 100);
      document.getElementById('pp-meter-text').textContent = pct === null ? 'กรอกงบประมาณเพื่อดูสัดส่วนเทียบมูลค่า' : `งบประมาณ ${pct}% ของมูลค่าโครงการ${pct > 100 ? ' (เกินมูลค่า)' : ''}`;
      const ids = window.allProjectIds || projects.map((p) => p.project_id);
      const idOk = /^P[0-9]{3,6}$/.test(pid);
      const checks = [
        [idOk && !ids.includes(pid), idOk && ids.includes(pid) ? `รหัส ${pid} ซ้ำกับโครงการที่มีอยู่` : 'รหัสโครงการรูปแบบ P001 และไม่ซ้ำ'],
        [Boolean(name), 'กรอกชื่อโครงการ'], [v('n-value') !== '' && Number(v('n-value')) >= 0, 'มูลค่าโครงการ 0 บาทขึ้นไป'],
        [!(start && end) || end >= start, 'วันสิ้นสุดไม่ก่อนวันเริ่ม'],
      ];
      document.getElementById('pp-check').replaceChildren(...checks.map(([ok, text]) => el('li', { class: ok ? 'is-ok' : null }, RE.icon(ok ? 'check' : 'x-circle'), text)));
    }
    form.addEventListener('input', renderPreview);
    form.addEventListener('change', renderPreview);
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const v = (id) => document.getElementById(id).value.trim();
      const body = { project_id: v('n-id').toUpperCase(), project_name: v('n-name'), project_value: v('n-value'), status: v('n-status') };
      if (v('n-customer')) body.customer_id = Number(v('n-customer'));
      if (v('n-manager')) body.manager_emp_id = v('n-manager');
      if (v('n-budget')) body.budget_amount = v('n-budget');
      if (v('n-start')) body.start_date = v('n-start');
      if (v('n-end')) body.end_date = v('n-end');
      if (v('n-desc')) body.description = v('n-desc');
      const problems = [];
      if (!/^P[0-9]{3,6}$/.test(body.project_id)) problems.push('รหัสโครงการต้องอยู่ในรูปแบบ P001');
      if (!body.project_name) problems.push('กรอกชื่อโครงการ');
      if (body.project_value === '' || Number(body.project_value) < 0) problems.push('กรอกมูลค่าโครงการ (0 ขึ้นไป)');
      if (body.start_date && body.end_date && body.end_date < body.start_date) problems.push('วันสิ้นสุดต้องไม่ก่อนวันเริ่ม');
      if (problems.length) { showError(error, new Error(problems.join('\n'))); return; }
      busy(e.submitter, async () => {
        try {
          const created = await api('/projects', { method: 'POST', body });
          addDialog.close();
          toast(`สร้างโครงการ ${created.project_id} แล้ว`);
          filter.value = '';
          await loadList();
          await loadDetail(created.project_id);
        } catch (err) { showError(error, err); }
      });
    });
  }

  // ---------------- มอบหมายพนักงาน ----------------
  const assignDialog = document.getElementById('assign-dialog');
  let assignProject = null;
  async function openAssign(p) {
    if (!assignDialog) return;
    assignProject = p;
    const form = document.getElementById('assign-form');
    const error = document.getElementById('assign-error');
    form.reset();
    showError(error, null);
    document.getElementById('assign-target').textContent = `${p.project_id} · ${p.project_name}`;
    const openIds = new Set(p.members.filter((m) => !m.end_date).map((m) => m.emp_id));
    try {
      const emps = (await activeEmployees()).filter((e) => !openIds.has(e.emp_id));
      fillSelect(document.getElementById('m-emp'), emps, { value: (e) => e.emp_id, label: (e) => `${e.emp_id} · ${e.full_name} · ${e.position}`, placeholder: '— เลือกพนักงาน —' });
    } catch (err) { showError(error, err); }
    assignDialog.showModal();
  }
  if (assignDialog) {
    setupDialog(assignDialog);
    document.getElementById('assign-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const error = document.getElementById('assign-error');
      const body = { emp_id: document.getElementById('m-emp').value, role: document.getElementById('m-role').value.trim(),
        allocation_pct: Number(document.getElementById('m-alloc').value) };
      const date = document.getElementById('m-date').value;
      if (date) body.assigned_date = date;
      if (!body.emp_id || !body.role || !(body.allocation_pct >= 1 && body.allocation_pct <= 100)) {
        showError(error, new Error('เลือกพนักงาน กรอกบทบาท และสัดส่วน 1-100%'));
        return;
      }
      busy(e.submitter, async () => {
        try {
          const r = await api(`/projects/${encodeURIComponent(assignProject.project_id)}/members`, { method: 'POST', body });
          assignDialog.close();
          toast(`มอบหมาย ${r.emp_id} เข้า ${r.project_id} แล้ว (สัดส่วนงานที่เปิดอยู่รวม ${r.employee_open_allocation_pct}%)`);
          await loadList();
          await loadDetail(assignProject.project_id);
        } catch (err) { showError(error, err); }
      });
    });
  }

  filter.addEventListener('change', loadList);
  document.getElementById('proj-filter').addEventListener('submit', (e) => { e.preventDefault(); loadList(); });
  loadList().then(() => { if (selected) loadDetail(selected); });
});
