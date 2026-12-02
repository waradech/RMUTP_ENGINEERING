"""CRM & งานขาย: ลูกค้า ผู้ติดต่อ ประวัติ Leads Pipeline ใบเสนอราคา (Decimal + ROUND_HALF_UP + Workflow) และสัญญา"""
from decimal import Decimal

import pytest

from app.routers.crm import line_total, quote_totals, weighted

ITEMS = [{'service_id': 2, 'description': 'ทดสอบระบบ', 'quantity': '2.5'},                     # 2.5 x 8,333 = 20,832.5 -> 20,833
         {'description': 'ค่าเดินทาง', 'quantity': '0.5', 'unit_price': '1'}]                   # 0.5 -> 1


# ---------------- การคำนวณ (unit) ----------------
@pytest.mark.parametrize('qty, price, total', [('2.5', 8333, 20833), ('0.5', 1, 1), ('0.49', 1, 0), ('3', 12000, 36000), ('1.01', 99, 100), ('0.01', 50, 1)])
def test_line_total_round_half_up(qty, price, total):
    assert line_total(Decimal(qty), price) == total


def test_quote_totals_and_vat():
    t = quote_totals([{'quantity': Decimal('2.5'), 'unit_price': 8333}, {'quantity': Decimal('0.5'), 'unit_price': 1}], Decimal(7))
    assert t == {'subtotal': 20834, 'vat_rate_pct': Decimal(7), 'vat_amount': 1458, 'total_amount': 22292}      # 20834 x 7% = 1458.38
    assert quote_totals([{'quantity': Decimal(1), 'unit_price': 50}], Decimal(7))['vat_amount'] == 4               # 3.5 -> 4
    assert weighted(1_000_005, 50) == 500_003 and weighted(0, 90) == 0


# ---------------- ลูกค้า / ผู้ติดต่อ / ประวัติ ----------------
def test_customer_crud_and_codes(client, u2, set2):
    r = client.post('/crm/customers', headers=u2['sales'], json={'company_name': 'บริษัท ใหม่ จำกัด (สมมติ)', 'email': 'a@b.test'})
    assert r.status_code == 201 and r.json()['customer_code'] == 'C003' and r.json()['status'] == 'PROSPECT'
    cid = r.json()['customer_id']
    assert client.patch(f'/crm/customers/{cid}', headers=u2['sales'], json={'status': 'ACTIVE'}).json()['status'] == 'ACTIVE'
    assert client.patch(f'/crm/customers/{cid}', headers=u2['sales'], json={'company_name': None}).status_code == 422
    assert client.post('/crm/customers', headers=u2['sales'], json={'company_name': 'x', 'email': 'not-mail'}).status_code == 422
    assert client.post('/crm/customers', headers=u2['acct'], json={'company_name': 'x'}).status_code == 403          # crm:view อย่างเดียว
    assert set2.execute("SELECT count(*) AS n FROM audit_logs WHERE entity_table = 'customers'").fetchone()['n'] == 2
    found = client.get('/crm/customers', headers=u2['acct'], params={'q': 'ใหม่'}).json()
    assert [c['customer_code'] for c in found] == ['C003']
    assert client.get('/crm/customers', headers=u2['acct'], params={'q': "%' OR '1'='1"}).json() == []


def test_contacts_primary_and_soft_delete(client, u2, set2):
    a = client.post('/crm/customers/1/contacts', headers=u2['sales'], json={'full_name': 'คุณเอ', 'is_primary': True}).json()
    b = client.post('/crm/customers/1/contacts', headers=u2['sales'], json={'full_name': 'คุณบี', 'is_primary': True}).json()
    prim = set2.execute("SELECT contact_id FROM customer_contacts WHERE customer_id = 1 AND is_primary").fetchall()
    assert prim == [{'contact_id': b['contact_id']}]                                              # ผู้ติดต่อหลักมีได้คนเดียว
    assert client.delete(f"/crm/contacts/{a['contact_id']}", headers=u2['sales']).status_code == 403          # ไม่มี crm:delete
    assert client.delete(f"/crm/contacts/{a['contact_id']}", headers=u2['salesmgr']).status_code == 204
    assert set2.execute("SELECT deleted_at IS NOT NULL AS d FROM customer_contacts WHERE contact_id = %s", (a['contact_id'],)).fetchone()['d']
    detail = client.get('/crm/customers/1', headers=u2['acct']).json()
    assert [c['full_name'] for c in detail['contacts']] == ['คุณบี']
    assert client.patch(f"/crm/contacts/{a['contact_id']}", headers=u2['sales'], json={'job_title': 'x'}).status_code == 404


def test_interactions(client, u2, set2):
    other = client.post('/crm/customers/2/contacts', headers=u2['sales'], json={'full_name': 'ของลูกค้าอื่น'}).json()['contact_id']
    ok = client.post('/crm/customers/1/interactions', headers=u2['sales'], json={'interaction_type': 'CALL', 'subject': 'ติดตามใบเสนอราคา'})
    assert ok.status_code == 201 and ok.json()['emp_id'] == 'E011'
    assert client.post('/crm/customers/1/interactions', headers=u2['sales'],
                       json={'interaction_type': 'CALL', 'subject': 'x', 'contact_id': other}).status_code == 422
    assert client.post('/crm/customers/1/interactions', headers=u2['sales'],
                       json={'interaction_type': 'MEETING', 'subject': 'x', 'interacted_at': '2026-12-31T10:00:00+07:00'}).status_code == 422
    assert client.post('/crm/customers/1/interactions', headers=u2['sales'], json={'interaction_type': 'FAX', 'subject': 'x'}).status_code == 422
    assert client.get('/crm/customers/1', headers=u2['acct']).json()['interactions'][0]['subject'] == 'ติดตามใบเสนอราคา'


# ---------------- Leads / Pipeline ----------------
def test_lead_flow_and_conversion(client, u2, set2):
    lead = client.post('/crm/leads', headers=u2['sales'], json={'company_name': 'บริษัท ลีด จำกัด (สมมติ)', 'contact_name': 'คุณลีด', 'source': 'งานสัมมนา'}).json()
    lid = lead['lead_id']
    assert lead['owner_emp_id'] == 'E011' and lead['status'] == 'NEW'
    assert client.post(f'/crm/leads/{lid}/convert', headers=u2['sales'], json={'title': 'x'}).status_code == 409        # ยังไม่ QUALIFIED
    assert client.patch(f'/crm/leads/{lid}', headers=u2['sales'], json={'status': 'QUALIFIED'}).status_code == 200
    assert client.patch(f'/crm/leads/{lid}', headers=u2['sales'], json={'status': 'NEW'}).status_code == 409
    r = client.post(f'/crm/leads/{lid}/convert', headers=u2['sales'], json={'title': 'ระบบ ERP', 'expected_value': '1000000.5', 'probability_pct': 30})
    assert r.status_code == 201 and r.json()['lead']['status'] == 'CONVERTED'
    cust = client.get(f"/crm/customers/{r.json()['customer_id']}", headers=u2['sales']).json()
    assert cust['company_name'] == 'บริษัท ลีด จำกัด (สมมติ)' and cust['contacts'][0]['full_name'] == 'คุณลีด' and cust['contacts'][0]['is_primary']
    assert cust['opportunities'][0]['expected_value'] == 1000001 and cust['opportunities'][0]['stage'] == 'QUALIFICATION'
    assert client.patch(f'/crm/leads/{lid}', headers=u2['sales'], json={'status': 'LOST'}).status_code == 409           # สิ้นสุดแล้ว


def test_pipeline_weighted_values_and_closing(client, u2):
    a = client.post('/crm/opportunities', headers=u2['sales'], json={'customer_id': 1, 'title': 'A', 'expected_value': '1000000', 'probability_pct': 25}).json()
    client.post('/crm/opportunities', headers=u2['sales'], json={'customer_id': 2, 'title': 'B', 'stage': 'PROPOSAL', 'expected_value': '333333', 'probability_pct': 50})
    p = client.get('/crm/opportunities', headers=u2['acct']).json()
    assert (p['open_expected_value'], p['open_weighted_value']) == (1_333_333, 250_000 + 166_667)
    assert {s['stage']: s['count'] for s in p['stages']}['PROPOSAL'] == 1
    won = client.patch(f"/crm/opportunities/{a['opportunity_id']}", headers=u2['sales'], json={'stage': 'WON', 'probability_pct': 40}).json()
    assert (won['stage'], won['probability_pct'], won['weighted_value']) == ('WON', 100, 1_000_000)
    assert client.patch(f"/crm/opportunities/{a['opportunity_id']}", headers=u2['sales'], json={'stage': 'NEGOTIATION'}).status_code == 409
    assert client.post('/crm/opportunities', headers=u2['sales'], json={'customer_id': 1, 'title': 'C', 'stage': 'WON'}).status_code == 422


# ---------------- ใบเสนอราคา + Workflow ----------------
def create_quote(client, h, **kw):
    r = client.post('/crm/quotations', headers=h, json={'customer_id': 1, 'issue_date': '2026-11-30', 'valid_until': '2026-12-30', 'items': ITEMS, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_quotation_totals_and_numbering(client, u2, set2):
    q = create_quote(client, u2['sales'])
    assert q['quotation_no'] == 'QT-2026-001' and q['status'] == 'DRAFT' and q['editable']
    assert [i['unit_price'] for i in q['items']] == [8333, 1]                         # ราคาจาก services_catalog
    assert [i['line_total'] for i in q['items']] == [20833, 1]
    assert (q['subtotal'], q['vat_amount'], q['total_amount']) == (20834, 1458, 22292)
    assert create_quote(client, u2['sales'])['quotation_no'] == 'QT-2026-002'
    assert client.post('/crm/quotations', headers=u2['sales'], json={'customer_id': 1, 'issue_date': '2026-11-30', 'items': [{'description': 'x', 'quantity': '1'}]}).status_code == 422
    assert client.post('/crm/quotations', headers=u2['sales'], json={'customer_id': 1, 'issue_date': '2026-11-30', 'items': [{'description': 'x', 'quantity': '1.001', 'unit_price': 1}]}).status_code == 422
    assert client.post('/crm/quotations', headers=u2['sales'], json={'customer_id': 1, 'issue_date': '2026-11-30', 'items': []}).status_code == 422
    opp_other = client.post('/crm/opportunities', headers=u2['sales'], json={'customer_id': 2, 'title': 'ของลูกค้าอื่น'}).json()['opportunity_id']
    assert client.post('/crm/quotations', headers=u2['sales'], json={'customer_id': 1, 'issue_date': '2026-11-30', 'items': ITEMS, 'opportunity_id': opp_other}).status_code == 422


def test_quotation_approval_flow_to_contract(client, u2, set2):
    opp = client.post('/crm/opportunities', headers=u2['sales'], json={'customer_id': 1, 'title': 'ERP', 'expected_value': '20834', 'probability_pct': 50}).json()
    q = create_quote(client, u2['sales'], opportunity_id=opp['opportunity_id'])
    qid = q['quotation_id']
    s = client.post(f'/crm/quotations/{qid}/submit', headers=u2['sales']).json()
    assert (s['status'], s['approval_status'], s['editable']) == ('DRAFT', 'PENDING', False)
    assert client.put(f'/crm/quotations/{qid}', headers=u2['sales'], json={'customer_id': 1, 'issue_date': '2026-11-30', 'items': ITEMS}).status_code == 409
    assert client.post(f'/crm/quotations/{qid}/submit', headers=u2['sales']).status_code == 409
    inbox = client.get('/approvals/inbox', headers=u2['salesmgr']).json()
    assert [(r['entity_type'], r['amount']) for r in inbox] == [('quotations', 20834)]
    assert client.post(f"/approvals/{s['approval_request_id']}/actions", headers=u2['sales'], json={'action': 'APPROVE'}).status_code == 403
    client.post(f"/approvals/{s['approval_request_id']}/actions", headers=u2['salesmgr'], json={'action': 'APPROVE'})
    sent = client.get(f'/crm/quotations/{qid}', headers=u2['sales']).json()
    assert (sent['status'], sent['approval_status']) == ('SENT', 'APPROVED')              # อนุมัติแล้วเป็น SENT
    assert client.post('/crm/contracts', headers=u2['sales'], json={'customer_id': 1, 'quotation_id': qid, 'start_date': '2026-12-01'}).status_code == 409   # ยังไม่ ACCEPTED
    acc = client.post(f'/crm/quotations/{qid}/result', headers=u2['sales'], json={'status': 'ACCEPTED'}).json()
    assert acc['status'] == 'ACCEPTED'
    o = set2.execute("SELECT stage, probability_pct FROM opportunities WHERE opportunity_id = %s", (opp['opportunity_id'],)).fetchone()
    assert o == {'stage': 'WON', 'probability_pct': 100}
    assert client.post(f'/crm/quotations/{qid}/result', headers=u2['sales'], json={'status': 'REJECTED'}).status_code == 409
    k = client.post('/crm/contracts', headers=u2['sales'], json={'customer_id': 1, 'quotation_id': qid, 'project_id': 'P001', 'start_date': '2026-12-01'})
    assert k.status_code == 201 and (k.json()['contract_value'], k.json()['status'], k.json()['contract_no']) == (20834, 'DRAFT', 'CT-2026-001')
    kid = k.json()['contract_id']
    assert client.patch(f'/crm/contracts/{kid}', headers=u2['sales'], json={'status': 'COMPLETED'}).status_code == 409        # DRAFT -> COMPLETED ไม่ได้
    assert client.patch(f'/crm/contracts/{kid}', headers=u2['sales'], json={'contract_value': '25000.5'}).json()['contract_value'] == 25001
    assert client.patch(f'/crm/contracts/{kid}', headers=u2['sales'], json={'status': 'ACTIVE'}).json()['status'] == 'ACTIVE'
    assert client.patch(f'/crm/contracts/{kid}', headers=u2['sales'], json={'contract_value': '1'}).status_code == 409
    assert client.patch(f'/crm/contracts/{kid}', headers=u2['sales'], json={'status': 'TERMINATED'}).json()['status'] == 'TERMINATED'
    assert client.patch(f'/crm/contracts/{kid}', headers=u2['sales'], json={'status': 'ACTIVE'}).status_code == 409


def test_returned_quotation_can_be_edited_and_resubmitted(client, u2):
    q = create_quote(client, u2['sales'])
    rid = client.post(f"/crm/quotations/{q['quotation_id']}/submit", headers=u2['sales']).json()['approval_request_id']
    client.post(f'/approvals/{rid}/actions', headers=u2['salesmgr'], json={'action': 'RETURN', 'comment': 'ลดราคาบรรทัดที่ 2'})
    back = client.get(f"/crm/quotations/{q['quotation_id']}", headers=u2['sales']).json()
    assert (back['status'], back['approval_status'], back['editable']) == ('DRAFT', 'RETURNED', True)
    items = [{'description': 'พัฒนา', 'quantity': '1', 'unit_price': '10000'}]
    upd = client.put(f"/crm/quotations/{q['quotation_id']}", headers=u2['sales'], json={'customer_id': 1, 'issue_date': '2026-11-30', 'items': items}).json()
    assert (upd['subtotal'], upd['total_amount']) == (10000, 10700)
    again = client.post(f"/crm/quotations/{q['quotation_id']}/submit", headers=u2['sales']).json()
    assert again['approval_request_id'] == rid and again['approval_status'] == 'PENDING'


def test_self_approval_blocked_for_sales_manager(client, u2):
    q = create_quote(client, u2['salesmgr'])
    rid = client.post(f"/crm/quotations/{q['quotation_id']}/submit", headers=u2['salesmgr']).json()['approval_request_id']
    assert client.post(f'/approvals/{rid}/actions', headers=u2['salesmgr'], json={'action': 'APPROVE'}).status_code == 403


def test_contract_validation(client, u2):
    assert client.post('/crm/contracts', headers=u2['sales'], json={'customer_id': 1, 'start_date': '2026-12-01'}).status_code == 422          # ไม่มีมูลค่า
    assert client.post('/crm/contracts', headers=u2['sales'], json={'customer_id': 2, 'project_id': 'P001', 'contract_value': '1', 'start_date': '2026-12-01'}).status_code == 422
    assert client.post('/crm/contracts', headers=u2['sales'], json={'customer_id': 1, 'contract_value': '1', 'start_date': '2026-12-01', 'end_date': '2026-11-01'}).status_code == 422
    assert client.post('/crm/contracts', headers=u2['sales'], json={'customer_id': 1, 'contract_value': '1', 'start_date': '2026-12-01', 'status': 'COMPLETED'}).status_code == 422


@pytest.mark.parametrize('who', ['emp', 'dev', 'customer'])
def test_crm_requires_permission(client, u2, who):
    assert client.get('/crm/customers', headers=u2[who]).status_code == 403
    assert client.get('/crm/quotations', headers=u2[who]).status_code == 403


def test_crm_requires_login(client, set2):
    assert client.get('/crm/customers').status_code == 401
