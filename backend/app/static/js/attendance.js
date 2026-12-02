/* ลงเวลาเข้า-ออกงาน (GPS จำลอง): GET /attendance/today, POST /attendance/check-in|check-out, GET /attendance?month= */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtDate, fmtNumber, pill, busy, showError, toast, fillSelect } = RE;
  const ATT_STATUS = { PRESENT: ['มาทำงาน', 'pill pill-strong'], LATE: ['มาสาย', 'pill pill-solid'], ABSENT: ['ขาดงาน', 'pill pill-dashed'],
    LEAVE: ['ลา', 'pill pill-dotted'], HOLIDAY: ['วันหยุด', 'pill pill-muted'] };
  const timeFmt = new Intl.DateTimeFormat('th-TH', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false, timeZone: 'Asia/Bangkok' });
  const hmFmt = new Intl.DateTimeFormat('th-TH', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Bangkok' });
  const hm = (iso) => (iso ? hmFmt.format(new Date(iso)) : '–');
  const clockNow = document.getElementById('clock-now');
  const errBox = document.getElementById('clock-error');
  const btnIn = document.getElementById('btn-check-in');
  const btnOut = document.getElementById('btn-check-out');
  const locSel = document.getElementById('clock-location');
  const monthInput = document.getElementById('h-month');
  const empSel = document.getElementById('h-emp');
  const tbody = document.querySelector('#hist-table tbody');

  const tick = () => { clockNow.textContent = timeFmt.format(new Date()); };
  tick(); setInterval(tick, 1000);

  function renderToday(t) {
    document.getElementById('clock-shift').textContent = `${fmtDate(t.work_date)} · ${t.shift.shift_name} (ผ่อนผัน ${t.shift.late_grace_min} นาที)`;
    const r = t.record;
    const status = document.getElementById('clock-status');
    const [label, cls] = r ? (ATT_STATUS[r.status] || [r.status, 'pill']) : ['ยังไม่ลงเวลา', 'pill pill-dashed'];
    status.className = cls; status.textContent = label;
    const rows = [];
    if (r) {
      rows.push(['เข้างาน', hm(r.check_in)], ['ออกงาน', hm(r.check_out)]);
      if (r.late_minutes) rows.push(['มาสาย', `${fmtNumber(r.late_minutes)} นาที`]);
      if (r.ot_minutes) rows.push(['OT', `${fmtNumber(r.ot_minutes)} นาที`]);
      if (r.location_label) rows.push(['สถานที่', r.location_label]);
      if (r.check_in_lat) rows.push(['พิกัดเข้างาน (จำลอง)', `${r.check_in_lat}, ${r.check_in_lng}`]);
      if (r.check_out_lat) rows.push(['พิกัดออกงาน (จำลอง)', `${r.check_out_lat}, ${r.check_out_lng}`]);
    }
    document.getElementById('clock-record').replaceChildren(...rows.flatMap(([k, v]) => [el('dt', { text: k }), el('dd', { text: v })]));
    if (locSel && !locSel.options.length) {
      fillSelect(locSel, Object.entries(t.locations), { value: ([k]) => k, label: ([, v]) => v });
    }
    if (btnIn) btnIn.disabled = Boolean(r);
    if (btnOut) btnOut.disabled = !(r && r.check_in && !r.check_out);
  }

  async function loadToday() {
    try { renderToday(await api('/attendance/today')); } catch (err) { showError(errBox, err); }
  }

  function stat(label, value) {
    return el('div', { class: 'stat' }, el('span', { class: 'stat-label', text: label }), el('span', { class: 'stat-value', text: value }));
  }

  async function loadHistory() {
    const params = new URLSearchParams({ month: monthInput.value });
    if (empSel && empSel.value === '*') params.set('all', 'true');
    else if (empSel && empSel.value) params.set('emp_id', empSel.value);
    tbody.replaceChildren(el('tr', {}, el('td', { colspan: '9', class: 'muted', text: 'กำลังโหลด…' })));
    try {
      const data = await api(`/attendance?${params}`);
      const s = data.summary;
      document.getElementById('month-caption').textContent = `${data.month}${data.emp_id ? ` · ${data.emp_id}` : ' · ทุกคน'}`;
      document.getElementById('month-stats').replaceChildren(stat('วันที่มีบันทึก', fmtNumber(s.days)), stat('มาทำงาน', fmtNumber(s.present)),
        stat('มาสาย', `${fmtNumber(s.late)} วัน`), stat('ขาดงาน', fmtNumber(s.absent)), stat('ลา', fmtNumber(s.leave)),
        stat('รวมสาย', `${fmtNumber(s.late_minutes)} นาที`), stat('รวม OT', `${fmtNumber(s.ot_minutes)} นาที`));
      document.getElementById('hist-count').textContent = `${fmtNumber(data.rows.length)} รายการ`;
      tbody.replaceChildren(...(data.rows.length ? data.rows.map((r) => el('tr', {},
        el('td', { text: fmtDate(r.work_date) }), el('td', { text: `${r.emp_id} · ${r.full_name}` }), el('td', { text: r.shift_name || '–' }),
        el('td', { class: 'mono', text: hm(r.check_in) }), el('td', { class: 'mono', text: hm(r.check_out) }), el('td', {}, pill(ATT_STATUS, r.status)),
        el('td', { class: 'num', text: r.late_minutes ? fmtNumber(r.late_minutes) : '–' }), el('td', { class: 'num', text: r.ot_minutes ? fmtNumber(r.ot_minutes) : '–' }),
        el('td', { text: r.location_label || '–' }))) : [el('tr', {}, el('td', { colspan: '9', class: 'muted', text: 'ไม่มีบันทึกในเดือนนี้' }))]));
    } catch (err) {
      tbody.replaceChildren(el('tr', {}, el('td', { colspan: '9', text: err.message })));
    }
  }

  function clock(path, button, message) {
    showError(errBox, null);
    busy(button, async () => {
      try {
        const r = await api(path, { method: 'POST', body: { location_code: locSel.value || 'HQ' } });
        toast(`${message} ${hm(r.check_out || r.check_in)} น. · ${r.location_label}`);
      } catch (err) { showError(errBox, err); }
    }).then(() => Promise.all([loadToday(), loadHistory()]));
  }
  if (btnIn) btnIn.addEventListener('click', () => clock('/attendance/check-in', btnIn, 'ลงเวลาเข้างานแล้ว'));
  if (btnOut) btnOut.addEventListener('click', () => clock('/attendance/check-out', btnOut, 'ลงเวลาออกงานแล้ว'));

  monthInput.value = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Bangkok', year: 'numeric', month: '2-digit' }).format(new Date());
  monthInput.addEventListener('change', () => { if (monthInput.value) loadHistory(); });
  if (empSel && can('employee:view')) {
    api('/employees').then((rows) => {
      for (const r of rows) empSel.append(el('option', { value: r.emp_id, text: `${r.emp_id} · ${r.full_name}` }));
    }).catch(() => {});
  }
  if (empSel) empSel.addEventListener('change', loadHistory);
  loadToday();
  loadHistory();
});
