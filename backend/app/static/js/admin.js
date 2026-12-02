/* ผู้ดูแลระบบ: /admin/users (+options, create, reset-password, roles, unlock, deactivate, activate), /admin/audit-logs, /admin/login-history */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDateTime, toast, table, btn, setupTabs, formDialog, busy, showError, setupDialog } = RE;
  // ไอคอน: ใช้ RE.icon ถ้ามี (api.js รุ่นปัจจุบัน) ไม่เช่นนั้นสร้าง <svg><use> เอง เพื่อไม่ให้หน้าพังถ้าเบราว์เซอร์ยังถือ api.js รุ่นเก่า
  const icon = typeof RE.icon === 'function' ? RE.icon : (name) => {
    const ns = document.querySelector('svg').namespaceURI;
    const svg = document.createElementNS(ns, 'svg'); svg.setAttribute('class', 'ico'); svg.setAttribute('aria-hidden', 'true');
    const use = document.createElementNS(ns, 'use'); use.setAttribute('href', `#i-${name}`); svg.append(use); return svg;
  };
  const isSuper = document.getElementById('admin-root').dataset.super === '1';
  // แจ้งข้อผิดพลาดค้างไว้บนหน้า (ไม่ใช่แค่ toast ที่หายเอง)
  const pageError = (err) => { showError(document.getElementById('ad-page-error'), err); if (err) toast(err.message || String(err)); };
  const PRIVILEGED = ['SUPER_ADMIN', 'SYSTEM_ADMIN'];
  let roles = [];
  const run = (button, task, msg, after) => busy(button, async () => { try { await task(); toast(msg); } catch (err) { toast(err.message); } }).then(after);
  const json = (v) => (v ? el('span', { class: 'json-cell', text: JSON.stringify(v) }) : '–');

  async function loadUsers() {
    const p = new URLSearchParams();
    const q = document.getElementById('ad-q').value.trim(); const r = document.getElementById('ad-role').value; const s = document.getElementById('ad-st').value;
    if (q) p.set('q', q); if (r) p.set('role', r); if (s) p.set('status', s);
    const d = await api(`/admin/users?${p}`);
    if (!roles.length) {
      roles = d.roles;
      roles.forEach((x) => document.getElementById('ad-role').append(el('option', { value: x.role_code, text: x.role_code })));
      document.getElementById('ad-roles').replaceChildren(table([{ label: 'Role', key: 'role_code' }, { label: 'ชื่อ', key: 'role_name_th' }, { label: 'English', key: 'role_name_en' },
        { label: 'สิทธิ์', num: true, key: 'permissions' }, { label: 'ผู้ใช้', num: true, key: 'users' }], roles));
    }
    document.getElementById('ad-users').replaceChildren(table([{ label: 'username', cls: 'mono', key: 'username' }, { label: 'ชื่อ', key: 'display_name' },
      { label: 'แผนก/ลูกค้า', render: (u) => u.dept_name || (u.customer_id ? 'บัญชีลูกค้า' : '–') }, { label: 'Role', render: (u) => u.roles.join(', ') },
      { label: 'เข้าใช้ล่าสุด', render: (u) => fmtDateTime(u.last_login_at) },
      { label: 'สถานะ', render: (u) => [el('span', { class: u.is_active ? 'pill pill-strong' : 'pill pill-muted', text: u.is_active ? 'ใช้งาน' : 'ปิดแล้ว' }),
        u.is_locked ? [' ', el('span', { class: 'pill pill-solid', text: `ล็อก (ผิด ${u.failed_login_count} ครั้ง)` })] : null] },
      { label: '', render: (u) => el('div', { class: 'row-actions' },
        can('admin_role:update') ? btn('Role', 'btn-secondary', () => rolesForm(u)) : null,
        can('admin_user:update') ? withIcon(btn('รีเซ็ตรหัสผ่าน', 'btn-secondary', () => openReset(u)), 'refresh') : null,
        can('admin_user:update') && (u.is_locked || u.failed_login_count) ? btn('ปลดล็อก', 'btn-primary', (e) => run(e.currentTarget, () => api(`/admin/users/${u.user_id}/unlock`, { method: 'POST' }), `ปลดล็อก ${u.username} แล้ว`, loadUsers)) : null,
        can('admin_user:update') && u.is_active ? btn('ปิดบัญชี', 'btn-ghost', (e) => { if (window.confirm(`ปิดบัญชี ${u.username}? (session ทั้งหมดจะถูกเพิกถอน)`)) run(e.currentTarget, () => api(`/admin/users/${u.user_id}/deactivate`, { method: 'POST' }), `ปิดบัญชี ${u.username} แล้ว`, loadUsers); }) : null,
        can('admin_user:update') && !u.is_active ? btn('เปิดบัญชี', 'btn-secondary', (e) => run(e.currentTarget, () => api(`/admin/users/${u.user_id}/activate`, { method: 'POST' }), `เปิดบัญชี ${u.username} แล้ว`, loadUsers)) : null) }],
    d.users));
  }

  const withIcon = (b, name) => { b.prepend(icon(name)); return b; };

  // ---------- รหัสผ่าน: เกณฑ์เดียวกับ Backend (admin.password_problem) ----------
  const pwRules = (pw, username) => [
    [pw.length >= 8 && pw.length <= 128, 'ยาว 8-128 ตัวอักษร'],
    [/[A-Za-z฀-๿]/.test(pw) && /[0-9]/.test(pw), 'มีทั้งตัวอักษรและตัวเลข'],
    [pw === pw.trim(), 'ไม่ขึ้นต้น/ลงท้ายด้วยช่องว่าง'],
    [!username || !pw.toLowerCase().includes(username.toLowerCase()), 'ไม่มีชื่อผู้ใช้อยู่ในรหัสผ่าน'],
  ];
  function renderRules(listId, pw, username) {
    const rules = pwRules(pw, username);
    document.getElementById(listId).replaceChildren(...rules.map(([ok, text]) => el('li', { class: ok ? 'is-ok' : null }, icon(ok ? 'check' : 'x-circle'), text)));
    return rules.every(([ok]) => ok);
  }
  // สุ่มรหัสผ่าน 14 ตัวด้วย crypto.getRandomValues (ไม่ใช้ Math.random) ตัดตัวที่สับสนง่าย เช่น O/0 l/1
  function randomPassword() {
    const sets = ['ABCDEFGHJKLMNPQRSTUVWXYZ', 'abcdefghijkmnpqrstuvwxyz', '23456789', '#@%+=?!'];
    const all = sets.join('');
    const pick = (s) => s[crypto.getRandomValues(new Uint32Array(1))[0] % s.length];
    const chars = [...sets.map(pick), ...Array.from({ length: 10 }, () => pick(all))];
    for (let i = chars.length - 1; i > 0; i -= 1) { const j = crypto.getRandomValues(new Uint32Array(1))[0] % (i + 1); [chars[i], chars[j]] = [chars[j], chars[i]]; }
    return chars.join('');
  }
  // ปุ่มลูกตา + ปุ่มสุ่มรหัสผ่าน (ผูก event ที่นี่ ไม่มี inline handler)
  document.querySelectorAll('.pw-toggle[data-toggle-for]').forEach((t) => {
    const input = document.getElementById(t.dataset.toggleFor);
    t.addEventListener('mousedown', (e) => e.preventDefault());
    t.addEventListener('click', () => {
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      const label = show ? 'ซ่อนรหัสผ่าน' : 'แสดงรหัสผ่าน';
      t.setAttribute('aria-pressed', String(show)); t.setAttribute('aria-label', label); t.title = label;
      t.querySelector('use').setAttribute('href', show ? '#i-eye-off' : '#i-eye');
      input.focus();
    });
  });
  document.querySelectorAll('[data-generate-for]').forEach((b) => b.addEventListener('click', () => {
    const input = document.getElementById(b.dataset.generateFor);
    input.value = randomPassword();
    const t = document.querySelector(`.pw-toggle[data-toggle-for="${b.dataset.generateFor}"]`);
    if (input.type === 'password') t.click();            // แสดงรหัสที่สุ่มให้แอดมินเห็นและคัดลอกไปแจ้งเจ้าของบัญชี
    input.dispatchEvent(new Event('input', { bubbles: true }));
  }));
  const resetPwField = (id) => {
    const input = document.getElementById(id); input.value = ''; input.type = 'password';
    const t = document.querySelector(`.pw-toggle[data-toggle-for="${id}"]`);
    t.setAttribute('aria-pressed', 'false'); t.setAttribute('aria-label', 'แสดงรหัสผ่าน'); t.title = 'แสดงรหัสผ่าน'; t.querySelector('use').setAttribute('href', '#i-eye');
  };

  // ---------- สร้างบัญชีผู้ใช้ ----------
  const createDialog = document.getElementById('create-user-dialog');
  let options = null;
  const kind = () => document.querySelector('input[name="cu-kind"]:checked').value;
  function renderRoleChoices() {
    const box = document.getElementById('cu-roles');
    const customer = kind() === 'customer';
    const list = options.roles.filter((r) => (customer ? r.role_code === 'CUSTOMER' : r.role_code !== 'CUSTOMER'))
      .sort((x, y) => (y.role_code === 'EMPLOYEE') - (x.role_code === 'EMPLOYEE'));     // Role เริ่มต้น (EMPLOYEE) อยู่ต้นรายการ
    box.replaceChildren(...list.map((r) => {
      const locked = customer || (PRIVILEGED.includes(r.role_code) && !isSuper);
      const input = el('input', { type: 'checkbox', value: r.role_code, checked: customer || r.role_code === 'EMPLOYEE', disabled: locked });
      return el('label', { class: `role-opt${locked ? ' is-locked' : ''}`, title: `${r.role_code} · ${r.role_name_th}` }, input,
        el('span', { class: 'role-code', text: r.role_code }), el('span', { class: 'role-name', text: r.role_name_th }));
    }));
    document.getElementById('cu-roles-note').textContent = customer ? 'บัญชีลูกค้ามีได้เฉพาะ Role CUSTOMER'
      : (isSuper ? 'เลือกได้หลาย Role · บัญชีพนักงานกำหนด CUSTOMER ไม่ได้' : 'SUPER_ADMIN / SYSTEM_ADMIN ให้ได้เฉพาะ SUPER_ADMIN');
  }
  function syncKind() {
    if (!options) return;                                // ยังโหลดตัวเลือกไม่เสร็จ/โหลดไม่สำเร็จ
    const customer = kind() === 'customer';
    document.getElementById('cu-emp-field').hidden = customer;
    document.getElementById('cu-cust-field').hidden = !customer;
    renderRoleChoices();
    renderCreateRules();
  }
  const renderCreateRules = () => renderRules('cu-pw-rules', document.getElementById('cu-password').value, document.getElementById('cu-username').value.trim());
  if (createDialog) {
    setupDialog(createDialog);
    createDialog.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', () => resetPwField('cu-password')));
    createDialog.addEventListener('close', () => resetPwField('cu-password'));
    // เปิด dialog ทันทีที่กด (ไม่รอ API) แล้วค่อยโหลดตัวเลือก ถ้าโหลดไม่สำเร็จแสดงข้อความใน dialog + บนหน้า ไม่เงียบหาย
    async function openCreate() {
      const form = document.getElementById('create-user-form');
      const err = document.getElementById('cu-error');
      const submit = document.getElementById('cu-submit');
      form.reset(); resetPwField('cu-password'); showError(err, null); pageError(null);
      options = null; submit.disabled = true;
      const loading = (text) => [document.getElementById('cu-emp'), document.getElementById('cu-cust')].forEach((s) => s.replaceChildren(el('option', { value: '', text })));
      loading('กำลังโหลด…');
      document.getElementById('cu-roles').replaceChildren(el('p', { class: 'muted small', text: 'กำลังโหลด Role…' }));
      document.getElementById('cu-emp-field').hidden = false; document.getElementById('cu-cust-field').hidden = true;
      if (typeof createDialog.showModal !== 'function') throw new Error('เบราว์เซอร์นี้ไม่รองรับ <dialog> กรุณาใช้ Chrome, Edge หรือ Firefox รุ่นปัจจุบัน');
      if (!createDialog.open) createDialog.showModal();
      try {
        options = await api('/admin/users/options');
      } catch (x) {
        loading('— โหลดไม่สำเร็จ —');
        document.getElementById('cu-roles').replaceChildren(el('p', { class: 'muted small', text: 'โหลด Role ไม่สำเร็จ ปิดหน้าต่างแล้วลองกดใหม่อีกครั้ง' }));
        const msg = new Error(`โหลดรายชื่อพนักงาน/ลูกค้า/Role ไม่สำเร็จ${x.status ? ` (HTTP ${x.status})` : ''}: ${x.message}`);
        showError(err, msg); pageError(msg);
        return;
      }
      const emp = document.getElementById('cu-emp');
      emp.replaceChildren(el('option', { value: '', text: options.employees.length ? `— เลือกพนักงาน (${options.employees.length}) —` : '— พนักงานทุกคนมีบัญชีแล้ว —' }),
        ...options.employees.map((e) => el('option', { value: e.emp_id, text: `${e.emp_id} · ${e.full_name} · ${e.dept_name}` })));
      document.getElementById('cu-cust').replaceChildren(el('option', { value: '', text: '— เลือกลูกค้า —' }),
        ...options.customers.map((c) => el('option', { value: c.customer_id, text: `${c.customer_code} · ${c.company_name}${c.accounts ? ` (มี ${c.accounts} บัญชี)` : ''}` })));
      syncKind();
      submit.disabled = false;
    }
    // ผูกแบบ delegation ที่ document: ปุ่มถูกสร้างใหม่/แก้ลูก (เช่นไอคอน) ก็ยังทำงาน และคลิกโดน svg/span ในปุ่มก็นับ
    document.addEventListener('click', (e) => {
      if (!e.target.closest || !e.target.closest('#open-create-user')) return;
      e.preventDefault();
      openCreate().catch((x) => { showError(document.getElementById('cu-error'), x); pageError(x); });
    });
    document.querySelectorAll('input[name="cu-kind"]').forEach((r) => r.addEventListener('change', syncKind));
    // พนักงานที่เลือก -> เสนอ username เป็นรหัสพนักงานตัวเล็ก (ตามแบบบัญชีเดิม เช่น e004) ถ้ายังไม่ได้พิมพ์เอง
    document.getElementById('cu-emp').addEventListener('change', (e) => {
      const u = document.getElementById('cu-username');
      if (!u.value.trim() || /^e[0-9]{3,6}$/.test(u.value.trim())) u.value = e.target.value.toLowerCase();
      renderCreateRules();
    });
    document.getElementById('cu-username').addEventListener('input', (e) => { e.target.value = e.target.value.toLowerCase(); renderCreateRules(); });
    document.getElementById('cu-password').addEventListener('input', renderCreateRules);
    document.getElementById('create-user-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const err = document.getElementById('cu-error');
      const customer = kind() === 'customer';
      const body = { username: document.getElementById('cu-username').value.trim(), password: document.getElementById('cu-password').value,
        role_codes: [...document.querySelectorAll('#cu-roles input:checked')].map((i) => i.value) };
      if (customer) body.customer_id = Number(document.getElementById('cu-cust').value) || null;
      else body.emp_id = document.getElementById('cu-emp').value || null;
      const problems = [];
      if (customer ? !body.customer_id : !body.emp_id) problems.push(customer ? 'เลือกลูกค้า' : 'เลือกพนักงาน');
      if (!/^[a-z0-9][a-z0-9._-]{2,49}$/.test(body.username)) problems.push('ชื่อผู้ใช้ใช้ได้เฉพาะ a-z 0-9 . _ - ยาว 3-50 และขึ้นต้นด้วยตัวอักษรหรือตัวเลข');
      if (!renderCreateRules()) problems.push('รหัสผ่านยังไม่ผ่านเกณฑ์ (ดูรายการด้านล่างช่องรหัสผ่าน)');
      if (!body.role_codes.length) problems.push('เลือกอย่างน้อย 1 Role');
      if (problems.length) { showError(err, new Error(problems.join('\n'))); return; }
      busy(document.getElementById('cu-submit'), async () => {
        try {
          const u = await api('/admin/users', { method: 'POST', body });
          createDialog.close(); resetPwField('cu-password');
          toast(`สร้างบัญชี ${u.username} (${u.roles.join(', ')}) แล้ว`);
          loadUsers().catch((x) => toast(x.message));
        } catch (x) { showError(err, x); }
      });
    });
  }

  // ---------- รีเซ็ตรหัสผ่าน ----------
  const resetDialog = document.getElementById('reset-password-dialog');
  let resetTarget = null;
  function openReset(u) {
    resetTarget = u;
    resetPwField('rp-password'); showError(document.getElementById('rp-error'), null);
    document.getElementById('rp-target').textContent = `${u.username} · ${u.display_name || '–'}${u.is_locked ? ' · ถูกล็อกอยู่ (จะถูกปลดล็อก)' : ''}`;
    renderRules('rp-pw-rules', '', u.username);
    resetDialog.showModal();
    document.getElementById('rp-password').focus();
  }
  if (resetDialog) {
    setupDialog(resetDialog);
    // ไม่ทิ้งรหัสผ่านค้างไว้ในหน้า: ล้างทันทีเมื่อกดยกเลิก และเมื่อ dialog ปิดด้วยวิธีอื่น (Esc)
    resetDialog.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', () => resetPwField('rp-password')));
    resetDialog.addEventListener('close', () => resetPwField('rp-password'));
    document.getElementById('rp-password').addEventListener('input', (e) => renderRules('rp-pw-rules', e.target.value, resetTarget ? resetTarget.username : ''));
    document.getElementById('reset-password-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const err = document.getElementById('rp-error');
      const password = document.getElementById('rp-password').value;
      if (!renderRules('rp-pw-rules', password, resetTarget.username)) { showError(err, new Error('รหัสผ่านยังไม่ผ่านเกณฑ์')); return; }
      busy(document.getElementById('rp-submit'), async () => {
        try {
          await api(`/admin/users/${resetTarget.user_id}/reset-password`, { method: 'POST', body: { password } });
          resetDialog.close();
          toast(`ตั้งรหัสผ่านใหม่ให้ ${resetTarget.username} แล้ว (ปลดล็อกและเพิกถอน session เดิม)`);
          loadUsers().catch((x) => toast(x.message));
        } catch (x) { showError(err, x); }
      });
    });
  }

  function rolesForm(u) {
    const options = roles.filter((r) => (u.customer_id ? r.role_code === 'CUSTOMER' : r.role_code !== 'CUSTOMER'));
    formDialog({ title: `Role ของ ${u.username}`, sub: 'เฉพาะ SUPER_ADMIN ให้/ถอด SUPER_ADMIN และ SYSTEM_ADMIN ได้ · ต้องมีอย่างน้อย 1 Role', submitText: 'บันทึก Role',
      fields: options.map((r) => ({ name: r.role_code, label: `${r.role_code} · ${r.role_name_th}`, type: 'checkbox', value: u.roles.includes(r.role_code) })),
      onSubmit: async (v) => {
        const codes = Object.entries(v).filter(([, on]) => on).map(([k]) => k);
        if (!codes.length) throw new Error('ต้องเลือกอย่างน้อย 1 Role');
        await api(`/admin/users/${u.user_id}/roles`, { method: 'PUT', body: { role_codes: codes } }); toast('บันทึก Role แล้ว'); loadUsers();
      } });
  }

  async function loadAudit() {
    const p = new URLSearchParams();
    [['entity_table', 'au-table'], ['username', 'au-user'], ['date_from', 'au-from'], ['date_to', 'au-to']].forEach(([k, id]) => { const v = document.getElementById(id).value.trim(); if (v) p.set(k, v); });
    const d = await api(`/admin/audit-logs?${p}`);
    const sel = document.getElementById('au-table');
    if (sel.options.length === 1) d.tables.forEach((t) => sel.append(el('option', { value: t, text: t })));
    document.getElementById('ad-audit').replaceChildren(table([{ label: 'เวลา', render: (a) => fmtDateTime(a.created_at) }, { label: 'ผู้ใช้', key: 'username' },
      { label: 'การกระทำ', key: 'action' }, { label: 'ตาราง', key: 'entity_table' }, { label: 'รหัส', key: 'entity_id' }, { label: 'ก่อน', render: (a) => json(a.old_data) },
      { label: 'หลัง', render: (a) => json(a.new_data) }, { label: 'IP', key: 'ip_address' }], d.rows, { empty: 'ไม่พบรายการ' }));
  }

  async function loadLogins() {
    const p = new URLSearchParams();
    const u = document.getElementById('lg-user').value.trim(); const ok = document.getElementById('lg-ok').value;
    if (u) p.set('username', u); if (ok) p.set('success', ok);
    const d = await api(`/admin/login-history?${p}`);
    const note = document.getElementById('lg-note');
    note.hidden = !d.failed_last_24h; note.textContent = `เข้าสู่ระบบล้มเหลวใน 24 ชั่วโมงล่าสุด ${d.failed_last_24h} ครั้ง`;
    document.getElementById('ad-logins').replaceChildren(table([{ label: 'เวลา', render: (l) => fmtDateTime(l.logged_at) }, { label: 'username', key: 'username_tried' },
      { label: 'ผล', render: (l) => el('span', { class: l.success ? 'pill pill-strong' : 'pill pill-solid', text: l.success ? 'สำเร็จ' : 'ล้มเหลว' }) },
      { label: 'IP', key: 'ip_address' }, { label: 'User-Agent', render: (l) => el('span', { class: 'json-cell', text: l.user_agent || '–' }) }], d.rows));
  }

  setupTabs();
  const debounced = (fn) => { let t; return () => { clearTimeout(t); t = setTimeout(() => fn().catch((err) => toast(err.message)), 300); }; };
  if (can('admin_user:view')) {
    document.getElementById('ad-q').addEventListener('input', debounced(loadUsers));
    ['ad-role', 'ad-st'].forEach((id) => document.getElementById(id).addEventListener('change', () => loadUsers().catch((err) => toast(err.message))));
    loadUsers().catch((err) => toast(err.message));
  }
  if (can('audit:view')) {
    ['au-table', 'au-from', 'au-to'].forEach((id) => document.getElementById(id).addEventListener('change', () => loadAudit().catch((err) => toast(err.message))));
    document.getElementById('au-user').addEventListener('input', debounced(loadAudit));
    document.getElementById('lg-user').addEventListener('input', debounced(loadLogins));
    document.getElementById('lg-ok').addEventListener('change', () => loadLogins().catch((err) => toast(err.message)));
    loadAudit().catch((err) => toast(err.message));
    loadLogins().catch((err) => toast(err.message));
  }
});
