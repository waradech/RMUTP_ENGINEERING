"""จัดซื้อ (PR -> PO -> GR รับบางส่วน) และคลังสินค้า (ยอดจาก v_stock_balance, ห้ามติดลบ, ตรวจนับ)"""
import psycopg
import pytest

PR_ITEMS = [{'item_id': 1, 'description': 'เมาส์ไร้สาย', 'quantity': '2.5'},                     # 2.5 x 450 = 1125
            {'description': 'ค่าติดตั้ง', 'quantity': '1', 'unit_price': '999.5'}]                     # 999.5 -> 1000


def pr(client, h, **kw):
    r = client.post('/procurement/requisitions', headers=h, json={'request_date': '2026-11-30', 'note': 'อุปกรณ์ทีมใหม่', 'items': PR_ITEMS, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def approve(client, h, rid):
    r = client.post(f'/approvals/{rid}/actions', headers=h, json={'action': 'APPROVE'})
    assert r.status_code == 200, r.text
    return r.json()


def approved_po(client, u3, items=None):
    """PR (boss) -> อนุมัติโดยฝ่ายจัดซื้อ -> PO -> อนุมัติโดยการเงิน -> ส่งผู้ขาย"""
    p = pr(client, u3['boss'], **({'items': items} if items else {}))
    rid = client.post(f"/procurement/requisitions/{p['pr_id']}/submit", headers=u3['boss']).json()['approval_request_id']
    approve(client, u3['proc'], rid)
    po = client.post('/procurement/purchase-orders', headers=u3['proc'], json={'supplier_id': 1, 'pr_id': p['pr_id'], 'order_date': '2026-11-30'}).json()
    prid = client.post(f"/procurement/purchase-orders/{po['po_id']}/submit", headers=u3['proc']).json()['approval_request_id']
    approve(client, u3['finance'], prid)
    return client.post(f"/procurement/purchase-orders/{po['po_id']}/send", headers=u3['proc']).json()


def balance(db, item, wh):
    row = db.execute("SELECT qty_on_hand FROM v_stock_balance WHERE item_id = %s AND warehouse_id = %s", (item, wh)).fetchone()
    return str(row['qty_on_hand']) if row else '0'


# ---------------- PR ----------------
def test_pr_totals_and_rules(client, u3, set3):
    p = pr(client, u3['boss'])
    assert (p['pr_no'], p['status'], p['total_amount'], p['dept_name']) == ('PR-2026-001', 'DRAFT', 2125, 'ฝ่ายไอที')
    assert [i['line_total'] for i in p['items']] == [1125, 1000] and p['items'][0]['est_unit_price'] == 450
    bad = lambda **kw: client.post('/procurement/requisitions', headers=u3['boss'], json={'request_date': '2026-11-30', 'items': PR_ITEMS, **kw})   # noqa: E731
    assert bad(items=[{'description': 'บริการ', 'quantity': '1'}]).status_code == 422           # ไม่มีราคา
    assert bad(items=[{'item_id': 99, 'description': 'x', 'quantity': '1'}]).status_code == 422
    assert bad(request_date='2026-12-01').status_code == 422
    assert bad(items=[{'description': 'x', 'quantity': '0.001', 'unit_price': 1}]).status_code == 422
    assert client.put(f"/procurement/requisitions/{p['pr_id']}", headers=u3['proc'], json={'request_date': '2026-11-30', 'items': PR_ITEMS}).status_code == 404
    assert client.post('/procurement/requisitions', headers=u3['emp'], json={'request_date': '2026-11-30', 'items': PR_ITEMS}).status_code == 403
    assert client.get('/procurement/requisitions', headers=u3['acct']).status_code == 403


def test_requester_without_view_sees_only_own(client, u3):
    pr(client, u3['boss'])
    pr(client, u3['proc'])
    assert {r['requested_by_emp_id'] for r in client.get('/procurement/requisitions', headers=u3['proc']).json()} == {'E001', 'E013'}   # procurement:view
    set_ = client.get('/procurement/requisitions', headers=u3['dev'])
    assert set_.status_code == 403


def test_full_procure_to_receive_flow(client, u3, set3):
    p = pr(client, u3['boss'])
    s = client.post(f"/procurement/requisitions/{p['pr_id']}/submit", headers=u3['boss']).json()
    assert (s['status'], s['current_step_order']) == ('PENDING', 2)                              # E001 ไม่มีหัวหน้า -> ข้ามขั้น 1
    assert client.post('/procurement/purchase-orders', headers=u3['proc'], json={'supplier_id': 1, 'pr_id': p['pr_id'], 'order_date': '2026-11-30'}).status_code == 409
    approve(client, u3['proc'], s['approval_request_id'])
    assert client.get(f"/procurement/requisitions/{p['pr_id']}", headers=u3['boss']).json()['status'] == 'APPROVED'
    po = client.post('/procurement/purchase-orders', headers=u3['proc'], json={'supplier_id': 1, 'pr_id': p['pr_id'], 'order_date': '2026-11-30'}).json()
    assert (po['po_no'], po['status'], po['total_amount'], len(po['items'])) == ('PO-2026-001', 'DRAFT', 2125, 2)
    assert client.get(f"/procurement/requisitions/{p['pr_id']}", headers=u3['boss']).json()['status'] == 'ORDERED'
    assert client.post(f"/procurement/purchase-orders/{po['po_id']}/send", headers=u3['proc']).status_code == 409   # ยังไม่อนุมัติ
    sub = client.post(f"/procurement/purchase-orders/{po['po_id']}/submit", headers=u3['proc']).json()
    assert client.put(f"/procurement/purchase-orders/{po['po_id']}", headers=u3['proc'], json={'supplier_id': 1, 'pr_id': p['pr_id'], 'order_date': '2026-11-30', 'items': PR_ITEMS}).status_code == 409
    approve(client, u3['finance'], sub['approval_request_id'])
    ap = client.get(f"/procurement/purchase-orders/{po['po_id']}", headers=u3['proc']).json()
    assert (ap['status'], ap['approver_name']) == ('APPROVED', 'การเงิน ทดสอบ')
    sent = client.post(f"/procurement/purchase-orders/{po['po_id']}/send", headers=u3['proc']).json()
    assert sent['status'] == 'SENT'

    item_line, svc_line = sent['items']
    rec = lambda h, lines, wh=1: client.post(f"/procurement/purchase-orders/{po['po_id']}/receipts", headers=h,                      # noqa: E731
                                              json={'warehouse_id': wh, 'received_date': '2026-11-30', 'lines': lines})
    assert rec(u3['proc'], [{'po_item_id': item_line['po_item_id'], 'quantity_received': '1'}]).status_code == 403      # ไม่มี inventory:create
    r1 = rec(u3['wh'], [{'po_item_id': item_line['po_item_id'], 'quantity_received': '1'}])
    assert r1.status_code == 201 and r1.json()['gr_no'] == 'GR-2026-001' and r1.json()['purchase_order']['status'] == 'PARTIAL_RECEIVED'
    assert balance(set3, 1, 1) == '1.00'
    over = rec(u3['wh'], [{'po_item_id': item_line['po_item_id'], 'quantity_received': '1.51'}])
    assert over.status_code == 409 and over.json()['detail']['remaining_qty'] == '1.50'
    assert rec(u3['wh'], [{'po_item_id': 999999, 'quantity_received': '1'}]).status_code == 422
    assert rec(u3['wh'], [{'po_item_id': item_line['po_item_id'], 'quantity_received': '1'}], wh=99).status_code == 422
    r2 = rec(u3['wh'], [{'po_item_id': item_line['po_item_id'], 'quantity_received': '1.5'}, {'po_item_id': svc_line['po_item_id'], 'quantity_received': '1'}])
    assert r2.json()['purchase_order']['status'] == 'RECEIVED'
    assert balance(set3, 1, 1) == '2.50'                                                            # บริการไม่เข้าสต็อก
    assert set3.execute("SELECT count(*) AS n FROM stock_transactions WHERE goods_receipt_item_id IS NOT NULL").fetchone()['n'] == 2
    assert rec(u3['wh'], [{'po_item_id': item_line['po_item_id'], 'quantity_received': '1'}]).status_code == 409
    assert client.post(f"/procurement/purchase-orders/{po['po_id']}/cancel", headers=u3['proc']).status_code == 409


def test_returned_pr_resubmit_and_cancel(client, u3, set3):
    p = pr(client, u3['proc'])                                                                    # E013 หัวหน้า = E001
    rid = client.post(f"/procurement/requisitions/{p['pr_id']}/submit", headers=u3['proc']).json()['approval_request_id']
    assert client.post(f'/approvals/{rid}/actions', headers=u3['proc'], json={'action': 'APPROVE'}).status_code == 403        # ห้ามอนุมัติของตนเอง
    client.post(f'/approvals/{rid}/actions', headers=u3['boss'], json={'action': 'RETURN', 'comment': 'ระบุโครงการ'})
    back = client.get(f"/procurement/requisitions/{p['pr_id']}", headers=u3['proc']).json()
    assert (back['status'], back['approval_status'], back['editable']) == ('DRAFT', 'RETURNED', True)
    assert client.put(f"/procurement/requisitions/{p['pr_id']}", headers=u3['proc'], json={'request_date': '2026-11-30', 'project_id': 'P001', 'items': PR_ITEMS}).status_code == 200
    again = client.post(f"/procurement/requisitions/{p['pr_id']}/submit", headers=u3['proc']).json()
    assert again['approval_request_id'] == rid and again['status'] == 'PENDING'
    c = client.post(f"/procurement/requisitions/{p['pr_id']}/cancel", headers=u3['proc']).json()
    assert c['status'] == 'CANCELLED' and c['approval_status'] == 'CANCELLED'


def test_direct_po_requires_items_and_cancel(client, u3):
    assert client.post('/procurement/purchase-orders', headers=u3['proc'], json={'supplier_id': 1, 'order_date': '2026-11-30'}).status_code == 422
    assert client.post('/procurement/purchase-orders', headers=u3['proc'], json={'supplier_id': 99, 'order_date': '2026-11-30', 'items': PR_ITEMS}).status_code == 422
    assert client.post('/procurement/purchase-orders', headers=u3['boss'], json={'supplier_id': 1, 'order_date': '2026-11-30', 'items': PR_ITEMS}).status_code == 403
    po = client.post('/procurement/purchase-orders', headers=u3['proc'], json={'supplier_id': 2, 'order_date': '2026-11-30', 'items': PR_ITEMS}).json()
    assert client.post(f"/procurement/purchase-orders/{po['po_id']}/cancel", headers=u3['proc']).json()['status'] == 'CANCELLED'
    assert client.post(f"/procurement/purchase-orders/{po['po_id']}/receipts", headers=u3['wh'],
                       json={'warehouse_id': 1, 'received_date': '2026-11-30', 'lines': [{'po_item_id': po['items'][0]['po_item_id'], 'quantity_received': '1'}]}).status_code == 409


# ---------------- คลังสินค้า ----------------
def receive_stock(client, h, qty='10', item=1, wh=1):
    r = client.post('/inventory/movements', headers=h, json={'item_id': item, 'warehouse_id': wh, 'txn_type': 'RECEIVE', 'quantity': qty, 'note': 'ยอดยกมา'})
    assert r.status_code == 201, r.text
    return r.json()


def test_stock_never_negative(client, u3, set3):
    receive_stock(client, u3['wh'], '3')
    r = client.post('/inventory/movements', headers=u3['wh'], json={'item_id': 1, 'warehouse_id': 1, 'txn_type': 'ISSUE', 'quantity': '3.01', 'note': 'เบิก'})
    assert r.status_code == 409 and 'ห้ามติดลบ' in r.text and r.json()['detail']['on_hand'] == '3.00'
    ok = client.post('/inventory/movements', headers=u3['wh'], json={'item_id': 1, 'warehouse_id': 1, 'txn_type': 'ISSUE', 'quantity': '3', 'note': 'เบิกให้ทีม', 'project_id': 'P001'})
    assert ok.status_code == 201 and ok.json()['qty_on_hand'] == 0
    assert client.post('/inventory/movements', headers=u3['wh'], json={'item_id': 1, 'warehouse_id': 2, 'txn_type': 'ISSUE', 'quantity': '1', 'note': 'x'}).status_code == 409
    assert client.post('/inventory/movements', headers=u3['wh'], json={'item_id': 1, 'warehouse_id': 1, 'txn_type': 'ADJUST_OUT', 'quantity': '1', 'note': 'x'}).status_code == 422
    assert client.post('/inventory/movements', headers=u3['proc'], json={'item_id': 1, 'warehouse_id': 1, 'txn_type': 'RECEIVE', 'quantity': '1', 'note': 'x'}).status_code == 403


def test_transfer_between_warehouses(client, u3, set3):
    receive_stock(client, u3['wh'], '5')
    r = client.post('/inventory/transfers', headers=u3['wh'], json={'item_id': 1, 'from_warehouse_id': 1, 'to_warehouse_id': 2, 'quantity': '2'})
    assert r.status_code == 201 and (r.json()['from_qty'], r.json()['to_qty']) == (3, 2)
    grp = set3.execute("SELECT count(DISTINCT transfer_group_id) AS g, count(*) AS n FROM stock_transactions WHERE transfer_group_id IS NOT NULL").fetchone()
    assert grp == {'g': 1, 'n': 2}
    assert client.post('/inventory/transfers', headers=u3['wh'], json={'item_id': 1, 'from_warehouse_id': 1, 'to_warehouse_id': 2, 'quantity': '3.5'}).status_code == 409
    assert client.post('/inventory/transfers', headers=u3['wh'], json={'item_id': 1, 'from_warehouse_id': 1, 'to_warehouse_id': 1, 'quantity': '1'}).status_code == 422
    assert balance(set3, 1, 1) == '3.00'                                                          # รายการที่ล้มเหลวไม่ถูกบันทึกครึ่งเดียว


def test_items_value_and_reorder(client, u3, set3):
    receive_stock(client, u3['wh'], '2.5', item=2)
    receive_stock(client, u3['wh'], '7', item=1)
    d = client.get('/inventory/items', headers=u3['proc']).json()
    items = {i['item_code']: i for i in d['items']}
    assert items['OF-A4-80']['stock_value'] == 313 and items['OF-A4-80']['below_reorder'] is True      # 2.5 x 125 = 312.5 -> 313
    assert items['IT-MOU-01']['stock_value'] == 3150 and items['IT-MOU-01']['below_reorder'] is False
    assert d['total_value'] == 3463 and d['below_reorder'] == 1
    assert client.get('/inventory/items', headers=u3['dev']).status_code == 403


def test_stock_count_adjusts_to_counted(client, u3, set3):
    receive_stock(client, u3['wh'], '10')
    c = client.post('/inventory/counts', headers=u3['wh'], json={'warehouse_id': 1, 'count_date': '2026-11-30'}).json()
    assert c['count_no'] == 'SC-2026-001' and {l['item_code']: l['system_qty'] for l in c['lines']} == {'IT-MOU-01': 10, 'OF-A4-80': 0}
    assert client.post('/inventory/counts', headers=u3['wh'], json={'warehouse_id': 1, 'count_date': '2026-11-30'}).status_code == 409
    saved = client.put(f"/inventory/counts/{c['count_id']}/lines", headers=u3['wh'], json={'lines': [{'item_id': 1, 'counted_qty': '8'}, {'item_id': 2, 'counted_qty': '4'}]}).json()
    assert {l['item_code']: (l['diff_qty'], l['diff_value']) for l in saved['lines']} == {'IT-MOU-01': (-2, -900), 'OF-A4-80': (4, 500)}
    closed = client.post(f"/inventory/counts/{c['count_id']}/close", headers=u3['wh']).json()
    assert closed['status'] == 'CLOSED' and balance(set3, 1, 1) == '8.00' and balance(set3, 2, 1) == '4.00'
    types = [r['txn_type'] for r in set3.execute("SELECT txn_type FROM stock_transactions WHERE note LIKE 'ปรับยอด%' ORDER BY item_id").fetchall()]
    assert types == ['ADJUST_OUT', 'ADJUST_IN']
    assert client.put(f"/inventory/counts/{c['count_id']}/lines", headers=u3['wh'], json={'lines': [{'item_id': 1, 'counted_qty': '1'}]}).status_code == 409


def test_count_close_rejected_if_stock_moved(client, u3):
    receive_stock(client, u3['wh'], '10')
    c = client.post('/inventory/counts', headers=u3['wh'], json={'warehouse_id': 1, 'count_date': '2026-11-30'}).json()
    receive_stock(client, u3['wh'], '1')
    r = client.post(f"/inventory/counts/{c['count_id']}/close", headers=u3['wh'])
    assert r.status_code == 409 and 'ความเคลื่อนไหว' in r.text


def test_stock_transactions_append_only(client, u3, set3):
    receive_stock(client, u3['wh'], '1')
    with pytest.raises(psycopg.errors.RaiseException), set3.transaction():
        set3.execute("UPDATE stock_transactions SET quantity = 100")
    with pytest.raises(psycopg.errors.RaiseException), set3.transaction():
        set3.execute("DELETE FROM stock_transactions")
