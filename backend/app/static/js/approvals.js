/* Workflow อนุมัติกลาง: GET /approvals/inbox|mine|history|{id} · POST /approvals/{id}/actions */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const { api, el, fmtNumber, pill, busy, showError, toast, setupDialog } = RE;
  const REQ_STATUS = { PENDING: ['รออนุมัติ', 'pill pill-dotted'], APPROVED: ['อนุมัติแล้ว', 'pill pill-strong'], REJECTED: ['ไม่อนุมัติ', 'pill pill-solid'],
    RETURNED: ['ส่งกลับแก้ไข', 'pill pill-dashed'], CANCELLED: ['ยกเลิก', 'pill pill-muted'] };
  const ACTION_TH = { SUBMIT: 'ส่งคำขอ', APPROVE: 'อนุมัติ', REJECT: 'ไม่อนุมัติ', RETURN: 'ส่งกลับแก้ไข', CANCEL: 'ยกเลิก' };
  const STEP_TH = { DONE: 'ผ่านแล้ว', CURRENT: 'รอดำเนินการ', WAITING: 'ยังไม่ถึง', SKIPPED: 'ข้าม (ไม่มีหัวหน้างาน)', STOPPED: 'สิ้นสุด' };
  const dtFmt = new Intl.DateTimeFormat('th-TH', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Bangkok' });
  const fmtDT = (iso) => (iso ? dtFmt.format(new Date(iso)) : '–');
  const tbody = document.querySelector('#appr-table tbody');
  const dialog = document.getElementById('req-dialog');
  const form = document.getElementById('req-form');
  const errBox = document.getElementById('req-error');
  let view = 'inbox';
  let currentId = null;
  setupDialog(dialog);

  function row(r) {
    return el('tr', {},
      el('td', { class: 'mono', text: r.approval_request_id }), el('td', { text: r.workflow_name }), el('td', { text: r.title }),
      el('td', { class: 'num', text: r.amount === null || r.amount === undefined ? '–' : fmtNumber(r.amount) }),
      el('td', { text: r.requester_name }), el('td', { text: fmtDT(r.submitted_at) }),
      el('td', { text: r.status === 'PENDING' ? `${r.current_step_order}/${r.total_steps} · ${r.current_step_name || ''}` : '–' }),
      el('td', {}, pill(REQ_STATUS, r.status)),
      el('td', { class: 'col-actions' }, el('button', { class: `btn btn-sm ${r.can_act ? 'btn-primary' : 'btn-secondary'}`, type: 'button',
        text: r.can_act ? 'พิจารณา' : 'ดูรายละเอียด', onclick: () => openDetail(r.approval_request_id) })));
  }

  async function load() {
    tbody.replaceChildren(el('tr', {}, el('td', { colspan: '9', class: 'muted', text: 'กำลังโหลด…' })));
    try {
      const rows = await api(`/approvals/${view}`);
      if (view === 'inbox') document.getElementById('inbox-count').textContent = String(rows.length);
      tbody.replaceChildren(...(rows.length ? rows.map(row)
        : [el('tr', {}, el('td', { colspan: '9', class: 'muted', text: view === 'inbox' ? 'ไม่มีงานรออนุมัติ' : 'ไม่มีรายการ' }))]));
    } catch (err) { tbody.replaceChildren(el('tr', {}, el('td', { colspan: '9', text: err.message }))); }
  }

  function renderDetail(d) {
    document.getElementById('req-meta').textContent = `คำขอ #${d.approval_request_id} · ${d.workflow_name}`;
    document.getElementById('req-title').textContent = d.title;
    document.getElementById('req-sub').replaceChildren(`ผู้ขอ ${d.requester_name} · ส่งเมื่อ ${fmtDT(d.submitted_at)}`,
      d.amount !== null && d.amount !== undefined ? ` · ${fmtNumber(d.amount)} บาท` : '', ' · ', pill(REQ_STATUS, d.status));
    document.getElementById('req-steps').replaceChildren(...d.steps.map((s) => el('li', { class: `step is-${s.state.toLowerCase()}` },
      el('span', { text: `${s.step_order}. ${s.step_name}` }),
      el('small', { text: `${s.approver_type === 'ROLE' ? s.approver_role : s.approver_type === 'SUPERVISOR' ? 'หัวหน้างานของผู้ขอ' : 'ผู้ใช้ที่กำหนด'} · ${STEP_TH[s.state]}` }))));
    document.getElementById('req-actions').replaceChildren(...d.actions.map((a, i) => el('li', { class: i === d.actions.length - 1 ? 'is-latest' : '' },
      el('span', { class: 'when', text: `${fmtDT(a.acted_at)} · ขั้นที่ ${a.step_order}` }),
      el('span', { class: 'what', text: `${ACTION_TH[a.action] || a.action} โดย ${a.actor_name}` }),
      a.comment ? el('span', { class: 'muted small', text: ` · ${a.comment}` }) : null)));
    form.hidden = !d.can_act;
    document.getElementById('req-comment').value = '';
    showError(errBox, null);
  }

  async function openDetail(id) {
    currentId = id;
    history.replaceState(null, '', `?request=${encodeURIComponent(id)}`);
    try {
      renderDetail(await api(`/approvals/${encodeURIComponent(id)}`));
      if (!dialog.open) dialog.showModal();
    } catch (err) { toast(err.message); }
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const action = e.submitter ? e.submitter.value : 'APPROVE';
    const comment = document.getElementById('req-comment').value.trim();
    if (action !== 'APPROVE' && !comment) { showError(errBox, new Error('กรุณาระบุเหตุผลเมื่อไม่อนุมัติหรือส่งกลับแก้ไข')); return; }
    showError(errBox, null);
    busy(e.submitter, async () => {
      try {
        const d = await api(`/approvals/${currentId}/actions`, { method: 'POST', body: { action, comment: comment || null } });
        renderDetail(d);
        toast(`${ACTION_TH[action]}คำขอ #${currentId} แล้ว · สถานะ ${REQ_STATUS[d.status][0]}`);
        load();
      } catch (err) { showError(errBox, err); }
    });
  });
  dialog.addEventListener('close', () => history.replaceState(null, '', window.location.pathname));

  document.querySelectorAll('.tab[data-view]').forEach((tab) => tab.addEventListener('click', () => {
    view = tab.dataset.view;
    document.querySelectorAll('.tab[data-view]').forEach((t) => t.setAttribute('aria-selected', String(t === tab)));
    load();
  }));
  load();
  const initial = new URLSearchParams(window.location.search).get('request');
  if (initial && /^[0-9]{1,12}$/.test(initial)) openDetail(initial);
});
