"""Helpdesk, ประกาศ/แจ้งเตือน และ Customer Portal (ความปลอดภัยข้ามลูกค้า)"""
import pytest


def ticket(client, h, **kw):
    r = client.post('/helpdesk/tickets', headers=h, json={'subject': 'เข้า VPN ไม่ได้', 'description': 'ขึ้น timeout ตั้งแต่เช้า', 'category': 'NETWORK', **kw})
    assert r.status_code == 201, r.text
    return r.json()


def notif_titles(db, username):
    return [r['title'] for r in db.execute("""SELECT n.title FROM notifications n JOIN users u USING (user_id) WHERE u.username = %s ORDER BY n.notification_id""",
                                           (username,)).fetchall()]


# ---------------- Helpdesk ----------------
def test_ticket_visibility_and_internal_notes(client, u3, set3):
    t = ticket(client, u3['emp'])
    assert t['ticket_no'].startswith('TK-') and t['status'] == 'OPEN' and t['customer_id'] is None
    tid = t['ticket_id']
    assert [x['ticket_id'] for x in client.get('/helpdesk/tickets', headers=u3['it']).json()['tickets']] == [tid]   # ทีมซัพพอร์ตเห็นทุกตั๋ว
    assert client.get('/helpdesk/tickets', headers=u3['dev']).json()['tickets'] == []                              # คนอื่นเห็นเฉพาะของตนเอง
    assert client.get(f'/helpdesk/tickets/{tid}', headers=u3['dev']).status_code == 404
    client.post(f'/helpdesk/tickets/{tid}/comments', headers=u3['it'], json={'comment_text': 'น่าจะเป็นใบรับรองหมดอายุ', 'is_internal': True})
    client.post(f'/helpdesk/tickets/{tid}/comments', headers=u3['it'], json={'comment_text': 'รบกวนส่งภาพหน้าจอ', 'status_change_to': 'WAITING'})
    mine = client.get(f'/helpdesk/tickets/{tid}', headers=u3['emp']).json()
    assert [c['comment_text'] for c in mine['comments']] == ['รบกวนส่งภาพหน้าจอ'] and mine['status'] == 'WAITING'
    assert len(client.get(f'/helpdesk/tickets/{tid}', headers=u3['it']).json()['comments']) == 2
    assert notif_titles(set3, 'emp_tester')[-1].startswith(f"ตั๋ว {t['ticket_no']}")
    assert client.post(f'/helpdesk/tickets/{tid}/comments', headers=u3['emp'], json={'comment_text': 'x', 'is_internal': True}).status_code == 403
    assert client.post(f'/helpdesk/tickets/{tid}/comments', headers=u3['emp'], json={'comment_text': 'x', 'status_change_to': 'CLOSED'}).status_code == 403
    assert client.post(f'/helpdesk/tickets/{tid}/comments', headers=u3['emp'], json={'comment_text': 'ส่งภาพแล้ว'}).json()['status'] == 'IN_PROGRESS'   # ตอบกลับ -> กลับเข้าคิว


def test_assign_resolve_close(client, u3, set3):
    tid = ticket(client, u3['emp'], priority='HIGH')['ticket_id']
    assert client.patch(f'/helpdesk/tickets/{tid}', headers=u3['emp'], json={'status': 'RESOLVED'}).status_code == 403
    assert client.patch(f'/helpdesk/tickets/{tid}', headers=u3['it'], json={'assignee_emp_id': 'E002'}).status_code == 422       # ไม่ใช่ทีมซัพพอร์ต
    a = client.patch(f'/helpdesk/tickets/{tid}', headers=u3['it'], json={'assignee_emp_id': 'E015'}).json()
    assert (a['assignee_name'], a['status']) == ('ไอที ทดสอบ', 'IN_PROGRESS')
    assert client.post(f'/helpdesk/tickets/{tid}/close', headers=u3['emp']).status_code == 409                                    # ยังไม่ RESOLVED
    r = client.patch(f'/helpdesk/tickets/{tid}', headers=u3['it'], json={'status': 'RESOLVED'}).json()
    assert r['status'] == 'RESOLVED' and r['resolved_at']
    back = client.patch(f'/helpdesk/tickets/{tid}', headers=u3['it'], json={'status': 'IN_PROGRESS'}).json()
    assert back['resolved_at'] is None                                                           # เปิดใหม่ล้างเวลาแก้ไข
    client.patch(f'/helpdesk/tickets/{tid}', headers=u3['it'], json={'status': 'RESOLVED'})
    assert client.post(f'/helpdesk/tickets/{tid}/close', headers=u3['dev']).status_code == 404
    c = client.post(f'/helpdesk/tickets/{tid}/close', headers=u3['emp']).json()
    assert c['status'] == 'CLOSED' and c['closed_at'] and c['resolved_at']
    assert client.post(f'/helpdesk/tickets/{tid}/comments', headers=u3['it'], json={'comment_text': 'x'}).status_code == 409
    assert client.patch(f'/helpdesk/tickets/{tid}', headers=u3['it'], json={'priority': 'LOW'}).status_code == 409
    assert set3.execute("SELECT count(*) AS n FROM audit_logs WHERE entity_table = 'support_tickets'").fetchone()['n'] >= 5


# ---------------- ประกาศ / แจ้งเตือน ----------------
def test_announcements_target_and_notify(client, u3, set3, clock):
    r = client.post('/announcements', headers=u3['hr'], json={'title': 'ซ้อมหนีไฟ', 'body': 'วันศุกร์ 15:00 น.', 'target_dept_id': 1, 'is_pinned': True})
    assert r.status_code == 201 and r.json()['notified'] >= 3
    dept1 = {x['username'] for x in set3.execute("""SELECT u.username FROM users u JOIN employees e USING (emp_id) WHERE e.dept_id = 1 AND e.status = 'ACTIVE'
                                                    AND u.is_active AND u.username <> 'hr_tester'""").fetchall()}
    got = {x['username'] for x in set3.execute("SELECT u.username FROM notifications n JOIN users u USING (user_id) WHERE n.notif_type = 'ANNOUNCEMENT'").fetchall()}
    assert got == dept1 and 'proc_tester' not in got and 'cust_tester' not in got                                       # proc อยู่แผนก 2
    client.post('/announcements', headers=u3['hr'], json={'title': 'ทั้งบริษัท', 'body': 'x', 'expires_at': '2026-12-31T00:00:00+07:00'})
    assert [a['title'] for a in client.get('/announcements', headers=u3['emp']).json()] == ['ซ้อมหนีไฟ', 'ทั้งบริษัท']        # ปักหมุดขึ้นก่อน
    assert [a['title'] for a in client.get('/announcements', headers=u3['proc']).json()] == ['ทั้งบริษัท']
    clock.set(2027, 1, 2)
    assert [a['title'] for a in client.get('/announcements', headers=u3['emp']).json()] == ['ซ้อมหนีไฟ']                      # หมดอายุแล้วไม่แสดง
    assert client.post('/announcements', headers=u3['emp'], json={'title': 'x', 'body': 'x'}).status_code == 403
    assert client.post('/announcements', headers=u3['hr'], json={'title': 'x', 'body': 'x', 'expires_at': '2026-01-01T00:00:00+07:00'}).status_code == 422


def test_notification_center(client, u3, set3):
    ticket(client, u3['emp'])
    tid = client.get('/helpdesk/tickets', headers=u3['emp']).json()['tickets'][0]['ticket_id']
    client.patch(f'/helpdesk/tickets/{tid}', headers=u3['it'], json={'status': 'WAITING'})
    client.post(f'/helpdesk/tickets/{tid}/comments', headers=u3['it'], json={'comment_text': 'ขอข้อมูลเพิ่ม'})
    d = client.get('/notifications', headers=u3['emp']).json()
    assert d['unread'] == 2 and client.get('/notifications/unread-count', headers=u3['emp']).json() == {'unread': 2}
    nid = d['notifications'][0]['notification_id']
    assert client.post(f'/notifications/{nid}/read', headers=u3['dev']).status_code == 404                 # ของคนอื่น
    one = client.post(f'/notifications/{nid}/read', headers=u3['emp']).json()
    assert one['is_read'] and one['read_at']
    assert client.get('/notifications/unread-count', headers=u3['emp']).json() == {'unread': 1}
    assert client.post('/notifications/read-all', headers=u3['emp']).json() == {'marked': 1, 'unread': 0}
    assert client.get('/notifications', headers=u3['emp'], params={'unread_only': 'true'}).json()['notifications'] == []
    assert client.get('/notifications').status_code == 401


# ---------------- Customer Portal ----------------
@pytest.fixture
def portal_data(set3):
    x = set3.execute
    x("INSERT INTO opportunities (customer_id, title, stage, expected_value, probability_pct) VALUES (1, 'ระบบ ERP เฟส 2', 'PROPOSAL', 120000, 60)")
    q1 = x("""INSERT INTO quotations (quotation_no, customer_id, issue_date, valid_until, status, created_by_emp_id, opportunity_id)
              VALUES ('QT-P-001', 1, '2026-11-20', '2026-12-31', 'SENT', 'E011',
                      (SELECT opportunity_id FROM opportunities LIMIT 1)) RETURNING quotation_id""").fetchone()['quotation_id']
    q_old = x("INSERT INTO quotations (quotation_no, customer_id, issue_date, valid_until, status) VALUES ('QT-P-002', 1, '2026-10-01', '2026-10-31', 'SENT') RETURNING quotation_id").fetchone()['quotation_id']
    q_draft = x("INSERT INTO quotations (quotation_no, customer_id, issue_date, status) VALUES ('QT-P-003', 1, '2026-11-25', 'DRAFT') RETURNING quotation_id").fetchone()['quotation_id']
    q_c2 = x("INSERT INTO quotations (quotation_no, customer_id, issue_date, status) VALUES ('QT-P-004', 2, '2026-11-25', 'SENT') RETURNING quotation_id").fetchone()['quotation_id']
    for q in (q1, q_old, q_draft, q_c2):
        x("INSERT INTO quotation_items (quotation_id, description, quantity, unit_price) VALUES (%s, 'พัฒนาระบบ', 10, 12000)", (q,))
    x("""INSERT INTO invoices (invoice_no, customer_id, project_id, issue_date, due_date, subtotal, vat_amount, total_amount, status) VALUES
         ('IV-P-1', 1, 'P001', '2026-10-01', '2026-10-31', 100000, 7000, 107000, 'ISSUED'), ('IV-P-2', 1, NULL, '2026-11-01', '2026-11-30', 1000, 70, 1070, 'DRAFT'),
         ('IV-P-3', 2, NULL, '2026-11-01', '2026-12-30', 5000, 350, 5350, 'ISSUED')""")
    x("""INSERT INTO contracts (contract_no, customer_id, project_id, start_date, contract_value, status) VALUES
         ('CT-P-1', 1, 'P001', '2026-01-01', 1500000, 'ACTIVE'), ('CT-P-2', 1, NULL, '2026-12-01', 10, 'DRAFT'), ('CT-P-3', 2, NULL, '2026-01-01', 99, 'ACTIVE')""")
    x("INSERT INTO milestones (project_id, milestone_name, due_date, status) VALUES ('P001', 'ส่งมอบเฟส 1', '2026-12-15', 'PENDING'), ('P004', 'ภายใน', '2026-12-15', 'PENDING')")
    return {'q1': q1, 'q_old': q_old, 'q_draft': q_draft, 'q_c2': q_c2}


def test_portal_shows_only_own_company(client, u3, portal_data):
    s = client.get('/portal/summary', headers=u3['cust'], params={'customer_id': 2}).json()       # พารามิเตอร์ปลอมถูกละเลย
    assert s['company']['customer_code'] == 'C001' and s['quotations_waiting'] == 2 and s['outstanding'] == 107000
    projects = client.get('/portal/projects', headers=u3['cust']).json()
    assert {p['project_id'] for p in projects} == {'P001', 'P002', 'P003'} and 'P004' not in str(projects)
    assert [m['milestone_name'] for m in next(p for p in projects if p['project_id'] == 'P001')['milestones']] == ['ส่งมอบเฟส 1']
    qs = client.get('/portal/quotations', headers=u3['cust']).json()
    assert sorted(q['quotation_no'] for q in qs) == ['QT-P-001', 'QT-P-002']                    # ไม่เห็นร่างและของลูกค้าอื่น
    q1 = next(q for q in qs if q['quotation_no'] == 'QT-P-001')
    assert (q1['subtotal'], q1['vat_amount'], q1['total_amount'], q1['can_respond']) == (120000, 8400, 128400, True)
    assert 'approval_status' not in q1 and 'created_by_emp_id' not in q1
    assert [k['contract_no'] for k in client.get('/portal/contracts', headers=u3['cust']).json()] == ['CT-P-1']
    inv = client.get('/portal/invoices', headers=u3['cust']).json()
    assert [i['invoice_no'] for i in inv['invoices']] == ['IV-P-1'] and inv['invoices'][0]['is_overdue'] is True
    c2 = client.get('/portal/invoices', headers=u3['cust2']).json()
    assert [i['invoice_no'] for i in c2['invoices']] == ['IV-P-3'] and [q['quotation_no'] for q in client.get('/portal/quotations', headers=u3['cust2']).json()] == ['QT-P-004']


def test_portal_quotation_response(client, u3, set3, portal_data):
    for qid in (portal_data['q_c2'], portal_data['q_draft'], 999999):
        assert client.post(f'/portal/quotations/{qid}/respond', headers=u3['cust'], json={'decision': 'ACCEPTED'}).status_code == 404
    r = client.post(f"/portal/quotations/{portal_data['q1']}/respond", headers=u3['cust'], json={'decision': 'ACCEPTED', 'note': 'เริ่มงานได้เลย'})
    assert r.status_code == 200 and r.json()['status'] == 'ACCEPTED'
    assert set3.execute("SELECT stage FROM opportunities WHERE opportunity_id = (SELECT opportunity_id FROM quotations WHERE quotation_id = %s)",
                        (portal_data['q1'],)).fetchone()['stage'] == 'WON'
    assert notif_titles(set3, 'sales_tester')[-1] == 'ลูกค้ายอมรับใบเสนอราคา QT-P-001'
    assert client.post(f"/portal/quotations/{portal_data['q1']}/respond", headers=u3['cust1b'], json={'decision': 'REJECTED'}).status_code == 409
    old = client.post(f"/portal/quotations/{portal_data['q_old']}/respond", headers=u3['cust'], json={'decision': 'ACCEPTED'})
    assert old.status_code == 409 and 'หมดอายุ' in old.text
    assert set3.execute("SELECT status FROM quotations WHERE quotation_id = %s", (portal_data['q_old'],)).fetchone()['status'] == 'EXPIRED'
    assert client.post(f"/portal/quotations/{portal_data['q1']}/respond", headers=u3['emp'], json={'decision': 'ACCEPTED'}).status_code == 403


def test_portal_tickets_isolated_by_company(client, u3, set3, portal_data):
    r = client.post('/portal/tickets', headers=u3['cust'], json={'subject': 'รายงานผิดพลาด', 'description': 'ยอดรวมไม่ตรง', 'project_id': 'P001'})
    assert r.status_code == 201 and r.json()['ticket_no'].startswith('TK-C-') and r.json()['customer_id'] == 1
    tid = r.json()['ticket_id']
    assert client.post('/portal/tickets', headers=u3['cust'], json={'subject': 'x', 'description': 'x', 'project_id': 'P004'}).status_code == 422   # โครงการของคนอื่น
    assert [t['ticket_id'] for t in client.get('/portal/tickets', headers=u3['cust1b']).json()] == [tid]                         # บริษัทเดียวกันเห็น
    assert client.get('/portal/tickets', headers=u3['cust2']).json() == []
    assert client.get(f'/portal/tickets/{tid}', headers=u3['cust2']).status_code == 404
    assert client.post(f'/portal/tickets/{tid}/comments', headers=u3['cust2'], json={'comment_text': 'x'}).status_code == 404
    client.post(f'/helpdesk/tickets/{tid}/comments', headers=u3['it'], json={'comment_text': 'บันทึกภายใน: ตรวจ log', 'is_internal': True})
    client.post(f'/helpdesk/tickets/{tid}/comments', headers=u3['it'], json={'comment_text': 'แก้ไขแล้ว', 'status_change_to': 'RESOLVED'})
    t = client.get(f'/portal/tickets/{tid}', headers=u3['cust']).json()
    assert [c['comment_text'] for c in t['comments']] == ['แก้ไขแล้ว'] and 'assignee_emp_id' not in t
    assert notif_titles(set3, 'cust_tester')[-1].startswith('ตั๋ว TK-C-')
    link = set3.execute("SELECT link_url FROM notifications n JOIN users u USING (user_id) WHERE u.username = 'cust_tester' ORDER BY notification_id DESC LIMIT 1").fetchone()['link_url']
    assert link == f'/app/portal-tickets?ticket={tid}'
    assert client.post(f'/portal/tickets/{tid}/close', headers=u3['cust2']).status_code == 404
    assert client.post(f'/portal/tickets/{tid}/close', headers=u3['cust1b']).json()['status'] == 'CLOSED'


@pytest.mark.parametrize('who, path', [('emp', '/portal/summary'), ('admin', '/portal/quotations'), ('cust', '/helpdesk/tickets'), ('cust', '/crm/quotations'),
                                       ('cust', '/finance/invoices'), ('cust', '/documents'), ('cust', '/announcements'), ('cust', '/inventory/items'),
                                       ('cust', '/admin/users'), ('cust', '/dashboard/executive'), ('cust', '/reports')])
def test_portal_and_internal_apis_are_separated(client, u3, who, path):
    assert client.get(path, headers=u3[who]).status_code == 403


def test_portal_pages(client, u3):
    from conftest import login_cookie
    login_cookie(client, 'cust_tester')
    for page in ('/app/portal', '/app/portal-projects', '/app/portal-quotations', '/app/portal-invoices', '/app/portal-tickets'):
        r = client.get(page)
        assert r.status_code == 200 and 'portal.js' in r.text and 'data-page="' + page[5:] + '"' in r.text, page
    assert client.get('/app/helpdesk', follow_redirects=False).headers['location'] == '/app/portal'
