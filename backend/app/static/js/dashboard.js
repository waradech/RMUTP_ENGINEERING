/* Executive Dashboard: GET /dashboard/executive — กราฟ SVG เขียนเอง (ไม่ใช้ library) สีจาก CSS class ตามธีม Emerald */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, fmtNumber, toast, stat, fmtPeriod } = RE;
  const NS = 'http://www.w3.org/2000/svg';
  const MONTH = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.'];
  const PROJECT_TH = { PLANNING: 'วางแผน', ACTIVE: 'กำลังดำเนินการ', ON_HOLD: 'พักชั่วคราว', COMPLETED: 'เสร็จสิ้น', CANCELLED: 'ยกเลิก' };
  const STAGE_TH = { PROSPECT: 'เป้าหมาย', QUALIFICATION: 'คัดกรอง', PROPOSAL: 'เสนอราคา', NEGOTIATION: 'เจรจา', WON: 'ปิดได้', LOST: 'ไม่สำเร็จ' };
  const short = (n) => (Math.abs(n) >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : Math.abs(n) >= 1e3 ? `${Math.round(n / 1e3)}K` : String(n));

  function svg(w, h, label) {
    const s = document.createElementNS(NS, 'svg');
    s.setAttribute('viewBox', `0 0 ${w} ${h}`); s.setAttribute('class', 'chart'); s.setAttribute('role', 'img'); s.setAttribute('aria-label', label);
    s.add = (tag, attrs, text) => { const n = document.createElementNS(NS, tag); Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v)); if (text !== undefined) n.textContent = text; s.append(n); return n; };
    return s;
  }
  const legend = (items) => el('ul', { class: 'legend' }, items.map(([k, label]) => el('li', {}, el('i', { class: k }), label)));
  const tip = (node, text) => { const t = document.createElementNS(NS, 'title'); t.textContent = text; node.append(t); };

  // แท่งคู่ + เส้นกำไร
  function monthlyChart(rows) {
    const W = 760; const H = 240; const L = 52; const B = 28; const T = 12;
    const max = Math.max(1, ...rows.flatMap((r) => [r.revenue, r.expense]));
    const min = Math.min(0, ...rows.map((r) => r.profit));
    const y = (v) => T + (H - T - B) * (1 - (v - min) / (max - min));
    const s = svg(W, H, 'กราฟรายรับรายจ่ายรายเดือน');
    [0, 0.25, 0.5, 0.75, 1].forEach((f) => { const v = min + (max - min) * f; s.add('line', { class: 'c-axis', x1: L, x2: W - 6, y1: y(v), y2: y(v) }); s.add('text', { class: 'c-label', x: L - 6, y: y(v) + 4, 'text-anchor': 'end' }, short(Math.round(v))); });
    const slot = (W - L - 6) / 12; const bw = slot * 0.32;
    const pts = [];
    rows.forEach((r, i) => {
      const x = L + slot * i + slot * 0.15;
      const rv = s.add('rect', { class: 'c-s1', x, y: y(Math.max(r.revenue, 0)), width: bw, height: Math.max(0, y(0) - y(Math.max(r.revenue, 0))), rx: 2 });
      tip(rv, `${MONTH[i]} รายรับ ${fmtNumber(r.revenue)} บาท`);
      const ex = s.add('rect', { class: 'c-s2', x: x + bw + 2, y: y(Math.max(r.expense, 0)), width: bw, height: Math.max(0, y(0) - y(Math.max(r.expense, 0))), rx: 2 });
      tip(ex, `${MONTH[i]} รายจ่าย ${fmtNumber(r.expense)} บาท`);
      s.add('text', { class: 'c-label', x: x + bw, y: H - 8, 'text-anchor': 'middle' }, MONTH[i]);
      pts.push([x + bw + 1, y(r.profit)]);
    });
    s.add('polyline', { class: 'c-line', points: pts.map((p) => p.join(',')).join(' ') });
    pts.forEach(([px, py], i) => tip(s.add('circle', { class: 'c-dot', cx: px, cy: py, r: 3 }), `${MONTH[i]} กำไร ${fmtNumber(rows[i].profit)} บาท`));
    return [s, legend([['k1', 'รายรับ'], ['k2', 'รายจ่าย'], ['k3', 'กำไร (เส้น)']])];
  }

  // โดนัท
  function donut(items, label, center) {
    const total = items.reduce((a, b) => a + b.value, 0) || 1;
    const s = svg(200, 200, label);
    s.style.maxWidth = '240px';
    const cx = 100; const cy = 100; const R = 80; const r = 50;
    let a0 = -Math.PI / 2;
    items.forEach((it, i) => {
      const a1 = a0 + (2 * Math.PI * it.value) / total;
      const large = a1 - a0 > Math.PI ? 1 : 0;
      const p = (rad, ang) => [cx + rad * Math.cos(ang), cy + rad * Math.sin(ang)].join(' ');
      if (it.value > 0) {
        const d = it.value === total ? `M ${cx - R} ${cy} A ${R} ${R} 0 1 1 ${cx + R} ${cy} A ${R} ${R} 0 1 1 ${cx - R} ${cy} M ${cx - r} ${cy} A ${r} ${r} 0 1 0 ${cx + r} ${cy} A ${r} ${r} 0 1 0 ${cx - r} ${cy} Z`
          : `M ${p(R, a0)} A ${R} ${R} 0 ${large} 1 ${p(R, a1)} L ${p(r, a1)} A ${r} ${r} 0 ${large} 0 ${p(r, a0)} Z`;
        tip(s.add('path', { class: `c-s${(i % 5) + 1}`, d, 'fill-rule': 'evenodd' }), `${it.label}: ${fmtNumber(it.value)}`);
      }
      a0 = a1;
    });
    s.add('text', { class: 'c-value', x: cx, y: cy + 4, 'text-anchor': 'middle' }, center);
    return [s, legend(items.map((it, i) => [`k${(i % 5) + 1}`, `${it.label} ${fmtNumber(it.value)}`]))];
  }

  // แท่งแนวนอน (มี series รองได้)
  function hbars(items, label, { second, secondLabel, firstLabel, money } = {}) {
    const H = 24 * items.length + 16; const W = 420; const L = 128;
    const max = Math.max(1, ...items.map((i) => i.value));
    const s = svg(W, H, label);
    items.forEach((it, i) => {
      const y = 8 + i * 24;
      s.add('text', { class: 'c-label', x: L - 8, y: y + 13, 'text-anchor': 'end' }, it.label.length > 18 ? `${it.label.slice(0, 17)}…` : it.label);
      s.add('rect', { class: 'c-track', x: L, y, width: W - L - 62, height: 16, rx: 3 });
      tip(s.add('rect', { class: 'c-s1', x: L, y, width: ((W - L - 62) * it.value) / max, height: 16, rx: 3 }), `${it.label}: ${fmtNumber(it.value)}`);
      if (second) s.add('rect', { class: 'c-s3', x: L, y: y + 11, width: ((W - L - 62) * it[second]) / max, height: 5, rx: 2 });
      s.add('text', { class: 'c-value', x: W - 56, y: y + 13 }, money ? short(it.value) : fmtNumber(it.value));
    });
    return [s, second ? legend([['k1', firstLabel], ['k3', secondLabel]]) : null];
  }

  async function load(year) {
    const d = await api(`/dashboard/executive${year ? `?year=${year}` : ''}`);
    const k = d.kpi;
    document.getElementById('db-sub').textContent = `ปี ${d.year} · ข้อมูล ณ ${d.today}`;
    const profit = stat('กำไร(ขาดทุน)จำลอง', fmtNumber(k.profit));
    if (k.profit < 0) profit.querySelector('.stat-value').classList.add('is-negative');
    document.getElementById('db-kpi').replaceChildren(stat('รายรับ (บาท)', fmtNumber(k.revenue)), stat('รายจ่าย (บาท)', fmtNumber(k.expense)), profit,
      stat('เงินสด/เงินฝาก', fmtNumber(k.cash)), stat('ลูกหนี้คงค้าง', fmtNumber(k.ar_outstanding)), stat('เจ้าหนี้คงค้าง', fmtNumber(k.ap_outstanding)),
      stat('พนักงาน', fmtNumber(k.employees)), stat('โครงการที่ดำเนินการ', fmtNumber(k.active_projects), k.late_projects ? `ล่าช้า ${k.late_projects}` : 'ไม่มีโครงการล่าช้า'),
      stat('Pipeline เปิดอยู่', fmtNumber(k.open_pipeline)), stat('คำขอรออนุมัติ', fmtNumber(k.pending_approvals)));
    document.getElementById('ch-monthly').replaceChildren(...monthlyChart(d.monthly).filter(Boolean));
    document.getElementById('ch-projects').replaceChildren(...donut(d.projects.map((p) => ({ label: PROJECT_TH[p.status] || p.status, value: p.count })), 'สถานะโครงการ',
      `${d.projects.reduce((a, p) => a + p.count, 0)} โครงการ`).filter(Boolean));
    document.getElementById('ch-pipeline').replaceChildren(...hbars(d.pipeline.map((p) => ({ label: `${STAGE_TH[p.stage]} (${p.count})`, value: p.value, weighted: p.weighted })),
      'Sales pipeline', { second: 'weighted', firstLabel: 'มูลค่าคาดการณ์', secondLabel: 'ถ่วงน้ำหนักตามโอกาส', money: true }).filter(Boolean));
    const a = d.attendance;
    document.getElementById('c4').textContent = `การมาทำงาน (${a.month || '–'}) · OT ${fmtNumber(a.ot_minutes)} นาที`;
    document.getElementById('ch-attendance').replaceChildren(...donut([{ label: 'มาทำงาน', value: a.present }, { label: 'มาสาย', value: a.late }, { label: 'ลา', value: a.leave },
      { label: 'ขาดงาน', value: a.absent }], 'สถิติการมาทำงาน', `${fmtNumber(a.present + a.late + a.leave + a.absent)} วัน-คน`).filter(Boolean));
    document.getElementById('ch-headcount').replaceChildren(...hbars(d.headcount.map((h) => ({ label: h.department, value: h.employees })), 'พนักงานตามแผนก').filter(Boolean));
    document.getElementById('ch-leave').replaceChildren(...hbars(d.leave.map((l) => ({ label: l.leave_type, value: Number(l.days) })), 'วันลาตามประเภท').filter(Boolean));
    const p = d.payroll;
    document.getElementById('db-ops').replaceChildren(stat('มูลค่าคลังสินค้า (บาท)', fmtNumber(d.inventory.value), `${d.inventory.items} รายการ · ต่ำกว่าจุดสั่งซื้อ ${d.inventory.below_reorder}`),
      stat('ทรัพย์สิน (มูลค่าตามบัญชี)', fmtNumber(d.assets.book_value), `ราคาทุน ${fmtNumber(d.assets.cost)} · ${d.assets.count} รายการ · ซ่อม ${d.assets.under_repair}`),
      stat('เงินเดือนรอบล่าสุด (สุทธิ)', p ? fmtNumber(p.net) : '–', p ? `${fmtPeriod(p.period_year, p.period_month)} · ${p.employees} คน · ${p.status}` : ''),
      stat('Ticket ที่เปิดอยู่', fmtNumber(d.helpdesk.reduce((s, h) => s + h.open, 0)), d.helpdesk.map((h) => `${h.priority} ${h.open}`).join(' · ')));
  }

  const yearSel = document.getElementById('db-year');
  const y = Number(new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Bangkok', year: 'numeric' }).format(new Date()));
  [y - 1, y].forEach((v) => yearSel.append(el('option', { value: v, text: v })));
  yearSel.value = String(y);
  yearSel.addEventListener('change', () => load(yearSel.value).catch((err) => toast(err.message)));
  load(y).catch((err) => toast(err.message));
});
