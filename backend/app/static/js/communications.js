/* ศูนย์แจ้งเตือน + ประกาศ: /notifications (+read, read-all), /announcements — ใช้ notificationList ร่วมกับ Customer Portal */
'use strict';

const NOTIF = (() => {
  const { api, el, fmtDateTime, btn, toast } = RE;
  const TYPE_TH = { LEAVE: 'การลา', APPROVAL: 'อนุมัติ', TASK: 'งาน', PROJECT: 'โครงการ', HELPDESK: 'Helpdesk', ANNOUNCEMENT: 'ประกาศ', SYSTEM: 'ระบบ' };
  const safeLink = (u) => (typeof u === 'string' && u.startsWith('/app/') && !u.startsWith('//') ? u : null);
  function updateBadge(n) {
    const b = document.getElementById('notif-count');
    if (b) { b.textContent = n > 99 ? '99+' : String(n); b.hidden = !n; }
    const t = document.getElementById('cm-unread');
    if (t) t.textContent = String(n);
  }
  async function render(box, unreadOnly) {
    const d = await api(`/notifications${unreadOnly ? '?unread_only=true' : ''}`);
    updateBadge(d.unread);
    box.replaceChildren(...(d.notifications.length ? d.notifications.map((n) => {
      const link = safeLink(n.link_url);
      const markAndGo = (e) => {
        if (n.is_read) return;
        e.preventDefault();
        api(`/notifications/${n.notification_id}/read`, { method: 'POST' }).catch(() => {}).finally(() => { if (link) window.location.assign(link); else render(box, unreadOnly); });
      };
      return el('article', { class: `notif-item${n.is_read ? '' : ' is-unread'}` },
        el('span', { class: 'muted small', text: `${fmtDateTime(n.created_at)} · ${TYPE_TH[n.notif_type] || n.notif_type}${n.is_read ? ' · อ่านแล้ว' : ''}` }),
        link ? el('a', { href: link, text: n.title, onclick: markAndGo }) : el('strong', { text: n.title }),
        n.message ? el('span', { class: 'small', text: n.message }) : null,
        n.is_read ? null : el('div', {}, btn('ทำเครื่องหมายอ่านแล้ว', 'btn-ghost', async () => {
          try { await api(`/notifications/${n.notification_id}/read`, { method: 'POST' }); render(box, unreadOnly); } catch (err) { toast(err.message); }
        })));
    }) : [el('p', { class: 'muted', text: unreadOnly ? 'ไม่มีแจ้งเตือนที่ยังไม่อ่าน' : 'ยังไม่มีการแจ้งเตือน' })]));
    return d;
  }
  async function readAll(box, unreadOnly) {
    const r = await api('/notifications/read-all', { method: 'POST' });
    toast(`ทำเครื่องหมายอ่านแล้ว ${r.marked} รายการ`);
    return render(box, unreadOnly);
  }
  return { render, readAll };
})();

document.addEventListener('DOMContentLoaded', () => {
  const box = document.getElementById('cm-notifs');
  if (!box) return;
  const { api, el, can, fmtDateTime, toast, btn, formDialog, setupTabs } = RE;
  const unreadOnly = document.getElementById('cm-unread-only');
  const refreshNotifs = () => NOTIF.render(box, unreadOnly.checked).catch((err) => toast(err.message));

  async function loadAnns() {
    if (!can('announcement:view')) { document.getElementById('cm-anns').replaceChildren(el('p', { class: 'muted', text: 'บัญชีนี้ไม่มีสิทธิ์ดูประกาศ' })); return; }
    const rows = await api('/announcements');
    document.getElementById('cm-anns').replaceChildren(...(rows.length ? rows.map((a) => el('article', { class: `ann${a.is_pinned ? ' is-pinned' : ''}` },
      el('span', { class: 'muted small', text: `${fmtDateTime(a.published_at)} · ${a.published_by || '–'} · ${a.target_dept_name ? `เฉพาะ${a.target_dept_name}` : 'ทั้งบริษัท'}${a.is_pinned ? ' · ปักหมุด' : ''}${a.is_expired ? ' · หมดอายุแล้ว' : (a.expires_at ? ` · ถึง ${fmtDateTime(a.expires_at)}` : '')}` }),
      el('h3', { text: a.title }), el('p', { class: 'ann-body', text: a.body }))) : [el('p', { class: 'muted', text: 'ยังไม่มีประกาศ' })]));
  }

  function annForm() {
    api('/departments').catch(() => []).then((depts) => formDialog({ title: 'สร้างประกาศ', sub: 'ระบบส่งแจ้งเตือนให้พนักงานกลุ่มเป้าหมายอัตโนมัติ', fields: [
      { name: 'title', label: 'หัวข้อ', required: true, span: true, maxlength: 250 }, { name: 'body', label: 'เนื้อหา', type: 'textarea', required: true, span: true, max: 8000 },
      { name: 'target_dept_id', label: 'กลุ่มเป้าหมาย', type: 'select', int: true, options: [['', 'ทั้งบริษัท'], ...(depts || []).map((d) => [d.dept_id, d.dept_name])] },
      { name: 'expires_at', label: 'หมดอายุ (ไม่บังคับ)', type: 'date' }, { name: 'is_pinned', label: 'ปักหมุด', type: 'checkbox' }],
    onSubmit: async (v) => {
      if (v.expires_at) v.expires_at = `${v.expires_at}T23:59:59+07:00`;
      const r = await api('/announcements', { method: 'POST', body: v }); toast(`ประกาศแล้ว แจ้งเตือน ${r.notified} คน`); loadAnns();
    } }));
  }

  setupTabs();
  unreadOnly.addEventListener('change', refreshNotifs);
  document.getElementById('cm-actions').replaceChildren(btn('อ่านทั้งหมด', 'btn-secondary', () => NOTIF.readAll(box, unreadOnly.checked).catch((err) => toast(err.message))),
    can('announcement:create') ? btn('สร้างประกาศ', 'btn-primary', annForm) : null);
  refreshNotifs();
  loadAnns().catch((err) => toast(err.message));
});
