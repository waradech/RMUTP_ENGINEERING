"""บัญชีและการเงิน: สมุดรายวัน (สมดุล, บัญชีลงรายการได้, ปีงบประมาณ, Reversal), AR (v_ar_balance), AP (v_ap_balance + Workflow PAYMENT), เบิกค่าใช้จ่าย"""
import psycopg
import pytest

LINES = [{'account_id': 5400, 'debit': '1500', 'description': 'ค่าคลาวด์'}, {'account_id': 1110, 'credit': '1500'}]


def jv(client, h, lines=None, entry_date='2026-11-15', description='ค่าซอฟต์แวร์เดือน พ.ย.'):
    return client.post('/finance/journals', headers=h, json={'entry_date': entry_date, 'description': description, 'lines': lines or LINES})


def lines_of(db, jid):
    return [(r['account_id'], r['debit'], r['credit']) for r in db.execute(
        "SELECT account_id, debit, credit FROM journal_lines WHERE journal_entry_id = %s ORDER BY journal_line_id", (jid,)).fetchall()]


# ---------------- สมุดรายวัน ----------------
def test_journal_draft_to_posted(client, u2, set2):
    r = jv(client, u2['acct'])
    assert r.status_code == 201, r.text
    j = r.json()
    assert (j['entry_no'], j['status'], j['is_balanced'], j['total_debit']) == ('JV-2026-0001', 'DRAFT', True, 1500)
    assert client.post(f"/finance/journals/{j['journal_entry_id']}/post", headers=u2['acct']).status_code == 403       # ไม่มี finance:approve
    p = client.post(f"/finance/journals/{j['journal_entry_id']}/post", headers=u2['finance']).json()
    assert p['status'] == 'POSTED' and p['posted_at']
    assert client.put(f"/finance/journals/{j['journal_entry_id']}", headers=u2['acct'], json={'entry_date': '2026-11-15', 'description': 'แก้', 'lines': LINES}).status_code == 409
    assert client.delete(f"/finance/journals/{j['journal_entry_id']}", headers=u2['acct']).status_code == 409
    assert client.post(f"/finance/journals/{j['journal_entry_id']}/post", headers=u2['finance']).status_code == 409
    assert [a['action'] for a in set2.execute("SELECT action FROM audit_logs WHERE entity_table = 'journal_entries' ORDER BY audit_id").fetchall()] == ['CREATE', 'POST']


def test_database_blocks_changes_to_posted_entries(client, u2, set2):
    jid = jv(client, u2['acct']).json()['journal_entry_id']
    client.post(f'/finance/journals/{jid}/post', headers=u2['finance'])
    for sql in ("UPDATE journal_entries SET description = 'แก้' WHERE journal_entry_id = %s", "DELETE FROM journal_lines WHERE journal_entry_id = %s",
                "UPDATE journal_lines SET debit = debit + 1 WHERE journal_entry_id = %s"):
        with pytest.raises(psycopg.errors.RaiseException), set2.transaction():
            set2.execute(sql, (jid,))


def test_unbalanced_draft_cannot_be_posted(client, u2, set2):
    r = jv(client, u2['acct'], lines=[{'account_id': 5400, 'debit': '1000'}, {'account_id': 1110, 'credit': '900'}])
    assert r.status_code == 201 and r.json()['is_balanced'] is False                    # ร่างไม่สมดุลบันทึกได้
    p = client.post(f"/finance/journals/{r.json()['journal_entry_id']}/post", headers=u2['finance'])
    assert p.status_code == 422 and p.json()['detail']['debit'] == 1000 and p.json()['detail']['credit'] == 900
    with pytest.raises(psycopg.errors.RaiseException), set2.transaction():          # trigger กันซ้ำอีกชั้น
        set2.execute("UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = %s", (r.json()['journal_entry_id'],))


@pytest.mark.parametrize('lines, text', [
    ([{'account_id': 1000, 'debit': '10'}, {'account_id': 1110, 'credit': '10'}], 'บัญชีคุม'),            # is_postable = FALSE
    ([{'account_id': 5400, 'debit': '10', 'credit': '10'}, {'account_id': 1110, 'credit': '10'}], 'อย่างใดอย่างหนึ่ง'),
    ([{'account_id': 5400, 'debit': '0'}, {'account_id': 1110, 'credit': '0'}], 'อย่างใดอย่างหนึ่ง'),
    ([{'account_id': 9999, 'debit': '10'}, {'account_id': 1110, 'credit': '10'}], 'ไม่พบบัญชี'),
    ([{'account_id': 5400, 'debit': '10', 'project_id': 'P999'}, {'account_id': 1110, 'credit': '10'}], 'ไม่พบโครงการ'),
])
def test_journal_line_validation(client, u2, lines, text):
    r = jv(client, u2['acct'], lines=lines)
    assert r.status_code == 422 and text in r.text


def test_database_rejects_non_postable_account(client, u2, set2):
    jid = jv(client, u2['acct']).json()['journal_entry_id']
    with pytest.raises(psycopg.errors.RaiseException), set2.transaction():
        set2.execute("INSERT INTO journal_lines (journal_entry_id, account_id, debit) VALUES (%s, 5000, 5)", (jid,))


def test_amounts_rounded_half_up(client, u2):
    j = jv(client, u2['acct'], lines=[{'account_id': 5400, 'debit': '100.5'}, {'account_id': 1110, 'credit': '100.50'}]).json()
    assert (j['total_debit'], j['total_credit']) == (101, 101)


def test_closed_fiscal_year_rejected(client, u2, set2):
    r = jv(client, u2['acct'], entry_date='2025-12-31')
    assert r.status_code == 409 and 'ปิดแล้ว' in r.text
    assert jv(client, u2['acct'], entry_date='2024-06-01').status_code == 422                  # ไม่มีปีงบประมาณ
    jid = jv(client, u2['acct']).json()['journal_entry_id']
    set2.execute("UPDATE journal_entries SET entry_date = '2025-06-30' WHERE journal_entry_id = %s", (jid,))
    assert client.post(f'/finance/journals/{jid}/post', headers=u2['finance']).status_code == 409
    with pytest.raises(psycopg.errors.RaiseException), set2.transaction():
        set2.execute("UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = %s", (jid,))


def test_creator_cannot_post_own_entry(client, u2):
    jid = jv(client, u2['finance']).json()['journal_entry_id']
    r = client.post(f'/finance/journals/{jid}/post', headers=u2['finance'])
    assert r.status_code == 403 and 'แบ่งแยกหน้าที่' in r.text
    assert client.post(f'/finance/journals/{jid}/post', headers=u2['ceo']).json()['status'] == 'POSTED'


def test_draft_edit_and_delete(client, u2, set2):
    jid = jv(client, u2['acct']).json()['journal_entry_id']
    new = [{'account_id': 5500, 'debit': '700'}, {'account_id': 1100, 'credit': '700'}]
    r = client.put(f'/finance/journals/{jid}', headers=u2['acct'], json={'entry_date': '2026-11-20', 'description': 'ค่าเดินทาง', 'lines': new})
    assert r.status_code == 200 and lines_of(set2, jid) == [(5500, 700, 0), (1100, 0, 700)]
    assert client.delete(f'/finance/journals/{jid}', headers=u2['acct']).status_code == 204
    assert set2.execute("SELECT count(*) AS n FROM journal_entries WHERE journal_entry_id = %s", (jid,)).fetchone()['n'] == 0


def test_reversal_is_exact_mirror(client, u2, set2):
    jid = jv(client, u2['acct'], lines=[{'account_id': 5400, 'debit': '1000', 'project_id': 'P001'}, {'account_id': 5500, 'debit': '200'},
                                         {'account_id': 1110, 'credit': '1200'}]).json()['journal_entry_id']
    client.post(f'/finance/journals/{jid}/post', headers=u2['finance'])
    assert client.post(f'/finance/journals/{jid}/reverse', headers=u2['acct'], json={'entry_date': '2026-11-30'}).status_code == 403
    assert client.post(f'/finance/journals/{jid}/reverse', headers=u2['finance'], json={'entry_date': '2026-11-01'}).status_code == 422   # ก่อนรายการเดิม
    r = client.post(f'/finance/journals/{jid}/reverse', headers=u2['finance'], json={'entry_date': '2026-11-30'})
    assert r.status_code == 201
    rev = r.json()
    assert (rev['source_type'], rev['status'], rev['reverses_entry_id']) == ('REVERSAL', 'POSTED', jid)
    assert lines_of(set2, rev['journal_entry_id']) == [(5400, 0, 1000), (5500, 0, 200), (1110, 1200, 0)]
    assert set2.execute("SELECT project_id FROM journal_lines WHERE journal_entry_id = %s AND account_id = 5400", (rev['journal_entry_id'],)).fetchone()['project_id'] == 'P001'
    assert client.post(f'/finance/journals/{jid}/reverse', headers=u2['finance'], json={'entry_date': '2026-11-30'}).status_code == 409      # กลับซ้ำไม่ได้
    assert client.post(f"/finance/journals/{rev['journal_entry_id']}/reverse", headers=u2['finance'], json={'entry_date': '2026-11-30'}).status_code == 409
    orig = client.get(f'/finance/journals/{jid}', headers=u2['acct']).json()
    assert orig['reversed_by_entry_no'] == rev['entry_no'] and orig['status'] == 'POSTED'
    tb = client.get('/finance/trial-balance', headers=u2['acct']).json()
    assert tb['balanced'] and tb['rows'] == []                                               # รายการเดิม + กลับรายการ = ศูนย์


def test_reversal_rules_in_database(client, u2, set2):
    jid = jv(client, u2['acct']).json()['journal_entry_id']
    client.post(f'/finance/journals/{jid}/post', headers=u2['finance'])
    uid = set2.execute("SELECT user_id FROM users WHERE username = 'finance_tester'").fetchone()['user_id']
    bad = set2.execute("""INSERT INTO journal_entries (entry_no, entry_date, description, source_type, reverses_entry_id, created_by_user_id)
                          VALUES ('JV-BAD', '2026-11-30', 'ไม่ใช่กระจก', 'REVERSAL', %s, %s) RETURNING journal_entry_id""", (jid, uid)).fetchone()['journal_entry_id']
    set2.execute("INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit) VALUES (%s, 1110, 1000, 0), (%s, 5400, 0, 1000)", (bad, bad))
    with pytest.raises(psycopg.errors.RaiseException), set2.transaction():
        set2.execute("UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = %s", (bad,))


def test_reversal_into_closed_year_rejected(client, u2, set2):
    jid = jv(client, u2['acct']).json()['journal_entry_id']
    client.post(f'/finance/journals/{jid}/post', headers=u2['finance'])
    set2.execute("UPDATE fiscal_years SET is_closed = TRUE WHERE year_no = 2026")
    assert client.post(f'/finance/journals/{jid}/reverse', headers=u2['finance'], json={'entry_date': '2026-12-01'}).status_code == 409
    assert client.post(f'/finance/journals/{jid}/reverse', headers=u2['finance'], json={'entry_date': '2027-01-02'}).status_code == 201


# ---------------- ลูกหนี้ (AR) ----------------
def invoice(client, h, **kw):
    r = client.post('/finance/invoices', headers=h, json={'customer_id': 1, 'project_id': 'P001', 'issue_date': '2026-11-01', 'due_date': '2026-11-30',
                                                          'subtotal': '100000', 'description': 'งวดที่ 1', **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_invoice_vat_issue_and_receipts(client, u2, set2):
    inv = invoice(client, u2['acct'], subtotal='1234.5')
    assert (inv['invoice_no'], inv['subtotal'], inv['vat_amount'], inv['total_amount'], inv['status']) == ('IV-2026-0001', 1235, 86, 1321, 'DRAFT')
    assert inv['outstanding_amount'] is None                                               # DRAFT ไม่อยู่ใน v_ar_balance
    assert client.post('/finance/receipts', headers=u2['acct'], json={'invoice_id': inv['invoice_id'], 'customer_id': 1, 'received_date': '2026-11-10',
                                                                      'amount': '100', 'method': 'TRANSFER'}).status_code == 409   # ยังไม่ออก
    issued = client.post(f"/finance/invoices/{inv['invoice_id']}/issue", headers=u2['acct'], json={'revenue_account_id': 4200}).json()
    assert issued['status'] == 'ISSUED' and issued['outstanding_amount'] == 1321 and issued['is_overdue'] is False
    je = issued['journals'][0]
    assert lines_of(set2, je['journal_entry_id']) == [(1200, 1321, 0), (4200, 0, 1235), (2200, 0, 86)]
    pay = lambda amt, **kw: client.post('/finance/receipts', headers=u2['acct'], json={'invoice_id': inv['invoice_id'], 'customer_id': 1, 'received_date': '2026-11-10',  # noqa: E731
                                                                                     'amount': amt, 'method': 'TRANSFER', **kw})
    over = pay('1322')
    assert over.status_code == 409 and over.json()['detail']['outstanding_amount'] == 1321
    assert pay('100', customer_id=2).status_code == 422                                   # ลูกค้าไม่ตรง
    assert pay('100', received_date='2026-10-01').status_code == 422                      # ก่อนวันออก
    first = pay('321')
    assert first.status_code == 201 and first.json()['receipt_no'] == 'RC-2026-0001'
    mid = client.get(f"/finance/invoices/{inv['invoice_id']}", headers=u2['acct']).json()
    assert (mid['status'], mid['received_amount'], mid['outstanding_amount']) == ('PARTIAL', 321, 1000)
    assert pay('1000').status_code == 201
    done = client.get(f"/finance/invoices/{inv['invoice_id']}", headers=u2['acct']).json()
    assert (done['status'], done['outstanding_amount']) == ('PAID', 0) and len(done['receipts']) == 2
    assert pay('1').status_code == 409
    assert client.post(f"/finance/invoices/{inv['invoice_id']}/cancel", headers=u2['finance']).status_code == 409    # มีรับเงินแล้ว
    assert client.get('/finance/trial-balance', headers=u2['acct']).json()['balanced']


def test_invoice_links_must_match_customer(client, u2, set2):
    assert client.post('/finance/invoices', headers=u2['acct'], json={'customer_id': 2, 'project_id': 'P001', 'issue_date': '2026-11-01',
                                                                      'due_date': '2026-11-30', 'subtotal': '1'}).status_code == 422
    assert client.post('/finance/invoices', headers=u2['acct'], json={'customer_id': 1, 'issue_date': '2026-11-30', 'due_date': '2026-11-01',
                                                                      'subtotal': '1'}).status_code == 422
    assert invoice(client, u2['acct'], vat_exempt=True)['vat_amount'] == 0


def test_cancel_issued_invoice_reverses_entry(client, u2, set2):
    inv = invoice(client, u2['acct'])
    client.post(f"/finance/invoices/{inv['invoice_id']}/issue", headers=u2['acct'])
    assert client.post(f"/finance/invoices/{inv['invoice_id']}/cancel", headers=u2['acct']).status_code == 403
    c = client.post(f"/finance/invoices/{inv['invoice_id']}/cancel", headers=u2['finance']).json()
    assert c['status'] == 'CANCELLED' and c['outstanding_amount'] is None
    rev = set2.execute("SELECT r.source_type, r.status FROM journal_entries r JOIN journal_entries o ON o.journal_entry_id = r.reverses_entry_id WHERE o.source_type = 'INVOICE'").fetchall()
    assert rev == [{'source_type': 'REVERSAL', 'status': 'POSTED'}]
    assert client.get('/finance/trial-balance', headers=u2['acct']).json()['rows'] == []


def test_receipt_without_invoice_goes_to_other_income(client, u2, set2):
    r = client.post('/finance/receipts', headers=u2['acct'], json={'customer_id': 2, 'received_date': '2026-11-20', 'amount': '5000', 'method': 'CASH'})
    assert r.status_code == 201 and r.json()['invoice_id'] is None
    jid = set2.execute("SELECT journal_entry_id FROM journal_entries WHERE source_type = 'RECEIPT'").fetchone()['journal_entry_id']
    assert lines_of(set2, jid) == [(1110, 5000, 0), (4900, 0, 5000)]
    assert client.post('/finance/receipts', headers=u2['acct'], json={'customer_id': 2, 'received_date': '2026-12-20', 'amount': '1', 'method': 'CASH'}).status_code == 422


# ---------------- เจ้าหนี้ (AP) + Workflow PAYMENT ----------------
def bill(client, h, **kw):
    r = client.post('/finance/bills', headers=h, json={'bill_no': 'S1-0001', 'supplier_id': 1, 'bill_date': '2026-11-05', 'due_date': '2026-12-05',
                                                       'amount': '10000', 'expense_account_id': 5400, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def outstanding(db, bill_id):
    return db.execute("SELECT outstanding_amount FROM v_ap_balance WHERE bill_id = %s", (bill_id,)).fetchone()['outstanding_amount']


def test_bill_and_voucher_approval_flow(client, u2, set2):
    b = bill(client, u2['acct'], po_id=1)
    assert (b['status'], b['outstanding_amount']) == ('OPEN', 10000)
    assert lines_of(set2, set2.execute("SELECT journal_entry_id FROM journal_entries WHERE source_type = 'PURCHASE'").fetchone()['journal_entry_id']) == [(5400, 10000, 0), (2100, 0, 10000)]
    v = client.post('/finance/payment-vouchers', headers=u2['acct'], json={'bill_id': b['bill_id'], 'pay_date': '2026-11-28', 'amount': '6000', 'method': 'TRANSFER'})
    assert v.status_code == 201 and v.json()['approval_status'] == 'PENDING' and v.json()['voucher_no'] == 'PV-2026-001'
    assert outstanding(set2, b['bill_id']) == 4000                                        # v_ap_balance นับใบที่รออนุมัติเป็นยอดผูกพัน
    over = client.post('/finance/payment-vouchers', headers=u2['acct'], json={'bill_id': b['bill_id'], 'pay_date': '2026-11-28', 'amount': '4001', 'method': 'TRANSFER'})
    assert over.status_code == 409
    rid = v.json()['approval_request_id']
    assert set2.execute("SELECT status FROM bills WHERE bill_id = %s", (b['bill_id'],)).fetchone()['status'] == 'OPEN'
    assert client.post(f'/approvals/{rid}/actions', headers=u2['ceo'], json={'action': 'APPROVE'}).status_code == 403     # ยังไม่ถึงขั้น CEO
    client.post(f'/approvals/{rid}/actions', headers=u2['finance'], json={'action': 'APPROVE'})
    assert set2.execute("SELECT count(*) AS n FROM journal_entries WHERE source_type = 'PAYMENT_VOUCHER'").fetchone()['n'] == 0
    assert client.post(f'/approvals/{rid}/actions', headers=u2['ceo'], json={'action': 'APPROVE'}).json()['status'] == 'APPROVED'
    je = set2.execute("SELECT journal_entry_id, status, entry_date::text FROM journal_entries WHERE source_type = 'PAYMENT_VOUCHER'").fetchone()
    assert je['status'] == 'POSTED' and je['entry_date'] == '2026-11-28' and lines_of(set2, je['journal_entry_id']) == [(2100, 6000, 0), (1110, 0, 6000)]
    assert set2.execute("SELECT status FROM bills WHERE bill_id = %s", (b['bill_id'],)).fetchone()['status'] == 'PARTIAL'
    v2 = client.post('/finance/payment-vouchers', headers=u2['acct'], json={'bill_id': b['bill_id'], 'pay_date': '2026-11-29', 'amount': '4000', 'method': 'CHEQUE'}).json()
    client.post(f"/approvals/{v2['approval_request_id']}/actions", headers=u2['finance'], json={'action': 'APPROVE'})
    client.post(f"/approvals/{v2['approval_request_id']}/actions", headers=u2['ceo'], json={'action': 'APPROVE'})
    assert set2.execute("SELECT status FROM bills WHERE bill_id = %s", (b['bill_id'],)).fetchone()['status'] == 'PAID'
    assert client.post('/finance/payment-vouchers', headers=u2['acct'], json={'bill_id': b['bill_id'], 'pay_date': '2026-11-29', 'amount': '1', 'method': 'CASH'}).status_code == 409
    assert client.get('/finance/trial-balance', headers=u2['acct']).json()['balanced']


def test_rejected_voucher_is_withdrawn(client, u2, set2):
    b = bill(client, u2['acct'])
    v = client.post('/finance/payment-vouchers', headers=u2['acct'], json={'bill_id': b['bill_id'], 'pay_date': '2026-11-28', 'amount': '10000', 'method': 'TRANSFER'}).json()
    assert outstanding(set2, b['bill_id']) == 0
    client.post(f"/approvals/{v['approval_request_id']}/actions", headers=u2['finance'], json={'action': 'REJECT', 'comment': 'ยอดไม่ตรงใบส่งของ'})
    assert outstanding(set2, b['bill_id']) == 10000                                        # คืนยอดคงค้าง
    assert set2.execute("SELECT count(*) AS n FROM payment_vouchers").fetchone()['n'] == 0
    log = set2.execute("SELECT old_data FROM audit_logs WHERE entity_table = 'payment_vouchers' AND action = 'DELETE'").fetchone()['old_data']
    assert log['voucher_no'] == v['voucher_no'] and log['amount'] == 10000
    assert set2.execute("SELECT status FROM approval_requests WHERE approval_request_id = %s", (v['approval_request_id'],)).fetchone()['status'] == 'REJECTED'
    assert set2.execute("SELECT count(*) AS n FROM journal_entries WHERE source_type = 'PAYMENT_VOUCHER'").fetchone()['n'] == 0


def test_returned_voucher_resubmit(client, u2, set2):
    b = bill(client, u2['acct'])
    v = client.post('/finance/payment-vouchers', headers=u2['acct'], json={'bill_id': b['bill_id'], 'pay_date': '2026-11-28', 'amount': '9000', 'method': 'TRANSFER'}).json()
    assert client.post(f"/finance/payment-vouchers/{v['voucher_id']}/resubmit", headers=u2['acct'],
                       json={'pay_date': '2026-11-28', 'amount': '1', 'method': 'CASH'}).status_code == 409      # ยังไม่ถูกส่งกลับ
    client.post(f"/approvals/{v['approval_request_id']}/actions", headers=u2['finance'], json={'action': 'RETURN', 'comment': 'แบ่งจ่าย'})
    assert client.post(f"/finance/payment-vouchers/{v['voucher_id']}/resubmit", headers=u2['acct'],
                       json={'pay_date': '2026-11-28', 'amount': '10001', 'method': 'TRANSFER'}).status_code == 409
    r = client.post(f"/finance/payment-vouchers/{v['voucher_id']}/resubmit", headers=u2['acct'], json={'pay_date': '2026-11-29', 'amount': '5000', 'method': 'TRANSFER'})
    assert r.status_code == 200 and (r.json()['amount'], r.json()['approval_status']) == (5000, 'PENDING')
    assert outstanding(set2, b['bill_id']) == 5000


def test_bill_validation(client, u2, set2):
    assert client.post('/finance/bills', headers=u2['acct'], json={'bill_no': 'X1', 'supplier_id': 2, 'po_id': 1, 'bill_date': '2026-11-05', 'due_date': '2026-12-05',
                                                                   'amount': '1'}).status_code == 422          # ผู้ขายไม่ตรงกับใบสั่งซื้อ
    assert client.post('/finance/bills', headers=u2['acct'], json={'bill_no': 'X2', 'supplier_id': 1, 'bill_date': '2026-11-05', 'due_date': '2026-12-05',
                                                                   'amount': '1', 'expense_account_id': 1110}).status_code == 422
    assert client.post('/finance/bills', headers=u2['acct'], json={'bill_no': 'X3', 'supplier_id': 1, 'bill_date': '2025-11-05', 'due_date': '2026-12-05',
                                                                   'amount': '1'}).status_code == 409          # ปีที่ปิดแล้ว
    assert set2.execute("SELECT count(*) AS n FROM bills").fetchone()['n'] == 0
    bill(client, u2['acct'])
    assert client.post('/finance/bills', headers=u2['acct'], json={'bill_no': 'S1-0001', 'supplier_id': 1, 'bill_date': '2026-11-05', 'due_date': '2026-12-05',
                                                                   'amount': '1'}).status_code == 409          # เลขบิลซ้ำ


# ---------------- เบิกค่าใช้จ่าย ----------------
def claim(client, h, **kw):
    return client.post('/finance/expenses', headers=h, json={'expense_date': '2026-11-25', 'category': 'ค่าเดินทาง', 'amount': '350.5',
                                                             'account_id': 5500, 'project_id': 'P001', 'description': 'แท็กซี่ไปพบลูกค้า', **kw})


def test_expense_claim_full_flow(client, u2, set2):
    x = claim(client, u2['emp'])
    assert x.status_code == 201 and (x.json()['amount'], x.json()['status'], x.json()['expense_no']) == (351, 'DRAFT', 'EX-2026-001')
    xid = x.json()['expense_id']
    assert client.put(f'/finance/expenses/{xid}', headers=u2['emp'], json={'expense_date': '2026-11-25', 'category': 'ค่าเดินทาง', 'amount': '400',
                                                                         'account_id': 5500}).json()['amount'] == 400
    s = client.post(f'/finance/expenses/{xid}/submit', headers=u2['emp']).json()
    assert s['status'] == 'SUBMITTED' and s['approval_status'] == 'PENDING'
    assert client.put(f'/finance/expenses/{xid}', headers=u2['emp'], json={'expense_date': '2026-11-25', 'category': 'x', 'amount': '1', 'account_id': 5500}).status_code == 409
    assert client.post(f'/finance/expenses/{xid}/pay', headers=u2['acct']).status_code == 409             # ยังไม่อนุมัติ
    rid = s['approval_request_id']
    client.post(f'/approvals/{rid}/actions', headers=u2['ceo'], json={'action': 'APPROVE'})                # ขั้น 1 = หัวหน้างาน (E001)
    client.post(f'/approvals/{rid}/actions', headers=u2['finance'], json={'action': 'APPROVE'})
    assert set2.execute("SELECT status FROM expenses WHERE expense_id = %s", (xid,)).fetchone()['status'] == 'APPROVED'
    assert client.post(f'/finance/expenses/{xid}/pay', headers=u2['emp']).status_code == 403              # ไม่มี finance:create
    p = client.post(f'/finance/expenses/{xid}/pay', headers=u2['acct']).json()
    assert p['status'] == 'PAID'
    jid = set2.execute("SELECT journal_entry_id FROM journal_entries WHERE source_type = 'EXPENSE' AND source_id = %s", (str(xid),)).fetchone()['journal_entry_id']
    assert lines_of(set2, jid) == [(5500, 400, 0), (1110, 0, 400)]
    assert client.post(f'/finance/expenses/{xid}/pay', headers=u2['acct']).status_code == 409


@pytest.mark.parametrize('kw, status', [({'account_id': 1110}, 422), ({'account_id': 5100}, 422), ({'expense_date': '2026-12-01'}, 422),
                                        ({'amount': '0.4'}, 422), ({'amount': '0'}, 422), ({'project_id': 'P999'}, 422), ({'expense_date': '2026-11-01'}, 201)])
def test_expense_validation(client, u2, kw, status):
    assert claim(client, u2['emp'], **kw).status_code == status


def test_claimant_cannot_pay_own_claim(client, u2, set2):
    xid = claim(client, u2['acct']).json()['expense_id']
    set2.execute("UPDATE expenses SET status = 'APPROVED' WHERE expense_id = %s", (xid,))
    assert client.post(f'/finance/expenses/{xid}/pay', headers=u2['acct']).status_code == 403
    assert client.post(f'/finance/expenses/{xid}/pay', headers=u2['finance']).status_code == 200


def test_expense_scope(client, u2):
    claim(client, u2['emp'])
    claim(client, u2['dev'])
    assert [x['claimed_by_emp_id'] for x in client.get('/finance/expenses', headers=u2['emp']).json()] == ['E002']
    assert client.get('/finance/expenses', headers=u2['emp'], params={'scope': 'all'}).status_code == 403
    assert {x['claimed_by_emp_id'] for x in client.get('/finance/expenses', headers=u2['acct'], params={'scope': 'all'}).json()} == {'E002', 'E008'}
    other = client.get('/finance/expenses', headers=u2['dev']).json()[0]['expense_id']
    assert client.post(f'/finance/expenses/{other}/submit', headers=u2['emp']).status_code == 404
    assert client.get('/finance/expenses', headers=u2['customer']).status_code == 403


# ---------------- สิทธิ์ / ภาพรวม ----------------
@pytest.mark.parametrize('who', ['emp', 'dev', 'sales', 'customer'])
@pytest.mark.parametrize('path', ['/finance/journals', '/finance/invoices', '/finance/bills', '/finance/accounts', '/finance/trial-balance'])
def test_finance_data_restricted(client, u2, who, path):
    assert client.get(path, headers=u2[who]).status_code == 403


def test_summary_and_accounts(client, u2):
    inv = invoice(client, u2['acct'])
    client.post(f"/finance/invoices/{inv['invoice_id']}/issue", headers=u2['acct'])
    s = client.get('/finance/summary', headers=u2['ceo']).json()
    assert (s['ar_outstanding'], s['ar_overdue'], s['cash_balance']) == (107000, 0, 0) and 'จำลอง' in s['disclaimer']
    acc = {a['account_id']: a for a in client.get('/finance/accounts', headers=u2['ceo']).json()}
    assert (acc[1200]['balance'], acc[4100]['balance'], acc[2200]['balance'], acc[1000]['balance']) == (107000, 100000, 7000, 107000)
    fy = {f['year_no']: f for f in client.get('/finance/fiscal-years', headers=u2['ceo']).json()}
    assert fy[2025]['is_closed'] and not fy[2026]['is_closed'] and fy[2026]['posted_entries'] == 1


def test_cookie_post_requires_csrf(client, set2):
    from conftest import login, login_cookie
    jid = client.post('/finance/journals', headers=login(client, 'acct_tester'),
                      json={'entry_date': '2026-11-15', 'description': 'x', 'lines': LINES}).json()['journal_entry_id']
    csrf = login_cookie(client, 'finance_tester')
    assert client.post(f'/finance/journals/{jid}/post').status_code == 403
    assert client.post(f'/finance/journals/{jid}/post', headers={'X-CSRF-Token': csrf}).status_code == 200
