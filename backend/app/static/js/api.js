/* RMUTP ENGINEERING · ตัวช่วยกลางของหน้าเว็บ (Vanilla JS ไม่มี library ภายนอก)
   - เรียก API ด้วย session cookie (HttpOnly) และแนบ X-CSRF-Token ทุกคำขอที่เปลี่ยนข้อมูล
   - สร้าง DOM ด้วย textContent เท่านั้น (ไม่ใช้ innerHTML กับข้อมูล) เพื่อกัน XSS */
'use strict';

const RE = (() => {
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  let perms = {};
  try { perms = JSON.parse(document.body.dataset.perms || '{}'); } catch { perms = {}; }

  class ApiError extends Error {
    constructor(status, data) {
      super(describeError(data, status));
      this.status = status;
      this.data = data;
    }
  }

  function describeError(data, status) {
    const detail = data && typeof data === 'object' ? data.detail : data;
    if (!detail) return `เกิดข้อผิดพลาด (HTTP ${status})`;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {       // ข้อผิดพลาดการตรวจข้อมูลของ FastAPI/Pydantic
      return detail.map((d) => `${(d.loc || []).filter((x) => x !== 'body').join('.') || 'ข้อมูล'}: ${d.msg}`).join('\n');
    }
    if (typeof detail === 'object') {
      const extra = [];
      if (detail.available_positions) extra.push(`ตำแหน่งที่ใช้ได้: ${detail.available_positions.join(', ')}`);
      if (detail.current_open_allocation_pct !== undefined) {
        extra.push(`ตอนนี้ใช้ไป ${detail.current_open_allocation_pct}% ขอเพิ่ม ${detail.requested_allocation_pct}%`);
      }
      return [detail.message || JSON.stringify(detail), ...extra].join('\n');
    }
    return String(detail);
  }

  // file: ส่งไฟล์เป็น request body โดยตรง (ใช้กับอัปโหลดรูป) พร้อม Content-Type ของไฟล์
  async function api(path, { method = 'GET', body, file } = {}) {
    const headers = { Accept: 'application/json' };
    const opts = { method, headers, credentials: 'same-origin' };
    if (file !== undefined) { headers['Content-Type'] = file.type || 'application/octet-stream'; opts.body = file; }
    else if (body !== undefined) { headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
    if (method !== 'GET') headers['X-CSRF-Token'] = csrf;
    const res = await fetch(path, opts);
    const text = await res.text();
    let data = null;
    if (text) { try { data = JSON.parse(text); } catch { data = text; } }
    if (res.status === 401 && !path.startsWith('/auth/login')) {
      window.location.assign(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
    }
    if (!res.ok) throw new ApiError(res.status, data);
    return data;
  }

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key === 'dataset') Object.assign(node.dataset, value);
      else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? '' : value);
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  const numberFmt = new Intl.NumberFormat('th-TH');
  const dateFmt = new Intl.DateTimeFormat('th-TH', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Bangkok' });
  const isoFmt = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Bangkok' });
  const fmtNumber = (n) => (n === null || n === undefined ? '–' : numberFmt.format(n));
  const fmtBaht = (n) => (n === null || n === undefined ? '–' : `${numberFmt.format(n)} บาท`);
  const fmtDate = (iso) => (iso ? dateFmt.format(new Date(`${iso}T00:00:00+07:00`)) : '–');
  const todayISO = () => isoFmt.format(new Date());        // วันนี้ตามเวลาไทย (YYYY-MM-DD)

  const PROJECT_STATUS = {
    PLANNING: ['วางแผน', 'pill pill-dotted'], ACTIVE: ['กำลังดำเนินการ', 'pill pill-strong'], ON_HOLD: ['พักชั่วคราว', 'pill pill-dashed'],
    COMPLETED: ['เสร็จสิ้น', 'pill pill-muted'], CANCELLED: ['ยกเลิก', 'pill pill-dashed pill-muted'],
  };
  const EMPLOYEE_STATUS = { ACTIVE: ['ทำงานอยู่', 'pill pill-strong'], SUSPENDED: ['พักงาน', 'pill pill-dashed'], TERMINATED: ['พ้นสภาพ', 'pill pill-muted'] };
  const EMPLOYMENT_TYPE = { FULL_TIME: 'พนักงานประจำ', CONTRACT: 'สัญญาจ้าง', PART_TIME: 'พาร์ทไทม์', INTERN: 'นักศึกษาฝึกงาน' };
  const pill = (map, code) => { const [label, cls] = map[code] || [code, 'pill']; return el('span', { class: cls, text: label }); };

  // รูปโปรไฟล์: ใช้ profile_image_url จาก API ถ้าไม่มี หรือโหลดไม่ได้ (ไฟล์หาย/session หมด) สลับเป็นรูปสำรองทันที ไม่ขึ้นไอคอนรูปเสีย
  const AVATAR_FALLBACK = '/static/img/avatar-fallback.svg';
  const AVATAR_PX = { sm: 32, md: 56, lg: 112 };
  function avatar(person, size = 'sm') {
    const url = person && person.profile_image_url;
    const px = AVATAR_PX[size] || AVATAR_PX.sm;
    const img = el('img', { class: `avatar avatar-${size}${url ? '' : ' is-fallback'}`, src: url || AVATAR_FALLBACK, width: px, height: px,
      alt: person && person.full_name ? `รูปโปรไฟล์ ${person.full_name}` : 'รูปโปรไฟล์', loading: size === 'sm' ? 'lazy' : null, decoding: 'async' });
    img.addEventListener('error', () => {
      if (img.getAttribute('src') !== AVATAR_FALLBACK) { img.src = AVATAR_FALLBACK; img.classList.add('is-fallback'); }
    });
    return img;
  }
  // เซลล์ "รูป + ชื่อ" ในตาราง
  const personCell = (person, ...extra) => el('div', { class: 'person' }, avatar(person, 'sm'),
    el('div', { class: 'person-text' }, el('span', { class: 'person-name', text: person.full_name }), ...extra));

  // สลิปเงินเดือน (ใช้ร่วมหน้า Payroll และสลิปของฉัน) ระบบจำลอง: ติดป้ายชัดเจนทุกใบ
  const MONTH_TH = ['มกราคม', 'กุมภาพันธ์', 'มีนาคม', 'เมษายน', 'พฤษภาคม', 'มิถุนายน', 'กรกฎาคม', 'สิงหาคม', 'กันยายน', 'ตุลาคม', 'พฤศจิกายน', 'ธันวาคม'];
  const fmtPeriod = (y, m) => `${MONTH_TH[m - 1]} ${y}`;
  const ADJ_TH = { ALLOWANCE: 'เบี้ยเลี้ยง', BONUS: 'โบนัส', COMMISSION: 'ค่าคอมมิชชัน', DEDUCTION: 'รายการหัก' };
  function payslipView(s) {
    const line = (k, v, cls) => [el('dt', { class: cls, text: k }), el('dd', { class: cls, text: fmtNumber(v) })];
    return el('article', { class: 'payslip', 'aria-label': `สลิปเงินเดือน ${s.emp_id} งวด ${fmtPeriod(s.period_year, s.period_month)}` },
      el('p', { class: 'sim-banner', text: 'สลิปจำลองเพื่อการศึกษา ไม่ใช่เอกสารทางการเงินหรือภาษีจริง' }),
      el('div', { class: 'payslip-head' },
        el('div', {}, el('strong', { text: 'RMUTP ENGINEERING (บริษัทจำลอง)' }), el('div', { class: 'muted small', text: `งวด ${fmtPeriod(s.period_year, s.period_month)} · รอบ #${s.payroll_run_id} · ${s.run_status}` })),
        el('div', {}, el('strong', { text: `${s.emp_id} · ${s.full_name}` }), el('div', { class: 'muted small', text: `${s.position} · ${s.department}` }))),
      el('div', { class: 'grid-2' },
        el('section', {}, el('h3', { text: 'รายรับ (บาท)' }), el('dl', { class: 'kv' },
          line('เงินเดือน', s.base_salary), line(`ค่าล่วงเวลา${s.ot_minutes ? ` (${fmtNumber(s.ot_minutes)} นาที)` : ''}`, s.ot_pay),
          line('เบี้ยเลี้ยง', s.allowance), line('โบนัส', s.bonus), line('ค่าคอมมิชชัน', s.commission), line('รวมรายรับ', s.gross_pay, 'kv-total'))),
        el('section', {}, el('h3', { text: 'รายการหัก (บาท)' }), el('dl', { class: 'kv' },
          line('ประกันสังคม (จำลอง)', s.social_security), line('ภาษีหัก ณ ที่จ่าย (จำลอง)', s.withholding_tax), line('รายการหักอื่น', s.other_deduction),
          line('รวมรายการหัก', s.social_security + s.withholding_tax + s.other_deduction, 'kv-total')))),
      s.adjustments && s.adjustments.length ? el('section', {}, el('h3', { text: 'รายละเอียดรายการปรับ' }),
        el('ul', {}, s.adjustments.map((a) => el('li', { text: `${ADJ_TH[a.adj_type] || a.adj_type} ${fmtNumber(a.amount)} บาท${a.description ? ` · ${a.description}` : ''}` })))) : null,
      el('div', { class: 'payslip-head' }, el('strong', { text: 'เงินได้สุทธิ' }), el('span', { class: 'payslip-net', text: fmtBaht(s.net_pay) })));
  }

  // ฟอร์มใน dialog ใช้ซ้ำ (ต้องมี <dialog id="form-dialog"> ตามโครงใน crm.html / finance.html)
  // fields: [{ name, label, type: text|number|date|select|textarea|checkbox|email, options: [[value, label]], required, value, span, int, step, min, max }]
  function formDialog({ title, sub = '', fields, submitText = 'บันทึก', onSubmit }) {
    const dialog = document.getElementById('form-dialog');
    const box = document.getElementById('fd-fields');
    const errBox = document.getElementById('fd-error');
    document.getElementById('fd-title').textContent = title;
    document.getElementById('fd-sub').textContent = sub;
    document.getElementById('fd-submit').textContent = submitText;
    showError(errBox, null);
    const inputs = {};
    box.replaceChildren(...fields.map((f) => {
      const id = `fd-${f.name}`;
      let input;
      if (f.type === 'select') {
        input = el('select', { id }, (f.options || []).map(([v, l]) => el('option', { value: v, text: l })));
      } else if (f.type === 'textarea') {
        input = el('textarea', { id, maxlength: f.max || 4000 });
      } else {
        input = el('input', { id, type: f.type || 'text', step: f.step, min: f.min, max: f.max, maxlength: f.type === 'number' || f.type === 'date' ? null : (f.maxlength || 300) });
      }
      if (f.type === 'checkbox') input.checked = Boolean(f.value);
      else if (f.value !== undefined && f.value !== null) input.value = String(f.value);
      if (f.required) input.required = true;
      inputs[f.name] = input;
      return el('div', { class: `field${f.span ? ' field-span' : ''}` }, el('label', { for: id, text: f.label }), input);
    }));
    const form = document.getElementById('form-dialog-form');
    form.onsubmit = (e) => {
      e.preventDefault();
      const values = {};
      for (const f of fields) {
        const input = inputs[f.name];
        if (f.type === 'checkbox') { values[f.name] = input.checked; continue; }
        const raw = input.value.trim();
        if (f.required && !raw) { showError(errBox, new Error(`กรุณากรอก "${f.label}"`)); input.focus(); return; }
        values[f.name] = raw === '' ? null : (f.int ? Number(raw) : raw);
      }
      busy(document.getElementById('fd-submit'), async () => {
        try { await onSubmit(values); dialog.close(); } catch (err) { showError(errBox, err); }
      });
    };
    if (!dialog.dataset.ready) { setupDialog(dialog); dialog.dataset.ready = '1'; }
    dialog.showModal();
  }

  // ROUND_HALF_UP แบบเดียวกับ Backend (ใช้ BigInt กันทศนิยมคลาดเคลื่อน): จำนวนทศนิยม 2 ตำแหน่ง x ราคาบาทเต็ม
  function roundHalfUpDiv(n, d) { return n >= 0n ? (n * 2n + d) / (2n * d) : -((-n * 2n + d) / (2n * d)); }
  function lineTotal(qty, price) {
    const q = BigInt(Math.round(Number(qty || 0) * 100));
    return Number(roundHalfUpDiv(q * BigInt(Math.round(Number(price || 0))), 100n));
  }
  function percentOf(amount, ratePct) {
    return Number(roundHalfUpDiv(BigInt(amount) * BigInt(Math.round(Number(ratePct) * 10000)), 1000000n));
  }

  // dialog แสดงรายละเอียด (ต้องมี _dialogs.html) actions = ปุ่มเพิ่มเติม (ปุ่มปิดใส่ให้อัตโนมัติ)
  function viewDialog({ meta = '', title, sub = '', body = [], actions = [] }) {
    const d = document.getElementById('view-dialog');
    document.getElementById('vd-meta').textContent = meta;
    document.getElementById('vd-title').textContent = title;
    document.getElementById('vd-sub').replaceChildren(...[].concat(sub));
    document.getElementById('vd-body').replaceChildren(...body.filter(Boolean));
    showError(document.getElementById('vd-error'), null);
    document.getElementById('vd-actions').replaceChildren(...actions.filter(Boolean), el('button', { class: 'btn btn-secondary', type: 'button', text: 'ปิด', onclick: () => d.close() }));
    if (!d.open) d.showModal();
    return d;
  }

  // dialog เอกสารแบบมีรายการสินค้า (PR / PO): catalog = [{ item_id, label, price }]
  function linesDialog({ title, sub, head = [], catalog = [], items = [], submitText = 'บันทึก', onSubmit }) {
    const d = document.getElementById('lines-dialog');
    const box = document.getElementById('ld-lines');
    const errBox = document.getElementById('ld-error');
    document.getElementById('ld-title').textContent = title;
    if (sub) document.getElementById('ld-sub').textContent = sub;
    document.getElementById('ld-submit').textContent = submitText;
    showError(errBox, null);
    const headInputs = {};
    document.getElementById('ld-head').replaceChildren(...head.map((f) => {
      const input = f.type === 'select' ? el('select', { id: `ld-${f.name}` }, f.options.map(([v, l]) => el('option', { value: v, text: l })))
        : el('input', { id: `ld-${f.name}`, type: f.type || 'text', maxlength: f.type === 'date' ? null : (f.maxlength || 300) });
      if (f.value !== undefined && f.value !== null) input.value = String(f.value);
      if (f.disabled) input.disabled = true;
      headInputs[f.name] = input;
      return el('div', { class: `field${f.span ? ' field-span' : ''}` }, el('label', { for: `ld-${f.name}`, text: f.label }), input);
    }));
    const recalc = () => {
      let sum = 0;
      box.querySelectorAll('.line-row').forEach((r) => { const v = r.read(); const t = lineTotal(v.quantity, v.unit_price || 0); r.total.textContent = fmtNumber(t); sum += t; });
      document.getElementById('ld-totals').replaceChildren(el('dt', { class: 'grand', text: 'รวมทั้งสิ้น (บาท)' }), el('dd', { class: 'grand', text: fmtNumber(sum) }));
    };
    const row = (it = {}) => {
      const sel = el('select', { 'aria-label': 'สินค้า' }, el('option', { value: '', text: '— บริการ/นอกทะเบียน —' }), catalog.map((c) => el('option', { value: c.item_id, text: c.label })));
      const desc = el('input', { maxlength: 300, 'aria-label': 'รายละเอียด', value: it.description || '' });
      const qty = el('input', { type: 'number', min: '0.01', step: '0.01', 'aria-label': 'จำนวน', value: it.quantity ? Number(it.quantity) : 1 });
      const price = el('input', { type: 'number', min: '0', step: '1', 'aria-label': 'ราคาต่อหน่วย', value: it.unit_price ?? '' });
      const total = el('span', { class: 'line-total' });
      const r = el('div', { class: 'line-row' }, el('div', { class: 'field' }, el('label', { text: 'สินค้า' }), sel), el('div', { class: 'field' }, el('label', { text: 'รายละเอียด' }), desc),
        el('div', { class: 'field' }, el('label', { text: 'จำนวน' }), qty), el('div', { class: 'field' }, el('label', { text: 'ราคา/หน่วย' }), price), total,
        el('button', { class: 'btn btn-ghost btn-sm', type: 'button', text: 'ลบ', onclick: () => { r.remove(); recalc(); } }));
      if (it.item_id) sel.value = String(it.item_id);
      sel.addEventListener('change', () => { const c = catalog.find((x) => String(x.item_id) === sel.value); if (c) { price.value = c.price; if (!desc.value) desc.value = c.name || c.label; } recalc(); });
      [qty, price].forEach((i) => i.addEventListener('input', recalc));
      r.read = () => ({ item_id: sel.value ? Number(sel.value) : null, description: desc.value.trim(), quantity: qty.value, unit_price: price.value === '' ? null : price.value });
      r.total = total;
      return r;
    };
    box.replaceChildren(...(items.length ? items.map(row) : [row()]));
    document.getElementById('ld-add').onclick = () => { box.append(row()); recalc(); };
    recalc();
    document.getElementById('lines-form').onsubmit = (e) => {
      e.preventDefault();
      const lines = [...box.querySelectorAll('.line-row')].map((r) => r.read());
      if (!lines.length || lines.some((l) => !l.description || !(Number(l.quantity) > 0))) { showError(errBox, new Error('ทุกบรรทัดต้องมีรายละเอียดและจำนวนมากกว่า 0')); return; }
      const headValues = Object.fromEntries(Object.entries(headInputs).map(([k, i]) => [k, i.value.trim() === '' ? null : i.value.trim()]));
      busy(document.getElementById('ld-submit'), async () => { try { await onSubmit(headValues, lines); d.close(); } catch (err) { showError(errBox, err); } });
    };
    if (!d.dataset.ready) { setupDialog(d); d.dataset.ready = '1'; }
    d.showModal();
  }

  // ตารางทั่วไป: cols =[{ label, num, cls, render(row) | key }]
  function table(cols, rows, { empty = 'ไม่มีข้อมูล', onRow } = {}) {
    const body = rows.length ? rows.map((r) => {
      const tr = el('tr', {}, cols.map((c) => {
        const v = c.render ? c.render(r) : r[c.key];
        const isNode = v instanceof Node || Array.isArray(v);
        return el('td', { class: [c.num ? 'num' : '', c.cls || ''].join(' ').trim() || null, text: isNode ? null : (v === null || v === undefined || v === '' ? '–' : (c.num && typeof v === 'number' ? fmtNumber(v) : String(v))) },
          isNode ? v : null);
      }));
      if (onRow) onRow(tr, r);
      return tr;
    }) : [el('tr', {}, el('td', { colspan: String(cols.length), class: 'muted', text: empty }))];
    return el('div', { class: 'table-wrap' }, el('table', { class: 'data-table' },
      el('thead', {}, el('tr', {}, cols.map((c) => el('th', { scope: 'col', class: c.num ? 'num' : null, text: c.label })))), el('tbody', {}, body)));
  }

  // แท็บ: ปุ่ม .tab[data-tab] สลับ [data-panel] (จำแท็บใน ?tab=)
  function setupTabs(onChange) {
    const tabs = [...document.querySelectorAll('.tab[data-tab]')];
    const show = (name) => {
      const tab = tabs.find((t) => t.dataset.tab === name) || tabs[0];
      if (!tab) return;
      tabs.forEach((t) => t.setAttribute('aria-selected', String(t === tab)));
      document.querySelectorAll('[data-panel]').forEach((p) => { p.hidden = p.dataset.panel !== tab.dataset.tab; });
      if (onChange) onChange(tab.dataset.tab);
    };
    tabs.forEach((t) => t.addEventListener('click', () => {
      const url = new URL(window.location.href); url.searchParams.set('tab', t.dataset.tab); history.replaceState(null, '', url);
      show(t.dataset.tab);
    }));
    show(new URLSearchParams(window.location.search).get('tab') || (tabs[0] && tabs[0].dataset.tab));
    return show;
  }
  const dtFmt = new Intl.DateTimeFormat('th-TH', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Bangkok' });
  const fmtDateTime = (iso) => (iso ? dtFmt.format(new Date(iso)) : '–');
  const stat = (label, value, note) => el('div', { class: 'stat' }, el('span', { class: 'stat-label', text: label }), el('span', { class: 'stat-value', text: value }),
    note ? el('span', { class: 'stat-note', text: note }) : null);
  const btn = (label, cls, onclick, attrs = {}) => el('button', { class: `btn btn-sm ${cls}`, type: 'button', text: label, onclick, ...attrs });

  // ---- ไอคอน SVG: อ้าง <symbol id="i-..."> ชุดเดียวกับ Jinja macro (frontend/templates/partials/icons.html) สร้างด้วย DOM API ไม่ใช้ innerHTML ----
  const SVG_NS = 'http://www.w3.org/2000/svg';
  function icon(name, cls = '') {
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', `ico${cls ? ` ${cls}` : ''}`);
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    const use = document.createElementNS(SVG_NS, 'use');
    use.setAttribute('href', `#i-${name}`);
    svg.append(use);
    return svg;
  }
  // เลือกไอคอนจากข้อความบนปุ่ม (ลำดับสำคัญ: ข้อที่เจาะจงกว่าอยู่ก่อน) คำว่า "เปิด" ถูกแทนเป็น OPEN ก่อนเพื่อไม่ให้ชนกับ "ปิด"
  const BUTTON_ICONS = [
    ['logout', ['ออกจากระบบ']], ['login', ['เข้าสู่ระบบ']], ['x-circle', ['ไม่อนุมัติ', 'ปฏิเสธ', 'ไม่สำเร็จ']],
    ['undo', ['ส่งกลับ', 'กลับรายการ']], ['download', ['ส่งออก', 'ดาวน์โหลด', 'CSV']], ['upload', ['อัปโหลด']], ['send', ['ส่ง']],
    ['check', ['อนุมัติ', 'ยืนยัน', 'ตอบรับ', 'ยอมรับ', 'POST', 'ลงบัญชี', 'เสร็จ']], ['search', ['ค้นหา', 'แสดงรายงาน', 'กรอง']],
    ['save', ['บันทึก']], ['trash', ['ลบ']], ['unlock', ['ปลดล็อก', 'OPENบัญชี', 'OPENใช้']], ['lock', ['ปิดบัญชี', 'ปิดใบ', 'ปิดการ', 'จำหน่าย']],
    ['x', ['ยกเลิก', 'ปิด']], ['edit', ['แก้ไข', 'ปรับ', 'เปลี่ยน', 'กำหนด', 'ตั้งค่า']],
    ['plus', ['เพิ่ม', 'สร้าง', 'ยื่น', 'OPENใบ', 'ออกใบ', 'ใหม่', 'มอบหมาย', 'OPEN Ticket']], ['box', ['เบิก']], ['calc', ['คำนวณ']],
    ['wallet', ['จ่าย', 'รับเงิน']], ['transfer', ['โอน', 'ย้าย']], ['clock', ['ลงเวลา']], ['inbox', ['รับ']], ['mail', ['อ่าน']],
    ['eye', ['ดู', 'พิจารณา', 'รายละเอียด', 'OPEN', 'แสดง']], ['refresh', ['รีเซ็ต', 'ล้าง', 'โหลดใหม่']],
  ];
  function iconFor(label) {
    const text = String(label || '').replaceAll('เปิด', 'OPEN');
    if (!text.trim()) return null;
    const hit = BUTTON_ICONS.find(([, words]) => words.some((w) => text.includes(w)));
    return hit ? hit[0] : 'arrow';
  }
  // ใส่ไอคอนหน้าข้อความของปุ่ม .btn ทุกปุ่ม (รวมปุ่มที่ JS สร้าง/เปลี่ยนข้อความภายหลัง) ข้ามปุ่มที่มีไอคอนแล้วหรือ data-noicon
  function decorateButton(b) {
    if (!b.classList || !b.classList.contains('btn') || b.hasAttribute('data-noicon')) return;
    if (b.querySelector(':scope > .ico')) return;
    const name = iconFor(b.textContent);
    if (name) b.prepend(icon(name));
  }
  function decorateButtons(root) {
    if (!root || root.nodeType !== 1) return;
    decorateButton(root);
    root.querySelectorAll('.btn').forEach(decorateButton);
  }

  let toastTimer;
  function toast(message) {
    const box = document.getElementById('toast');
    if (!box) return;
    box.textContent = message;
    box.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { box.hidden = true; }, 4500);
  }

  function showError(node, err) {
    if (!node) return;
    node.textContent = err ? (err.message || String(err)) : '';
    node.hidden = !err;
  }

  async function busy(button, task) {
    if (button) { button.disabled = true; button.setAttribute('aria-busy', 'true'); }
    try { return await task(); } finally { if (button) { button.disabled = false; button.removeAttribute('aria-busy'); } }
  }

  function debounce(fn, ms = 300) {
    let t;
    return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
  }

  function fillSelect(select, items, { value, label, placeholder } = {}) {
    select.replaceChildren();
    if (placeholder !== undefined) select.append(el('option', { value: '', text: placeholder }));
    for (const item of items) select.append(el('option', { value: value(item), text: label(item) }));
  }

  function nextCode(codes, prefix) {
    const max = codes.reduce((m, c) => Math.max(m, Number.parseInt(String(c).slice(1), 10) || 0), 0);
    return `${prefix}${String(max + 1).padStart(3, '0')}`;
  }

  function setupDialog(dialog) {
    if (!dialog) return;
    dialog.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', () => dialog.close()));
  }

  // ---- shell: เมนูบนมือถือ + ออกจากระบบ ----
  document.addEventListener('DOMContentLoaded', () => {
    const toggle = document.getElementById('menu-toggle');
    const sidebar = document.getElementById('sidebar');
    if (toggle && sidebar) {
      toggle.addEventListener('click', () => {
        const open = sidebar.classList.toggle('is-open');
        toggle.setAttribute('aria-expanded', String(open));
      });
      document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { sidebar.classList.remove('is-open'); toggle.setAttribute('aria-expanded', 'false'); } });
    }
    // จำนวนแจ้งเตือนที่ยังไม่อ่าน (ทุกหน้า)
    const notifCount = document.getElementById('notif-count');
    if (notifCount) {
      api('/notifications/unread-count').then((r) => {
        notifCount.textContent = r.unread > 99 ? '99+' : String(r.unread);
        notifCount.hidden = !r.unread;
        document.getElementById('notif-link').setAttribute('aria-label', `การแจ้งเตือน ยังไม่อ่าน ${r.unread} รายการ`);
      }).catch(() => {});
    }
    // ไอคอนในปุ่ม: ตอนโหลด + ทุกครั้งที่มีปุ่มใหม่หรือข้อความปุ่มเปลี่ยน
    decorateButtons(document.body);
    new MutationObserver((records) => records.forEach((r) => {
      if (r.target.nodeType === 1 && r.target.classList.contains('btn')) decorateButton(r.target);
      r.addedNodes.forEach(decorateButtons);
    })).observe(document.body, { childList: true, subtree: true });

    // Sidebar: กดแท่งกลุ่มเพื่อกาง/พับเมนูย่อย
    document.querySelectorAll('.nav-group-btn').forEach((b) => b.addEventListener('click', () => {
      const list = document.getElementById(b.getAttribute('aria-controls'));
      const open = b.getAttribute('aria-expanded') !== 'true';
      b.setAttribute('aria-expanded', String(open));
      if (list) list.hidden = !open;
    }));

    // นาฬิกาดิจิทัล (เวลาประเทศไทย) + สถานะระบบจากการเรียก /health จริง
    const timeBox = document.getElementById('sys-time');
    if (timeBox) {
      const tFmt = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false, timeZone: 'Asia/Bangkok' });
      const dFmt = new Intl.DateTimeFormat('th-TH', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Asia/Bangkok' });
      const dateBox = document.getElementById('sys-date');
      const tick = () => { const now = new Date(); timeBox.textContent = tFmt.format(now); timeBox.setAttribute('datetime', now.toISOString()); dateBox.textContent = dFmt.format(now); };
      tick();
      setInterval(tick, 1000);
      const status = document.getElementById('sys-status');
      const statusText = document.getElementById('sys-status-text');
      const ping = () => fetch('/health', { credentials: 'same-origin', headers: { Accept: 'application/json' } })
        .then((r) => r.ok)
        .catch(() => false)
        .then((ok) => { status.dataset.state = ok ? 'online' : 'offline'; statusText.textContent = ok ? 'SYSTEM ONLINE' : 'SYSTEM OFFLINE'; });
      ping();
      setInterval(ping, 60000);
    }

    // ค้นหาเมนูด่วน: ค้นจากเมนูที่บัญชีนี้มีสิทธิ์ (ชื่อไทย/อังกฤษ) แล้วพาไปหน้านั้น
    const qsForm = document.getElementById('quick-search-form');
    if (qsForm) {
      const qs = document.getElementById('quick-search');
      const pages = [...document.querySelectorAll('.sidebar .nav-link')].map((a) => ({
        href: a.getAttribute('href'), th: a.querySelector('.nav-th').textContent.trim(), en: a.querySelector('.nav-en').textContent.trim() }));
      document.getElementById('quick-search-list').replaceChildren(...pages.map((p) => el('option', { value: p.th, label: p.en })));
      const find = (q) => {
        const s = q.trim().toLowerCase();
        if (!s) return null;
        return pages.find((p) => p.th.toLowerCase() === s) || pages.find((p) => `${p.th} ${p.en}`.toLowerCase().includes(s));
      };
      const go = () => {
        const hit = find(qs.value);
        if (hit) window.location.assign(hit.href);
        else toast(`ไม่พบเมนูที่ตรงกับ "${qs.value.trim()}" ในสิทธิ์ของบัญชีนี้`);
      };
      qsForm.addEventListener('submit', (e) => { e.preventDefault(); go(); });
      qs.addEventListener('change', () => { if (pages.some((p) => p.th === qs.value)) go(); });
    }

    const logout = document.getElementById('logout-btn');
    if (logout) {
      logout.addEventListener('click', () => busy(logout, async () => {
        try { await api('/auth/logout', { method: 'POST' }); } catch { /* ออกจากหน้าเสมอแม้ session หมดอายุแล้ว */ }
        window.location.assign('/login');
      }));
    }
  });

  return { api, ApiError, el, perms, can: (p) => Boolean(perms[p]), fmtNumber, fmtBaht, fmtDate, todayISO, pill, avatar, personCell, AVATAR_FALLBACK, PROJECT_STATUS,
    EMPLOYEE_STATUS, EMPLOYMENT_TYPE, toast, showError, busy, debounce, fillSelect, nextCode, setupDialog, payslipView, fmtPeriod, formDialog, lineTotal, percentOf, table, setupTabs, fmtDateTime, stat, btn, viewDialog, linesDialog, icon, iconFor };
})();
