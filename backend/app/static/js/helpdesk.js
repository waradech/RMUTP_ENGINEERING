/* Helpdesk: /helpdesk/tickets (+comments, PATCH, close) — ใช้ฟังก์ชัน ticketView ร่วมกับ Customer Portal */
'use strict';

const HD = (() => {
  const { el, pill, fmtDateTime } = RE;
  const STATUS = { OPEN: ['เปิดใหม่', 'pill pill-dotted'], IN_PROGRESS: ['กำลังดำเนินการ', 'pill pill-strong'], WAITING: ['รอผู้แจ้ง', 'pill pill-dashed'],
    RESOLVED: ['แก้ไขแล้ว', 'pill pill-solid'], CLOSED: ['ปิดแล้ว', 'pill pill-muted'] };
  const PRIORITY = { URGENT: 'ด่วนมาก', HIGH: 'สูง', MEDIUM: 'ปานกลาง', LOW: 'ต่ำ' };
  const comments = (t) => el('div', { class: 'stack' }, t.comments.length ? t.comments.map((c) => el('article', { class: `comment${c.is_internal ? ' is-internal' : ''}${c.from_customer ? ' is-customer' : ''}` },
    el('span', { class: 'muted small', text: `${fmtDateTime(c.created_at)} · ${c.author_name}${c.is_internal ? ' · บันทึกภายใน' : ''}${c.status_change_to ? ` · สถานะ → ${STATUS[c.status_change_to][0]}` : ''}` }),
    el('span', { class: 'comment-body', text: c.comment_text }))) : [el('p', { class: 'muted', text: 'ยังไม่มีความเห็น' })]);
  return { STATUS, PRIORITY, comments, statusPill: (s) => pill(STATUS, s) };
})();

document.addEventListener('DOMContentLoaded', () => {
  if (!document.getElementById('hd-table')) return;
  const { api, el, fmtNumber, fmtDateTime, toast, table, btn, stat, viewDialog, formDialog, busy, showError } = RE;
  let staff = false; let agents = [];

  async function load() {
    const p = new URLSearchParams();
    const s = document.getElementById('hd-status').value; const sc = document.getElementById('hd-scope').value;
    if (s) p.set('status', s); if (sc !== 'auto') p.set('scope', sc);
    const d = await api(`/helpdesk/tickets?${p}`);
    staff = d.is_staff; agents = d.agents;
    document.getElementById('hd-scope-field').hidden = !staff;
    document.getElementById('hd-stats').replaceChildren(...['OPEN', 'IN_PROGRESS', 'WAITING', 'RESOLVED'].map((k) => stat(HD.STATUS[k][0], fmtNumber(d.counts[k] || 0))));
    document.getElementById('hd-table').replaceChildren(table([{ label: 'เลขที่', cls: 'mono', key: 'ticket_no' }, { label: 'เรื่อง', key: 'subject' },
      { label: 'ผู้แจ้ง', render: (t) => (t.customer_name ? `${t.reporter_name} (ลูกค้า)` : t.reporter_name) }, { label: 'ประเภท', key: 'category' },
      { label: 'ความสำคัญ', render: (t) => HD.PRIORITY[t.priority] }, { label: 'ผู้รับผิดชอบ', key: 'assignee_name' }, { label: 'เปิดเมื่อ', render: (t) => fmtDateTime(t.opened_at) },
      { label: 'สถานะ', render: (t) => HD.statusPill(t.status) }, { label: '', render: (t) => btn('ดู', 'btn-secondary', () => open(t.ticket_id)) }], d.tickets, { empty: 'ไม่มีตั๋ว' }));
  }

  async function open(id) {
    const t = await api(`/helpdesk/tickets/${id}`);
    const err = () => document.getElementById('vd-error');
    const text = el('textarea', { maxlength: 8000, 'aria-label': 'ความเห็น' });
    const internal = el('input', { type: 'checkbox', id: 'hd-internal' });
    const statusSel = el('select', { 'aria-label': 'เปลี่ยนสถานะ' }, el('option', { value: '', text: '— ไม่เปลี่ยนสถานะ —' }), Object.entries(HD.STATUS).map(([k, [l]]) => el('option', { value: k, text: l })));
    const closed = t.status === 'CLOSED';
    const form = closed ? el('p', { class: 'info-line', text: 'ตั๋วปิดแล้ว' }) : el('div', { class: 'stack' }, el('div', { class: 'field' }, el('label', { text: 'เพิ่มความเห็น' }), text),
      staff ? el('div', { class: 'toolbar' }, el('label', {}, internal, ' บันทึกภายใน (ผู้แจ้งไม่เห็น)'), el('div', { class: 'field' }, el('label', { text: 'สถานะ' }), statusSel)) : null,
      el('div', { class: 'row-actions' }, btn('ส่งความเห็น', 'btn-primary', (e) => {
        if (!text.value.trim()) { showError(err(), new Error('พิมพ์ความเห็นก่อน')); return; }
        busy(e.currentTarget, async () => {
          try {
            await api(`/helpdesk/tickets/${id}/comments`, { method: 'POST', body: { comment_text: text.value.trim(), is_internal: staff && internal.checked, status_change_to: staff && statusSel.value ? statusSel.value : null } });
            toast('บันทึกความเห็นแล้ว'); load(); open(id);
          } catch (x) { showError(err(), x); }
        });
      })));
    const agentSel = el('select', { 'aria-label': 'ผู้รับผิดชอบ' }, el('option', { value: '', text: '— ยังไม่มอบหมาย —' }), agents.map((a) => el('option', { value: a.emp_id, text: a.full_name, selected: a.emp_id === t.assignee_emp_id })));
    viewDialog({ meta: `${t.ticket_no} · ${t.category} · ${HD.PRIORITY[t.priority]}`, title: t.subject,
      sub: [HD.statusPill(t.status), ` ผู้แจ้ง ${t.reporter_name}${t.customer_name ? ` (${t.customer_name})` : ''} · เปิด ${fmtDateTime(t.opened_at)}${t.project_id ? ` · ${t.project_id}` : ''}`],
      body: [el('p', { class: 'ann-body', text: t.description }), el('h3', { text: 'ความเห็นและความคืบหน้า' }), HD.comments(t), form,
        staff && !closed ? el('div', { class: 'toolbar' }, el('div', { class: 'field field-grow' }, el('label', { text: 'มอบหมายให้' }), agentSel),
          btn('บันทึกผู้รับผิดชอบ', 'btn-secondary', (e) => busy(e.currentTarget, async () => {
            try { await api(`/helpdesk/tickets/${id}`, { method: 'PATCH', body: { assignee_emp_id: agentSel.value || null } }); toast('มอบหมายแล้ว'); load(); open(id); } catch (x) { showError(err(), x); }
          }))) : null],
      actions: [t.status === 'RESOLVED' && !staff ? btn('ยืนยันปิดตั๋ว', 'btn-primary', (e) => busy(e.currentTarget, async () => {
        try { await api(`/helpdesk/tickets/${id}/close`, { method: 'POST' }); toast('ปิดตั๋วแล้ว'); load(); open(id); } catch (x) { showError(err(), x); }
      })) : null] });
  }

  function createForm() {
    formDialog({ title: 'แจ้งปัญหา', fields: [{ name: 'subject', label: 'หัวข้อ', required: true, span: true, maxlength: 250 },
      { name: 'category', label: 'ประเภทปัญหา', type: 'select', options: [['SOFTWARE', 'ซอฟต์แวร์'], ['HARDWARE', 'ฮาร์ดแวร์'], ['NETWORK', 'เครือข่าย'], ['ACCOUNT', 'บัญชีผู้ใช้'], ['OTHER', 'อื่น ๆ']] },
      { name: 'priority', label: 'ความสำคัญ', type: 'select', options: Object.entries(HD.PRIORITY).reverse(), value: 'MEDIUM' },
      { name: 'ticket_type', label: 'ชนิด', type: 'select', options: [['INCIDENT', 'แจ้งปัญหา'], ['REQUEST', 'ขอใช้บริการ'], ['QUESTION', 'สอบถาม']] },
      { name: 'description', label: 'รายละเอียด', type: 'textarea', required: true, span: true, max: 8000 }],
    onSubmit: async (v) => { const t = await api('/helpdesk/tickets', { method: 'POST', body: v }); toast(`เปิดตั๋ว ${t.ticket_no} แล้ว`); load(); } });
  }

  ['hd-status', 'hd-scope'].forEach((id) => document.getElementById(id).addEventListener('change', load));
  if (RE.can('helpdesk:create')) document.getElementById('hd-actions').replaceChildren(btn('แจ้งปัญหา', 'btn-primary', createForm));
  const tk = new URLSearchParams(window.location.search).get('ticket');
  load().then(() => { if (tk && /^[0-9]+$/.test(tk)) return open(tk); return null; }).catch((err) => toast(err.message));
});
