/* งานในโครงการ: GET /work/projects, /projects/{id}/work, /projects/{id}/timesheets
   POST /projects/{id}/tasks|milestones, PATCH /tasks/{id}, /milestones/{id}, DELETE /tasks/{id}, POST/PATCH/DELETE /timesheets */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, fmtDate, fmtNumber, pill, busy, showError, toast, setupDialog, fillSelect, todayISO, PROJECT_STATUS } = RE;
  const STATUS = [['TODO', 'ต้องทำ'], ['IN_PROGRESS', 'กำลังทำ'], ['REVIEW', 'รอตรวจ'], ['DONE', 'เสร็จ']];
  const STATUS_TH = Object.fromEntries(STATUS);
  const PRIORITY_TH = { LOW: 'ต่ำ', MEDIUM: 'ปานกลาง', HIGH: 'สูง', URGENT: 'ด่วน' };
  const MS_STATUS = { PENDING: ['รอดำเนินการ', 'pill pill-dotted'], DONE: ['เสร็จแล้ว', 'pill pill-strong'], LATE: ['ล่าช้า', 'pill pill-solid'] };
  const SVG = 'http://www.w3.org/2000/svg';
  const projectSel = document.getElementById('pw-project');
  const body = document.getElementById('pw-body');
  const taskDialog = document.getElementById('task-dialog');
  const msDialog = document.getElementById('ms-dialog');
  const tsDialog = document.getElementById('ts-dialog');
  [taskDialog, msDialog, tsDialog].forEach(setupDialog);
  let work = null;
  let editingTask = null;
  let editingEntry = null;
  const me = document.body.dataset.emp;

  const canMoveTask = (t) => work.is_open && (work.can.manage_tasks || (work.can.update_task && t.assignee_emp_id === me));

  // ---------- โหลดข้อมูล ----------
  async function load(pid) {
    history.replaceState(null, '', `?project=${encodeURIComponent(pid)}`);
    try {
      work = await api(`/projects/${encodeURIComponent(pid)}/work`);
    } catch (err) { toast(err.message); body.hidden = true; return; }
    body.hidden = false;
    document.getElementById('pw-closed').hidden = work.is_open;
    document.getElementById('pw-caption').replaceChildren(`${work.project_id} · ${work.project_name} · `, pill(PROJECT_STATUS, work.status));
    const done = work.tasks.filter((t) => t.status === 'DONE').length;
    const overdue = work.tasks.filter((t) => t.is_overdue).length;
    const stat = (label, value) => el('div', { class: 'stat' }, el('span', { class: 'stat-label', text: label }), el('span', { class: 'stat-value', text: value }));
    document.getElementById('pw-stats').replaceChildren(stat('งานทั้งหมด', fmtNumber(work.tasks.length)), stat('เสร็จแล้ว', fmtNumber(done)),
      stat('เกินกำหนด', fmtNumber(overdue)), stat('Milestones', fmtNumber(work.milestones.length)), stat('ชั่วโมงรวม', fmtNumber(Number(work.total_hours))));
    const actions = document.getElementById('pw-actions');
    actions.replaceChildren(
      work.is_open && work.can.create_task ? el('button', { class: 'btn btn-primary', type: 'button', text: 'เพิ่มงาน', onclick: () => openTask(null) }) : null,
      work.is_open && work.can.manage_milestones ? el('button', { class: 'btn btn-secondary', type: 'button', text: 'เพิ่ม Milestone', onclick: openMilestone }) : null,
      work.is_open && work.can.log_time ? el('button', { class: 'btn btn-secondary', type: 'button', text: 'บันทึกชั่วโมง', onclick: () => openEntry(null) }) : null);
    renderBoard(); renderGantt(); renderMilestones(); setupTimesheetFilter(); loadTimesheets();
  }

  // ---------- Kanban ----------
  function taskCard(t) {
    const card = el('article', { class: `board-card${t.is_overdue ? ' is-overdue' : ''}${t.status === 'DONE' ? ' is-done' : ''}`,
      draggable: canMoveTask(t) ? 'true' : null, dataset: { id: String(t.task_id) } },
      el('span', { class: 'card-title', text: t.title }),
      el('span', { class: 'board-meta' }, el('span', { text: t.assignee_name || 'ยังไม่มอบหมาย' }), el('span', { text: `· ${PRIORITY_TH[t.priority]}` }),
        t.due_date ? el('span', { text: `· ส่ง ${fmtDate(t.due_date)}${t.is_overdue ? ' (เกินกำหนด)' : ''}` }) : null),
      el('span', { class: 'board-meta' }, el('span', { text: `${t.progress_pct}%` }), Number(t.logged_hours) ? el('span', { text: `· ${fmtNumber(Number(t.logged_hours))} ชม.` }) : null,
        t.milestone_name ? el('span', { text: `· ${t.milestone_name}` }) : null));
    if (canMoveTask(t)) {
      const sel = el('select', { 'aria-label': `สถานะงาน ${t.title}` }, STATUS.map(([v, l]) => el('option', { value: v, text: l, selected: v === t.status })));
      sel.addEventListener('change', () => moveTask(t, sel.value));
      card.append(sel);
      card.addEventListener('dragstart', (e) => { e.dataTransfer.setData('text/plain', String(t.task_id)); });
    }
    if (work.is_open && work.can.manage_tasks) card.append(el('button', { class: 'btn btn-ghost btn-sm', type: 'button', text: 'แก้ไข', onclick: () => openTask(t) }));
    return card;
  }

  function renderBoard() {
    const board = document.getElementById('pw-board');
    board.replaceChildren(...STATUS.map(([status, label]) => {
      const items = work.tasks.filter((t) => t.status === status);
      const col = el('section', { class: 'board-col', 'aria-label': label }, el('h3', {}, el('span', { text: label }), el('small', { text: String(items.length) })),
        ...items.map(taskCard));
      col.addEventListener('dragover', (e) => { e.preventDefault(); col.classList.add('is-drop'); });
      col.addEventListener('dragleave', () => col.classList.remove('is-drop'));
      col.addEventListener('drop', (e) => {
        e.preventDefault(); col.classList.remove('is-drop');
        const t = work.tasks.find((x) => String(x.task_id) === e.dataTransfer.getData('text/plain'));
        if (t && t.status !== status) moveTask(t, status);
      });
      return col;
    }));
  }

  async function moveTask(t, status) {
    try {
      await api(`/tasks/${t.task_id}`, { method: 'PATCH', body: { status } });
      toast(`ย้าย "${t.title}" ไป ${STATUS_TH[status]}`);
    } catch (err) { toast(err.message); }
    load(work.project_id);
  }

  // ---------- Gantt (SVG) ----------
  function renderGantt() {
    const wrap = document.getElementById('pw-gantt');
    const rows = work.tasks.filter((t) => t.start_date || t.due_date);
    const dates = [...rows.flatMap((t) => [t.start_date, t.due_date]), ...work.milestones.map((m) => m.due_date), work.today].filter(Boolean).sort();
    if (!rows.length && !work.milestones.length) { wrap.replaceChildren(el('p', { class: 'muted', text: 'ยังไม่มีงานที่กำหนดวันที่' })); return; }
    const day = (iso) => Date.parse(`${iso}T00:00:00Z`) / 86400000;
    const min = day(dates[0]) - 3; const max = day(dates[dates.length - 1]) + 7;
    const LABEL = 220; const W = Math.max(720, Math.min(2400, (max - min) * 10)); const ROW = 26; const TOP = 30;
    const items = [...work.milestones.map((m) => ({ kind: 'm', m })), ...rows.map((t) => ({ kind: 't', t }))];
    const H = TOP + items.length * ROW + 10;
    const x = (iso) => LABEL + ((day(iso) - min) / (max - min)) * W;
    const svg = document.createElementNS(SVG, 'svg');
    const add = (tag, attrs, text) => { const n = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); if (text) n.textContent = text; svg.append(n); return n; };
    svg.setAttribute('class', 'gantt'); svg.setAttribute('width', LABEL + W + 10); svg.setAttribute('height', H);
    svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', `Gantt chart ของ ${work.project_name}`);
    for (let d = Math.ceil(min); d <= max; d += 1) {                       // เส้นต้นเดือน
      const iso = new Date(d * 86400000).toISOString().slice(0, 10);
      if (iso.endsWith('-01')) { add('line', { class: 'g-grid', x1: x(iso), x2: x(iso), y1: 18, y2: H }); add('text', { class: 'g-axis', x: x(iso) + 3, y: 14 }, iso.slice(0, 7)); }
    }
    items.forEach((it, i) => {
      const y = TOP + i * ROW;
      if (it.kind === 'm') {
        const cx = x(it.m.due_date);
        add('text', { class: 'g-label', x: 6, y: y + 16 }, `◆ ${it.m.milestone_name}`.slice(0, 34));
        add('polygon', { class: 'g-milestone', points: `${cx},${y + 4} ${cx + 8},${y + 12} ${cx},${y + 20} ${cx - 8},${y + 12}` });
        return;
      }
      const t = it.t; const s = t.start_date || t.due_date; const e = t.due_date || t.start_date;
      const x1 = x(s); const w = Math.max(6, x(e) + (W / (max - min)) - x1);
      add('text', { class: 'g-label', x: 6, y: y + 16 }, t.title.slice(0, 32));
      add('rect', { class: t.status === 'DONE' ? 'g-bar-done' : t.is_overdue ? 'g-bar-late' : 'g-bar', x: x1, y: y + 5, width: w, height: 14, rx: 3 });
      if (t.status !== 'DONE' && t.progress_pct) add('rect', { class: 'g-progress', x: x1, y: y + 5, width: (w * t.progress_pct) / 100, height: 14, rx: 3 });
      const tip = document.createElementNS(SVG, 'title'); tip.textContent = `${t.title}: ${s} ถึง ${e} · ${STATUS_TH[t.status]} ${t.progress_pct}%`; svg.lastChild.append(tip);
    });
    add('line', { class: 'g-today', x1: x(work.today), x2: x(work.today), y1: 18, y2: H });
    wrap.replaceChildren(svg);
  }

  // ---------- Milestones ----------
  function renderMilestones() {
    const tbody = document.querySelector('#pw-milestones tbody');
    tbody.replaceChildren(...(work.milestones.length ? work.milestones.map((m) => {
      const actions = el('div', { class: 'row-actions' });
      if (work.is_open && work.can.manage_milestones && m.status !== 'DONE') {
        actions.append(el('button', { class: 'btn btn-primary btn-sm', type: 'button', text: 'ทำเครื่องหมายเสร็จ', onclick: (e) => busy(e.currentTarget, async () => {
          try { await api(`/milestones/${m.milestone_id}`, { method: 'PATCH', body: { status: 'DONE' } }); toast('บันทึก Milestone เสร็จแล้ว'); } catch (err) { toast(err.message); }
        }).then(() => load(work.project_id)) }));
      }
      return el('tr', {}, el('td', { text: m.milestone_name }), el('td', { text: fmtDate(m.due_date) }), el('td', { text: fmtDate(m.completed_date) }),
        el('td', { text: `${m.tasks_done}/${m.tasks}` }), el('td', {}, pill(MS_STATUS, m.status)), el('td', { class: 'col-actions' }, actions));
    }) : [el('tr', {}, el('td', { colspan: '6', class: 'muted', text: 'ยังไม่มี Milestone' }))]));
  }

  function openMilestone() {
    document.getElementById('ms-form').reset(); showError(document.getElementById('ms-error'), null); msDialog.showModal();
  }
  document.getElementById('ms-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const err = document.getElementById('ms-error');
    const b = { milestone_name: document.getElementById('m-name').value.trim(), due_date: document.getElementById('m-due').value };
    if (!b.milestone_name || !b.due_date) { showError(err, new Error('กรอกชื่อและวันที่กำหนดเสร็จ')); return; }
    busy(e.submitter, async () => {
      try { await api(`/projects/${work.project_id}/milestones`, { method: 'POST', body: b }); msDialog.close(); toast('เพิ่ม Milestone แล้ว'); load(work.project_id); } catch (x) { showError(err, x); }
    });
  });

  // ---------- Task form ----------
  function openTask(t) {
    editingTask = t;
    const v = (id) => document.getElementById(id);
    showError(v('task-error'), null);
    fillSelect(v('t-assignee'), work.members.filter((m) => !m.end_date), { value: (m) => m.emp_id, label: (m) => `${m.emp_id} · ${m.full_name} (${m.role})`, placeholder: '— ยังไม่มอบหมาย —' });
    fillSelect(v('t-milestone'), work.milestones, { value: (m) => m.milestone_id, label: (m) => m.milestone_name, placeholder: '— ไม่ระบุ —' });
    v('task-title').textContent = t ? `แก้ไขงาน #${t.task_id}` : 'เพิ่มงาน';
    v('t-title').value = t ? t.title : ''; v('t-desc').value = t ? t.description || '' : '';
    v('t-assignee').value = t ? t.assignee_emp_id || '' : ''; v('t-milestone').value = t && t.milestone_id ? String(t.milestone_id) : '';
    v('t-priority').value = t ? t.priority : 'MEDIUM'; v('t-status').value = t ? t.status : 'TODO';
    v('t-start').value = t ? t.start_date || '' : todayISO(); v('t-due').value = t ? t.due_date || '' : '';
    v('t-progress').value = t ? t.progress_pct : 0; v('t-progress').disabled = !t;
    v('task-delete').hidden = !(t && work.can.delete_task);
    taskDialog.showModal();
  }
  document.getElementById('task-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const v = (id) => document.getElementById(id).value;
    const err = document.getElementById('task-error');
    const b = { title: v('t-title').trim(), description: v('t-desc').trim() || null, assignee_emp_id: v('t-assignee') || null,
      milestone_id: v('t-milestone') ? Number(v('t-milestone')) : null, priority: v('t-priority'), status: v('t-status'),
      start_date: v('t-start') || null, due_date: v('t-due') || null };
    if (!b.title) { showError(err, new Error('กรอกชื่องาน')); return; }
    if (b.start_date && b.due_date && b.due_date < b.start_date) { showError(err, new Error('กำหนดส่งต้องไม่ก่อนวันเริ่ม')); return; }
    if (editingTask) b.progress_pct = Number(v('t-progress'));
    busy(e.submitter, async () => {
      try {
        await api(editingTask ? `/tasks/${editingTask.task_id}` : `/projects/${work.project_id}/tasks`, { method: editingTask ? 'PATCH' : 'POST', body: b });
        taskDialog.close(); toast(editingTask ? 'บันทึกงานแล้ว' : 'เพิ่มงานแล้ว'); load(work.project_id);
      } catch (x) { showError(err, x); }
    });
  });
  document.getElementById('task-delete').addEventListener('click', (e) => {
    if (!editingTask || !window.confirm(`ลบงาน "${editingTask.title}"?`)) return;
    busy(e.currentTarget, async () => {
      try { await api(`/tasks/${editingTask.task_id}`, { method: 'DELETE' }); taskDialog.close(); toast('ลบงานแล้ว'); load(work.project_id); } catch (x) { showError(document.getElementById('task-error'), x); }
    });
  });

  // ---------- Timesheets ----------
  function setupTimesheetFilter() {
    const sel = document.getElementById('ts-emp');
    if (work.can.view_all_timesheets) {
      const seen = new Map(work.members.map((m) => [m.emp_id, m.full_name]));
      fillSelect(sel, [...seen], { value: ([id]) => id, label: ([id, n]) => `${id} · ${n}`, placeholder: 'ทุกคน' });
      sel.disabled = false;
    } else {
      fillSelect(sel, [[me, 'ของฉัน']], { value: ([id]) => id, label: ([, n]) => n }); sel.disabled = true;
    }
  }

  async function loadTimesheets() {
    const params = new URLSearchParams();
    const emp = document.getElementById('ts-emp').value; const f = document.getElementById('ts-from').value; const t = document.getElementById('ts-to').value;
    if (emp) params.set('emp_id', emp); if (f) params.set('date_from', f); if (t) params.set('date_to', t);
    const tbody = document.querySelector('#pw-timesheets tbody');
    try {
      const rows = await api(`/projects/${work.project_id}/timesheets?${params}`);
      document.getElementById('ts-total').textContent = fmtNumber(rows.reduce((s, r) => s + Number(r.hours), 0));
      tbody.replaceChildren(...(rows.length ? rows.map((r) => el('tr', {}, el('td', { text: fmtDate(r.work_date) }), el('td', { text: `${r.emp_id} · ${r.full_name}` }),
        el('td', { text: r.task_title || '–' }), el('td', { class: 'num hours-cell', text: fmtNumber(Number(r.hours)) }), el('td', { text: r.description || '' }),
        el('td', { class: 'col-actions' }, r.can_edit && work.is_open ? el('div', { class: 'row-actions' },
          el('button', { class: 'btn btn-secondary btn-sm', type: 'button', text: 'แก้ไข', onclick: () => openEntry(r) }),
          el('button', { class: 'btn btn-ghost btn-sm', type: 'button', text: 'ลบ', onclick: (e) => deleteEntry(e.currentTarget, r) })) : null)))
        : [el('tr', {}, el('td', { colspan: '6', class: 'muted', text: 'ยังไม่มีการบันทึกชั่วโมง' }))]));
    } catch (err) { tbody.replaceChildren(el('tr', {}, el('td', { colspan: '6', text: err.message }))); }
  }
  ['ts-emp', 'ts-from', 'ts-to'].forEach((id) => document.getElementById(id).addEventListener('change', loadTimesheets));

  function openEntry(r) {
    editingEntry = r;
    showError(document.getElementById('ts-error'), null);
    fillSelect(document.getElementById('s-task'), work.tasks, { value: (t) => t.task_id, label: (t) => t.title, placeholder: '— ไม่ระบุงาน —' });
    document.getElementById('ts-sub').textContent = `${work.project_id} · ${r ? `${r.emp_id} ${r.full_name}` : 'บันทึกของตนเอง'}`;
    const d = document.getElementById('s-date'); d.max = todayISO(); d.value = r ? r.work_date : todayISO();
    document.getElementById('s-hours').value = r ? Number(r.hours) : 8;
    document.getElementById('s-task').value = r && r.task_id ? String(r.task_id) : '';
    document.getElementById('s-desc').value = r ? r.description || '' : '';
    tsDialog.showModal();
  }
  document.getElementById('ts-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const err = document.getElementById('ts-error');
    const hours = document.getElementById('s-hours').value;
    const b = { work_date: document.getElementById('s-date').value, hours, task_id: document.getElementById('s-task').value ? Number(document.getElementById('s-task').value) : null,
      description: document.getElementById('s-desc').value.trim() || null };
    if (!b.work_date || b.work_date > todayISO()) { showError(err, new Error('วันที่ต้องไม่อยู่ในอนาคต')); return; }
    if (!(Number(hours) > 0 && Number(hours) <= 24 && Number.isInteger(Number(hours) * 4))) { showError(err, new Error('ชั่วโมงต้องอยู่ระหว่าง 0.25-24 และเป็นช่วงละ 0.25')); return; }
    if (!editingEntry) b.project_id = work.project_id;
    busy(e.submitter, async () => {
      try {
        await api(editingEntry ? `/timesheets/${editingEntry.time_entry_id}` : '/timesheets', { method: editingEntry ? 'PATCH' : 'POST', body: b });
        tsDialog.close(); toast('บันทึกชั่วโมงแล้ว'); load(work.project_id);
      } catch (x) { showError(err, x); }
    });
  });
  function deleteEntry(button, r) {
    if (!window.confirm(`ลบชั่วโมงงานวันที่ ${fmtDate(r.work_date)} (${r.hours} ชม.)?`)) return;
    busy(button, async () => {
      try { await api(`/timesheets/${r.time_entry_id}`, { method: 'DELETE' }); toast('ลบรายการแล้ว'); } catch (err) { toast(err.message); }
    }).then(() => load(work.project_id));
  }

  // ---------- tabs + เริ่มต้น ----------
  document.querySelectorAll('.tab[data-tab]').forEach((tab) => tab.addEventListener('click', () => {
    document.querySelectorAll('.tab[data-tab]').forEach((t) => t.setAttribute('aria-selected', String(t === tab)));
    document.querySelectorAll('[data-panel]').forEach((p) => { p.hidden = p.dataset.panel !== tab.dataset.tab; });
  }));
  projectSel.addEventListener('change', () => { if (projectSel.value) load(projectSel.value); });
  api('/work/projects').then((rows) => {
    fillSelect(projectSel, rows, { value: (p) => p.project_id, label: (p) => `${p.project_id} · ${p.project_name}${p.is_member ? ' (สมาชิก)' : ''} · งานค้าง ${p.open_tasks}`, placeholder: `— เลือกโครงการ (${rows.length}) —` });
    // ไม่มีโครงการที่เข้าถึงได้ (มีแค่ task:view และไม่ได้เป็นสมาชิกโครงการใด): แสดงคำแนะนำแทนพื้นที่ว่าง
    if (!rows.length) {
      fillSelect(projectSel, [], { placeholder: '— ไม่มีโครงการที่เข้าถึงได้ (0) —' });
      document.getElementById('pw-empty').hidden = false;
      document.getElementById('pw-caption').textContent = 'บัญชีนี้ยังไม่มีโครงการให้จัดการ';
      return;
    }
    projectSel.disabled = false;
    const initial = new URLSearchParams(window.location.search).get('project') || (rows.find((p) => p.is_member) || {}).project_id;
    if (initial && /^P[0-9]{3,6}$/.test(initial)) { projectSel.value = initial; load(initial); }
  }).catch((err) => toast(err.message));
});
