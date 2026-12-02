/* หน้าจัดการพนักงานและฐานเงินเดือน
   GET /employees · GET /departments · GET /positions · POST /employees · POST /employees/{emp_id}/salaries */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDate, fmtBaht, pill, avatar, personCell, EMPLOYEE_STATUS, EMPLOYMENT_TYPE, toast, showError, busy, debounce, fillSelect, nextCode, todayISO, setupDialog } = RE;
  const tbody = document.querySelector('#emp-table tbody');
  const count = document.getElementById('emp-count');
  const q = document.getElementById('f-q');
  const dept = document.getElementById('f-dept');
  const status = document.getElementById('f-status');
  let allIds = [];
  let departments = [];

  async function loadFilters() {
    departments = await api('/departments');
    for (const d of departments) dept.append(el('option', { value: d.dept_id, text: `${d.dept_name} (${d.active_employees})` }));
  }

  async function loadList() {
    const params = new URLSearchParams();
    if (q.value.trim()) params.set('q', q.value.trim());
    if (dept.value) params.set('dept_id', dept.value);
    if (status.value) params.set('status', status.value);
    tbody.replaceChildren(el('tr', {}, el('td', { colspan: '7', class: 'muted', text: 'กำลังโหลด…' })));
    try {
      const rows = await api(`/employees${params.toString() ? `?${params}` : ''}`);
      if (!params.toString()) allIds = rows.map((r) => r.emp_id);
      count.textContent = `${rows.length} คน${params.toString() ? ' (ตามตัวกรอง)' : ''}`;
      if (rows.length === 0) {
        tbody.replaceChildren(el('tr', {}, el('td', { colspan: '7', class: 'muted', text: 'ไม่พบพนักงานตามเงื่อนไข' })));
        return;
      }
      tbody.replaceChildren(...rows.map((r) => el('tr', {},
        el('td', { class: 'mono', text: r.emp_id }),
        el('td', {}, el('button', { class: 'person-link', type: 'button', title: 'ดูรายละเอียดพนักงาน', onclick: () => openDetail(r.emp_id) }, personCell(r))),
        el('td', { text: r.position }),
        el('td', { text: r.department }),
        el('td', { text: fmtDate(r.hire_date) }),
        el('td', {}, pill(EMPLOYEE_STATUS, r.status)),
        el('td', { class: 'col-actions' }, el('div', { class: 'row-actions' },
          el('button', { class: 'btn btn-ghost btn-sm', type: 'button', text: 'รายละเอียด', onclick: () => openDetail(r.emp_id) }),
          can('salary:view') ? el('a', { class: 'btn btn-ghost btn-sm', href: `/app/summary?emp_id=${encodeURIComponent(r.emp_id)}`, text: 'ดูสรุป' }) : null,
          can('salary:create') ? el('button', { class: 'btn btn-secondary btn-sm', type: 'button', text: 'ปรับเงินเดือน', onclick: () => openSalary(r) }) : null)))));
    } catch (err) {
      count.textContent = 'โหลดไม่สำเร็จ';
      tbody.replaceChildren(el('tr', {}, el('td', { colspan: '7', text: err.message })));
    }
  }

  // ---------------- เพิ่มพนักงาน ----------------
  const addDialog = document.getElementById('add-employee-dialog');
  if (addDialog) {
    setupDialog(addDialog);
    const addForm = document.getElementById('add-employee-form');
    const addError = document.getElementById('add-employee-error');
    const position = document.getElementById('a-position');
    const addDept = document.getElementById('a-dept');
    document.getElementById('open-add-employee').addEventListener('click', async () => {
      showError(addError, null);
      addForm.reset();
      try {
        if (!allIds.length) allIds = (await api('/employees')).map((r) => r.emp_id);
        const positions = await api('/positions');
        fillSelect(position, positions, { value: (p) => p.position_name, label: (p) => p.position_name, placeholder: '— เลือกตำแหน่ง —' });
        fillSelect(addDept, departments, { value: (d) => d.dept_id, label: (d) => d.dept_name, placeholder: '— เลือกแผนก —' });
      } catch (err) { showError(addError, err); }
      document.getElementById('a-emp-id').value = nextCode(allIds, 'E');
      document.getElementById('a-hire').value = todayISO();
      renderPreview();
      addDialog.showModal();
    });

    // Live Preview: อัปเดตการ์ดตัวอย่างและรายการตรวจความครบถ้วนทุกครั้งที่พิมพ์/เลือก (ยังไม่ส่งข้อมูลไป server)
    const optText = (sel) => (sel.value && sel.selectedOptions[0] ? sel.selectedOptions[0].textContent : '');
    function renderPreview() {
      const v = (id) => document.getElementById(id).value.trim();
      const id = v('a-emp-id').toUpperCase();
      const name = v('a-name');
      const email = v('a-email');
      const initial = (name.replace(/^[เแโใไ]/, '').charAt(0) || 'E').toUpperCase();
      document.getElementById('ep-badge').textContent = initial;
      document.getElementById('ep-id').textContent = id || 'E—';
      const nameBox = document.getElementById('ep-name');
      nameBox.textContent = name || 'ชื่อ-นามสกุล';
      nameBox.classList.toggle('is-placeholder', !name);
      document.getElementById('ep-tags').replaceChildren(el('span', { class: 'pill pill-strong', text: EMPLOYMENT_TYPE[v('a-type')] || v('a-type') }),
        optText(addDept) ? el('span', { class: 'pill', text: optText(addDept) }) : null);
      document.getElementById('ep-list').replaceChildren(...[
        ['ตำแหน่ง', optText(position) || '–'], ['แผนก', optText(addDept) || '–'], ['วันเริ่มงาน', v('a-hire') ? fmtDate(v('a-hire')) : '–'],
        ['อีเมล', email || '–'], ['เบอร์โทร', v('a-phone') || '–'],
      ].map(([k, val]) => el('li', {}, el('span', { class: 'muted', text: k }), el('span', { text: val }))));
      const idOk = /^E[0-9]{3,6}$/.test(id);
      const checks = [
        [idOk && !allIds.includes(id), idOk && allIds.includes(id) ? `รหัส ${id} ซ้ำกับพนักงานที่มีอยู่` : 'รหัสพนักงานรูปแบบ E001 และไม่ซ้ำ'],
        [Boolean(name), 'กรอกชื่อ-นามสกุล'], [Boolean(position.value), 'เลือกตำแหน่ง'], [Boolean(addDept.value), 'เลือกแผนก'],
        [Boolean(v('a-hire')), 'ระบุวันเริ่มงาน'], [!email || /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email), 'อีเมลรูปแบบถูกต้อง (ถ้ากรอก)'],
      ];
      document.getElementById('ep-check').replaceChildren(...checks.map(([ok, text]) => el('li', { class: ok ? 'is-ok' : null }, RE.icon(ok ? 'check' : 'x-circle'), text)));
    }
    addForm.addEventListener('input', renderPreview);
    addForm.addEventListener('change', renderPreview);
    addForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const v = (id) => document.getElementById(id).value.trim();
      const body = { emp_id: v('a-emp-id').toUpperCase(), full_name: v('a-name'), position: position.value, dept_id: Number(addDept.value),
        hire_date: v('a-hire'), employment_type: v('a-type') };
      if (v('a-email')) body.email = v('a-email');
      if (v('a-phone')) body.phone = v('a-phone');
      const missing = [];
      if (!/^E[0-9]{3,6}$/.test(body.emp_id)) missing.push('รหัสพนักงานต้องอยู่ในรูปแบบ E001');
      if (!body.full_name) missing.push('กรอกชื่อ-นามสกุล');
      if (!body.position) missing.push('เลือกตำแหน่ง');
      if (!body.dept_id) missing.push('เลือกแผนก');
      if (!body.hire_date) missing.push('ระบุวันเริ่มงาน');
      if (missing.length) { showError(addError, new Error(missing.join('\n'))); return; }
      busy(e.submitter, async () => {
        try {
          const created = await api('/employees', { method: 'POST', body });
          addDialog.close();
          toast(`เพิ่มพนักงาน ${created.emp_id} ${created.full_name} แล้ว`);
          allIds.push(created.emp_id);
          await loadList();
        } catch (err) { showError(addError, err); }
      });
    });
  }

  // ---------------- รายละเอียดพนักงาน + อัปโหลดรูปโปรไฟล์ ----------------
  const detailDialog = document.getElementById('detail-dialog');
  const photoForm = document.getElementById('photo-form');
  const PHOTO_MAX = 2 * 1024 * 1024;
  const PHOTO_TYPES = { 'image/jpeg': ['.jpg', '.jpeg'], 'image/png': ['.png'], 'image/webp': ['.webp'] };
  let detailEmp = null;
  let previewUrl = null;
  setupDialog(detailDialog);

  function clearPreview() {
    if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
  }

  function renderDetail(emp) {
    detailEmp = emp;
    document.getElementById('detail-avatar').replaceChildren(avatar(emp, 'lg'));
    document.getElementById('detail-id').textContent = emp.emp_id;
    document.getElementById('detail-title').textContent = emp.full_name;
    document.getElementById('detail-tags').replaceChildren(el('span', { class: 'pill', text: emp.position }), el('span', { class: 'pill', text: emp.department }),
      pill(EMPLOYEE_STATUS, emp.status));
    document.getElementById('detail-info').replaceChildren(...[
      ['วันเริ่มงาน', fmtDate(emp.hire_date)], ['ประเภทการจ้าง', EMPLOYMENT_TYPE[emp.employment_type] || emp.employment_type],
      ['หัวหน้างาน', emp.supervisor_emp_id || '–'], ['อีเมล', emp.email || '–'], ['เบอร์โทร', emp.phone || '–'],
      ['ไฟล์รูปโปรไฟล์', emp.profile_image_url ? emp.profile_image_path : 'ไม่มีรูป (แสดงรูปสำรอง)'],
    ].map(([k, v]) => el('div', {}, el('dt', { text: k }), el('dd', { text: v }))));
    const link = document.getElementById('detail-summary-link');
    if (link) link.href = `/app/summary?emp_id=${encodeURIComponent(emp.emp_id)}`;
  }

  async function openDetail(empId) {
    if (photoForm) { photoForm.reset(); document.getElementById('photo-submit').disabled = true; showError(document.getElementById('photo-error'), null); }
    clearPreview();
    try {
      renderDetail(await api(`/employees/${encodeURIComponent(empId)}`));
      detailDialog.showModal();
    } catch (err) { toast(err.message); }
  }
  detailDialog.addEventListener('close', clearPreview);

  function checkPhoto(file) {
    if (!file) return 'เลือกไฟล์รูปก่อน';
    const name = file.name.toLowerCase();
    const exts = PHOTO_TYPES[file.type];
    if (!exts || !exts.some((x) => name.endsWith(x))) return 'รองรับเฉพาะไฟล์ .jpg .png .webp';
    if (file.size > PHOTO_MAX) return `ไฟล์ใหญ่ ${(file.size / 1024 / 1024).toFixed(2)} MB เกินกำหนด 2 MB`;
    if (file.size === 0) return 'ไฟล์ว่าง';
    return null;
  }

  if (photoForm) {
    const input = document.getElementById('photo-file');
    const submit = document.getElementById('photo-submit');
    const error = document.getElementById('photo-error');
    input.addEventListener('change', () => {
      const file = input.files[0];
      const problem = checkPhoto(file);
      showError(error, problem ? new Error(problem) : null);
      submit.disabled = Boolean(problem);
      clearPreview();
      if (!problem) {
        previewUrl = URL.createObjectURL(file);     // ตัวอย่างก่อนบันทึก (ยังไม่ส่งขึ้น server)
        const img = avatar({ full_name: detailEmp.full_name, profile_image_url: previewUrl }, 'lg');
        img.classList.add('is-preview');
        document.getElementById('detail-avatar').replaceChildren(img);
      } else {
        document.getElementById('detail-avatar').replaceChildren(avatar(detailEmp, 'lg'));
      }
    });
    photoForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const file = input.files[0];
      const problem = checkPhoto(file);
      if (problem) { showError(error, new Error(problem)); return; }
      busy(submit, async () => {
        try {
          const emp = await api(`/employees/${encodeURIComponent(detailEmp.emp_id)}/profile-image?filename=${encodeURIComponent(file.name)}`,
            { method: 'PUT', file });
          clearPreview();
          photoForm.reset();
          renderDetail(emp);
          toast(`อัปเดตรูปโปรไฟล์ ${emp.emp_id} แล้ว`);
          await loadList();
        } catch (err) { showError(error, err); }
      }).then(() => { submit.disabled = !input.files[0]; });
    });
  }

  // ---------------- ปรับเงินเดือน ----------------
  const salaryDialog = document.getElementById('salary-dialog');
  let salaryTarget = null;
  async function openSalary(emp) {
    if (!salaryDialog) return;
    salaryTarget = emp;
    const form = document.getElementById('salary-form');
    form.reset();
    showError(document.getElementById('salary-error'), null);
    document.getElementById('salary-target').textContent = `${emp.emp_id} · ${emp.full_name} · ${emp.position}`;
    document.getElementById('s-date').value = todayISO();
    const current = document.getElementById('salary-current');
    current.hidden = true;
    if (can('salary:view')) {
      try {
        const s = await api(`/employees/${encodeURIComponent(emp.emp_id)}/summary`);
        current.textContent = s.base_salary === null ? 'ยังไม่มีฐานเงินเดือนที่มีผล' : `ฐานเงินเดือนปัจจุบัน: ${fmtBaht(s.base_salary)}`;
        current.hidden = false;
      } catch { /* แสดงฟอร์มต่อได้แม้ดึงเงินเดือนปัจจุบันไม่ได้ */ }
    }
    salaryDialog.showModal();
  }
  if (salaryDialog) {
    setupDialog(salaryDialog);
    document.getElementById('salary-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const error = document.getElementById('salary-error');
      const amount = document.getElementById('s-amount').value.trim();
      const date = document.getElementById('s-date').value;
      if (!amount || Number(amount) <= 0 || !date) { showError(error, new Error('กรอกฐานเงินเดือนที่มากกว่า 0 และวันที่มีผล')); return; }
      const body = { base_salary: amount, effective_date: date };      // ส่งเป็นข้อความเพื่อให้ Backend คำนวณด้วย Decimal
      const reason = document.getElementById('s-reason').value.trim();
      if (reason) body.reason = reason;
      busy(e.submitter, async () => {
        try {
          const row = await api(`/employees/${encodeURIComponent(salaryTarget.emp_id)}/salaries`, { method: 'POST', body });
          salaryDialog.close();
          toast(`บันทึกเงินเดือน ${salaryTarget.emp_id}: ${fmtBaht(row.base_salary)} มีผล ${fmtDate(row.effective_date)}`);
        } catch (err) { showError(error, err); }
      });
    });
  }

  const reload = debounce(loadList, 300);
  q.addEventListener('input', reload);
  dept.addEventListener('change', loadList);
  status.addEventListener('change', loadList);
  document.getElementById('emp-filter').addEventListener('submit', (e) => { e.preventDefault(); loadList(); });
  loadFilters().catch(() => {}).finally(loadList);
  // ลิงก์ตรงไปหน้ารายละเอียด: /app/employees?emp_id=E023
  const initial = new URLSearchParams(window.location.search).get('emp_id');
  if (initial && /^E[0-9]{3,6}$/.test(initial.toUpperCase())) openDetail(initial.toUpperCase());
});
