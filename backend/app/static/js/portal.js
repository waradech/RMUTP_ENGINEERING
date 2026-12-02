/* Customer Portal: /portal/summary, projects, quotations (+respond), contracts, invoices, tickets (+comments, close), /notifications */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, fmtDate, fmtNumber, fmtDateTime, pill, toast, table, btn, stat, viewDialog, formDialog, busy, showError, setupTabs, PROJECT_STATUS } = RE;
  const Q_STATUS = { SENT: ['รอคุณพิจารณา', 'pill pill-dotted'], ACCEPTED: ['ยอมรับแล้ว', 'pill pill-strong'], REJECTED: ['ปฏิเสธแล้ว', 'pill pill-muted'], EXPIRED: ['หมดอายุ', 'pill pill-muted'] };
  const INV_STATUS = { ISSUED: ['รอชำระ', 'pill pill-dotted'], PARTIAL: ['ชำระบางส่วน', 'pill'], PAID: ['ชำระครบ', 'pill pill-strong'], OVERDUE: ['เกินกำหนด', 'pill pill-solid'], CANCELLED: ['ยกเลิก', 'pill pill-muted'] };
  const K_STATUS = { ACTIVE: ['มีผล', 'pill pill-strong'], COMPLETED: ['สิ้นสุดแล้ว', 'pill pill-muted'], TERMINATED: ['ยกเลิก', 'pill pill-muted'] };
  const MS_STATUS = { PENDING: ['รอดำเนินการ', 'pill pill-dotted'], DONE: ['เสร็จแล้ว', 'pill pill-strong'], LATE: ['ล่าช้า', 'pill pill-solid'] };
  const notifBox = document.getElementById('pt-notifs');
  let projects = [];

  async function loadSummary() {
    const s = await api('/portal/summary');
    document.getElementById('pt-code').textContent = s.company.customer_code;
    document.getElementById('pt-title').textContent = s.company.company_name;
    document.getElementById('pt-sub').textContent = [s.company.industry, s.company.phone, s.company.email].filter(Boolean).join(' · ');
    document.getElementById('pt-stats').replaceChildren(stat('โครงการ', `${fmtNumber(s.active_projects)}/${fmtNumber(s.projects)}`, 'กำลังดำเนินการ/ทั้งหมด'),
      stat('ใบเสนอราคารอพิจารณา', fmtNumber(s.quotations_waiting)), stat('สัญญาที่มีผล', fmtNumber(s.active_contracts)),
      stat('ยอดค้างชำระ (บาท)', fmtNumber(s.outstanding), s.overdue ? `เกินกำหนด ${s.overdue} ใบ` : ''), stat('คำร้องที่เปิดอยู่', fmtNumber(s.open_tickets)));
  }

  async function loadProjects() {
    const [ps, ks] = await Promise.all([api('/portal/projects'), api('/portal/contracts')]);
    projects = ps;
    const meter = (pct) => { const m = el('div', { class: 'meter', role: 'img', 'aria-label': `ความคืบหน้า ${pct}%` }, el('span')); m.firstChild.style.width = `${pct}%`; return m; };
    document.getElementById('pt-projects').replaceChildren(
      ...(ps.length ? ps.map((p) => el('section', { class: 'card' },
        el('div', { class: 'card-head' }, el('div', {}, el('span', { class: 'profile-id', text: p.project_id }), el('h3', { text: p.project_name }),
          el('p', { class: 'muted small', text: `${fmtDate(p.start_date)} – ${fmtDate(p.end_date)} · ผู้จัดการโครงการ ${p.manager_name || '–'}` })), pill(PROJECT_STATUS, p.status)),
        el('div', {}, el('span', { class: 'small', text: `ความคืบหน้า ${p.progress_pct}%` }), meter(p.progress_pct)),
        table([{ label: 'Milestone', key: 'milestone_name' }, { label: 'กำหนด', render: (m) => fmtDate(m.due_date) }, { label: 'เสร็จเมื่อ', render: (m) => fmtDate(m.completed_date) },
          { label: 'สถานะ', render: (m) => pill(MS_STATUS, m.status) }], p.milestones, { empty: 'ยังไม่มี Milestone' }))) : [el('p', { class: 'muted', text: 'ยังไม่มีโครงการ' })]),
      el('h3', { text: 'สัญญา' }),
      table([{ label: 'เลขที่', cls: 'mono', key: 'contract_no' }, { label: 'โครงการ', render: (k) => (k.project_id ? `${k.project_id} · ${k.project_name}` : '–') },
        { label: 'ระยะเวลา', render: (k) => `${fmtDate(k.start_date)} – ${fmtDate(k.end_date)}` }, { label: 'มูลค่า (บาท)', num: true, key: 'contract_value' },
        { label: 'สถานะ', render: (k) => pill(K_STATUS, k.status) }], ks, { empty: 'ยังไม่มีสัญญา' }));
  }

  async function loadQuotes() {
    const qs = await api('/portal/quotations');
    document.getElementById('pt-quotations').replaceChildren(table([{ label: 'เลขที่', cls: 'mono', key: 'quotation_no' }, { label: 'วันที่', render: (q) => fmtDate(q.issue_date) },
      { label: 'ใช้ได้ถึง', render: (q) => fmtDate(q.valid_until) }, { label: 'ก่อน VAT', num: true, key: 'subtotal' }, { label: 'รวม VAT', num: true, key: 'total_amount' },
      { label: 'สถานะ', render: (q) => pill(Q_STATUS, q.status) }, { label: '', render: (q) => btn(q.can_respond ? 'พิจารณา' : 'ดู', q.can_respond ? 'btn-primary' : 'btn-secondary', () => openQuote(q)) }],
    qs, { empty: 'ยังไม่มีใบเสนอราคา' }));
  }

  function openQuote(q) {
    const note = el('input', { maxlength: 500, 'aria-label': 'หมายเหตุถึงฝ่ายขาย', placeholder: 'หมายเหตุถึงฝ่ายขาย (ไม่บังคับ)' });
    const respond = (decision) => (e) => {
      if (!window.confirm(decision === 'ACCEPTED' ? `ยืนยันยอมรับใบเสนอราคา ${q.quotation_no} ยอด ${fmtNumber(q.total_amount)} บาท?` : `ยืนยันปฏิเสธ ${q.quotation_no}?`)) return;
      busy(e.currentTarget, async () => {
        try { await api(`/portal/quotations/${q.quotation_id}/respond`, { method: 'POST', body: { decision, note: note.value.trim() || null } }); toast('บันทึกคำตอบแล้ว'); document.getElementById('view-dialog').close(); refresh(); }
        catch (x) { showError(document.getElementById('vd-error'), x); refresh(); }
      });
    };
    viewDialog({ meta: `${q.quotation_no} · ออก ${fmtDate(q.issue_date)} · ใช้ได้ถึง ${fmtDate(q.valid_until)}`, title: 'ใบเสนอราคา', sub: pill(Q_STATUS, q.status),
      body: [table([{ label: 'รายการ', key: 'description' }, { label: 'จำนวน', num: true, key: 'quantity' }, { label: 'ราคา/หน่วย', num: true, key: 'unit_price' }, { label: 'รวม', num: true, key: 'line_total' }], q.items),
        el('dl', { class: 'totals' }, el('dt', { text: 'รวมก่อน VAT' }), el('dd', { text: fmtNumber(q.subtotal) }), el('dt', { text: 'VAT (จำลอง)' }), el('dd', { text: fmtNumber(q.vat_amount) }),
          el('dt', { class: 'grand', text: 'รวมทั้งสิ้น (บาท)' }), el('dd', { class: 'grand', text: fmtNumber(q.total_amount) })),
        q.can_respond ? el('div', { class: 'field' }, el('label', { text: 'หมายเหตุ' }), note) : null],
      actions: q.can_respond ? [btn('ปฏิเสธ', 'btn-ghost', respond('REJECTED')), btn('ยอมรับใบเสนอราคา', 'btn-primary', respond('ACCEPTED'))] : [] });
  }

  async function loadInvoices() {
    const d = await api('/portal/invoices');
    document.getElementById('pt-invoices').replaceChildren(
      el('p', { class: 'info-line', text: `ยอดค้างชำระรวม ${fmtNumber(d.outstanding)} บาท` }),
      table([{ label: 'เลขที่', cls: 'mono', key: 'invoice_no' }, { label: 'วันที่', render: (i) => fmtDate(i.issue_date) }, { label: 'ครบกำหนด', render: (i) => fmtDate(i.due_date) },
        { label: 'รายละเอียด', key: 'description' }, { label: 'ยอดรวม', num: true, key: 'total_amount' }, { label: 'ชำระแล้ว', num: true, key: 'received_amount' },
        { label: 'ค้างชำระ', num: true, key: 'outstanding_amount' },
        { label: 'สถานะ', render: (i) => [pill(INV_STATUS, i.status), i.is_overdue && i.status !== 'OVERDUE' ? el('span', { class: 'pill pill-solid', text: 'เกินกำหนด' }) : null] }],
      d.invoices, { empty: 'ยังไม่มีใบแจ้งหนี้' }),
      el('h3', { text: 'ใบเสร็จรับเงิน' }),
      table([{ label: 'เลขที่', cls: 'mono', key: 'receipt_no' }, { label: 'วันที่', render: (r) => fmtDate(r.received_date) }, { label: 'อ้างใบแจ้งหนี้', key: 'invoice_no' },
        { label: 'วิธีชำระ', key: 'method' }, { label: 'จำนวน', num: true, key: 'amount' }], d.receipts, { empty: 'ยังไม่มีใบเสร็จ' }));
  }

  async function loadTickets() {
    const ts = await api('/portal/tickets');
    document.getElementById('pt-tickets').replaceChildren(table([{ label: 'เลขที่', cls: 'mono', key: 'ticket_no' }, { label: 'เรื่อง', key: 'subject' },
      { label: 'ผู้แจ้ง', key: 'reporter_name' }, { label: 'เปิดเมื่อ', render: (t) => fmtDateTime(t.opened_at) }, { label: 'ผู้ดูแล', key: 'assignee_name' },
      { label: 'สถานะ', render: (t) => HD.statusPill(t.status) }, { label: '', render: (t) => btn('ดู/ตอบกลับ', 'btn-secondary', () => openTicket(t.ticket_id)) }], ts, { empty: 'ยังไม่มีคำร้อง' }));
  }

  async function openTicket(id) {
    const t = await api(`/portal/tickets/${id}`);
    const err = () => document.getElementById('vd-error');
    const text = el('textarea', { maxlength: 8000, 'aria-label': 'ข้อความตอบกลับ' });
    viewDialog({ meta: `${t.ticket_no} · ${HD.PRIORITY[t.priority]}`, title: t.subject, sub: [HD.statusPill(t.status), ` เปิด ${fmtDateTime(t.opened_at)}${t.project_id ? ` · ${t.project_id}` : ''}`],
      body: [el('p', { class: 'ann-body', text: t.description }), el('h3', { text: 'การติดต่อ' }), HD.comments(t),
        t.status === 'CLOSED' ? el('p', { class: 'info-line', text: 'คำร้องนี้ปิดแล้ว' }) : el('div', { class: 'field' }, el('label', { text: 'ตอบกลับ' }), text)],
      actions: t.status === 'CLOSED' ? [] : [
        t.status === 'RESOLVED' ? btn('ยืนยันปิดคำร้อง', 'btn-secondary', (e) => busy(e.currentTarget, async () => {
          try { await api(`/portal/tickets/${id}/close`, { method: 'POST' }); toast('ปิดคำร้องแล้ว'); refresh(); openTicket(id); } catch (x) { showError(err(), x); }
        })) : null,
        btn('ส่งข้อความ', 'btn-primary', (e) => {
          if (!text.value.trim()) { showError(err(), new Error('พิมพ์ข้อความก่อน')); return; }
          busy(e.currentTarget, async () => {
            try { await api(`/portal/tickets/${id}/comments`, { method: 'POST', body: { comment_text: text.value.trim() } }); toast('ส่งข้อความแล้ว'); refresh(); openTicket(id); } catch (x) { showError(err(), x); }
          });
        })] });
  }

  function ticketForm() {
    formDialog({ title: 'ส่งคำร้อง / เปิด Ticket', fields: [{ name: 'subject', label: 'หัวข้อ', required: true, span: true, maxlength: 250 },
      { name: 'project_id', label: 'โครงการที่เกี่ยวข้อง', type: 'select', options: [['', '— ไม่ระบุ —'], ...projects.map((p) => [p.project_id, `${p.project_id} · ${p.project_name}`])] },
      { name: 'priority', label: 'ความเร่งด่วน', type: 'select', options: [['LOW', 'ต่ำ'], ['MEDIUM', 'ปานกลาง'], ['HIGH', 'สูง'], ['URGENT', 'ด่วนมาก']], value: 'MEDIUM' },
      { name: 'description', label: 'รายละเอียด', type: 'textarea', required: true, span: true, max: 8000 }],
    onSubmit: async (v) => { const t = await api('/portal/tickets', { method: 'POST', body: v }); toast(`ส่งคำร้อง ${t.ticket_no} แล้ว`); refresh(); } });
  }

  async function loadOverview() {
    const [ts, qs] = await Promise.all([api('/portal/tickets'), api('/portal/quotations')]);
    const waiting = qs.filter((q) => q.can_respond);
    document.getElementById('pt-overview').replaceChildren(
      el('h3', { text: 'สิ่งที่รอคุณดำเนินการ' }),
      waiting.length ? el('ul', {}, waiting.map((q) => el('li', {}, `ใบเสนอราคา ${q.quotation_no} ยอด ${fmtNumber(q.total_amount)} บาท `, btn('พิจารณา', 'btn-primary', () => openQuote(q)))))
        : el('p', { class: 'muted', text: 'ไม่มีรายการที่รอคุณ' }),
      el('h3', { text: 'คำร้องล่าสุด' }),
      table([{ label: 'เลขที่', key: 'ticket_no' }, { label: 'เรื่อง', key: 'subject' }, { label: 'สถานะ', render: (t) => HD.statusPill(t.status) }], ts.slice(0, 5), { empty: 'ยังไม่มีคำร้อง' }));
  }

  async function refresh() {
    try { await Promise.all([loadSummary(), loadProjects(), loadQuotes(), loadInvoices(), loadTickets(), loadOverview(), NOTIF.render(notifBox, false)]); } catch (err) { toast(err.message); }
  }
  const pageTab = (document.body.dataset.page || '').replace(/^portal-?/, '');
  if (pageTab && !new URLSearchParams(window.location.search).get('tab')) history.replaceState(null, '', `?tab=${pageTab}`);
  setupTabs();
  document.getElementById('pt-new-ticket').addEventListener('click', ticketForm);
  document.getElementById('pt-read-all').addEventListener('click', () => NOTIF.readAll(notifBox, false).catch((err) => toast(err.message)));
  refresh();
  const tk = new URLSearchParams(window.location.search).get('ticket');
  if (tk && /^[0-9]+$/.test(tk)) openTicket(tk).catch(() => {});
});
