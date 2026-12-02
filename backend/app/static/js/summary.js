/* หน้าสรุปข้อมูลพนักงาน (หัวใจของโจทย์): GET /employees/{emp_id}/summary
   ตำแหน่งและแผนกมาจาก GET /employees/{emp_id} เพราะ /summary คืนเฉพาะ 5 ฟิลด์ตามสไลด์ */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, can, fmtBaht, fmtNumber, fmtDate, pill, avatar, EMPLOYEE_STATUS } = RE;
  const form = document.getElementById('summary-form');
  const input = document.getElementById('emp-input');
  const select = document.getElementById('emp-select');
  const datalist = document.getElementById('emp-datalist');
  const result = document.getElementById('summary-result');
  const EMP_RE = /^E[0-9]{3,6}$/;
  let byId = new Map();

  async function loadEmployees() {
    if (!can('employee:view')) {
      select.replaceChildren(el('option', { value: '', text: 'บัญชีนี้ไม่มีสิทธิ์ดูรายชื่อ (พิมพ์รหัสแทน)' }));
      return;
    }
    try {
      const rows = await api('/employees');
      byId = new Map(rows.map((r) => [r.emp_id, r]));
      select.replaceChildren(el('option', { value: '', text: `— เลือกพนักงาน (${rows.length} คน) —` }));
      for (const r of rows) {
        select.append(el('option', { value: r.emp_id, text: `${r.emp_id} · ${r.full_name} · ${r.department}` }));
        datalist.append(el('option', { value: r.emp_id, label: `${r.full_name} (${r.position})` }));
      }
      select.disabled = false;
    } catch (err) {
      select.replaceChildren(el('option', { value: '', text: 'โหลดรายชื่อไม่สำเร็จ' }));
    }
  }

  function message(title, text) {
    result.replaceChildren(el('div', { class: 'card empty-state' }, el('h2', { text: title }), el('p', { class: 'muted', text })));
  }

  function render(s, emp) {
    const hasSalary = s.base_salary !== null && s.base_salary !== undefined;
    const tags = el('div', { class: 'profile-tags' });
    if (emp) {
      tags.append(el('span', { class: 'pill', text: emp.position }), el('span', { class: 'pill', text: emp.department }), pill(EMPLOYEE_STATUS, emp.status));
    }
    const profile = el('section', { class: 'card', 'aria-labelledby': 'profile-name' },
      el('div', { class: 'profile' },
        el('div', { class: 'profile-main' },
          // รูปโปรไฟล์มาจาก GET /employees/{emp_id} (ไม่มีสิทธิ์ดูหรือไม่มีรูป = รูปสำรอง)
          avatar(emp || { full_name: s.full_name }, 'lg'),
          el('div', { class: 'profile-text' },
            el('span', { class: 'profile-id', text: s.emp_id }),
            el('h2', { class: 'profile-name', id: 'profile-name', text: s.full_name }),
            tags,
            emp ? el('p', { class: 'muted small', text: `เริ่มงาน ${fmtDate(emp.hire_date)}` }) : null)),
        el('div', { class: 'stat-grid' },
          el('div', { class: 'stat stat-primary' },
            el('span', { class: 'stat-label', text: 'ฐานเงินเดือนปัจจุบัน' }),
            hasSalary
              ? el('span', { class: 'stat-value', text: fmtBaht(s.base_salary) })
              : el('span', { class: 'stat-value is-empty', text: 'ยังไม่มีฐานเงินเดือนที่มีผล' }),
            el('span', { class: 'stat-note', text: hasSalary ? 'เงินเดือนที่มีผลล่าสุด ณ วันนี้' : 'base_salary = null (ยังไม่บันทึก หรือมีผลในอนาคต)' })),
          el('div', { class: 'stat' },
            el('span', { class: 'stat-label', text: 'โครงการที่ดูแลอยู่' }),
            el('span', { class: 'stat-value', text: `${fmtNumber(s.projects.length)} โครงการ` })),
          el('div', { class: 'stat' },
            el('span', { class: 'stat-label', text: 'มูลค่าโครงการรวม' }),
            el('span', { class: 'stat-value', text: fmtBaht(s.total_project_value) })))));

    let table;
    if (s.projects.length === 0) {
      table = el('p', { class: 'info-line', text: 'ไม่มีโครงการที่รับผิดชอบอยู่ (projects = [] และมูลค่ารวม = 0)' });
    } else {
      table = el('div', { class: 'table-wrap' },
        el('table', { class: 'data-table' },
          el('thead', {}, el('tr', {}, el('th', { scope: 'col', text: 'รหัส' }), el('th', { scope: 'col', text: 'ชื่อโครงการ' }),
            el('th', { scope: 'col', text: 'บทบาท' }), el('th', { scope: 'col', class: 'num', text: 'มูลค่า (บาท)' }))),
          el('tbody', {}, s.projects.map((p) => el('tr', {},
            el('td', { class: 'mono', text: p.project_id }), el('td', { text: p.project_name }),
            el('td', { text: p.role }), el('td', { class: 'num', text: fmtNumber(p.value) })))),
          el('tfoot', {}, el('tr', {}, el('td', { colspan: '3', text: 'มูลค่ารวมทั้งหมด' }), el('td', { class: 'num', text: fmtNumber(s.total_project_value) })))));
    }
    const projects = el('section', { class: 'card', 'aria-labelledby': 'proj-head' },
      el('div', { class: 'card-head' }, el('div', {},
        el('h2', { id: 'proj-head', text: 'โครงการที่ยังรับผิดชอบอยู่' }),
        el('p', { class: 'muted', text: 'เฉพาะการมอบหมายที่ยังไม่ปิด (end_date ว่าง) ในโครงการที่ไม่เสร็จสิ้นหรือยกเลิก' }))),
      table,
      el('details', { class: 'json-box' }, el('summary', { text: 'ดูผลลัพธ์ JSON จาก API (5 ฟิลด์ตามสไลด์)' }),
        el('pre', { text: JSON.stringify(s, null, 2) })));
    result.replaceChildren(profile, projects);
  }

  async function show(raw) {
    const empId = String(raw || '').trim().toUpperCase();
    input.value = empId;
    if (!EMP_RE.test(empId)) {
      message('รหัสพนักงานไม่ถูกต้อง', 'รหัสต้องขึ้นต้นด้วย E ตามด้วยตัวเลข 3-6 หลัก เช่น E001');
      input.setAttribute('aria-invalid', 'true');
      return;
    }
    input.removeAttribute('aria-invalid');
    select.value = byId.has(empId) ? empId : '';
    history.replaceState(null, '', `?emp_id=${encodeURIComponent(empId)}`);
    message('กำลังโหลด…', `กำลังดึงข้อมูลของ ${empId}`);
    try {
      const [summary, emp] = await Promise.all([
        api(`/employees/${encodeURIComponent(empId)}/summary`),
        can('employee:view') ? api(`/employees/${encodeURIComponent(empId)}`).catch(() => null) : Promise.resolve(null),
      ]);
      render(summary, emp);
    } catch (err) {
      if (err.status === 404) message('ไม่พบพนักงาน', `ไม่มีพนักงานรหัส ${empId} ในระบบ`);
      else if (err.status === 403) message('ไม่มีสิทธิ์', err.message);
      else message('โหลดข้อมูลไม่สำเร็จ', err.message);
    }
  }

  form.addEventListener('submit', (e) => { e.preventDefault(); show(input.value); });
  select.addEventListener('change', () => { if (select.value) show(select.value); });
  document.querySelectorAll('.chip[data-emp]').forEach((b) => b.addEventListener('click', () => show(b.dataset.emp)));

  loadEmployees().then(() => {
    const initial = new URLSearchParams(window.location.search).get('emp_id');
    if (initial) show(initial);
  });
});
