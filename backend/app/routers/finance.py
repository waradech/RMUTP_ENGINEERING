"""บัญชีและการเงิน (จำลองเพื่อการศึกษา): ผังบัญชี ปีงบประมาณ สมุดรายวัน ลูกหนี้ (AR) เจ้าหนี้ (AP) และเบิกค่าใช้จ่าย

สิทธิ์ (seed.sql)
- finance:view    ดูทุกอย่างในหน้าบัญชี
- finance:create  สร้างสมุดรายวันร่าง ใบแจ้งหนี้ ใบเสร็จ บิลเจ้าหนี้ ใบสำคัญจ่าย และจ่ายเงินเบิกค่าใช้จ่าย
- finance:update  แก้ไข/ลบสมุดรายวันที่ยังเป็น DRAFT
- finance:approve POST สมุดรายวัน (ผู้สร้างรายการ POST เองไม่ได้), กลับรายการ (REVERSAL), ยกเลิกใบแจ้งหนี้
- พนักงานทุกคนเบิกค่าใช้จ่ายของตนเองได้ (ส่งอนุมัติผ่าน Workflow EXPENSE: หัวหน้างาน -> ผู้จัดการการเงิน)

เอกสารย่อยลงบัญชีอัตโนมัติ (POSTED ผ่าน app/ledger.py) ด้วยผังบัญชีใน seed.sql
- ออกใบแจ้งหนี้:      Dr 1200 ลูกหนี้ / Cr รายได้ (4100 หรือ 4200) + Cr 2200 ภาษีขาย
- รับเงิน:            Dr 1110 ธนาคาร / Cr 1200 (ไม่อ้างใบแจ้งหนี้ = Cr 4900 รายได้อื่น)
- ตั้งเจ้าหนี้:        Dr บัญชีค่าใช้จ่าย / Cr 2100 เจ้าหนี้
- ใบสำคัญจ่าย:       อนุมัติครบ (Workflow PAYMENT) แล้วจึง Dr 2100 / Cr 1110 และปรับสถานะบิล
- จ่ายเงินเบิก:       Dr บัญชีค่าใช้จ่าย / Cr 1110
ยอดคงค้างอ่านจาก v_ar_balance / v_ap_balance (ใบสำคัญจ่ายที่รออนุมัติถูกนับเป็นยอดที่ผูกพันแล้ว ตามนิยามของ view)
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator

from .. import ledger, workflow
from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..money import percent_of, to_baht
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['finance'])
DISCLAIMER = 'ระบบบัญชีจำลองเพื่อการศึกษา ไม่ใช่ระบบบัญชีหรือภาษีจริง'
REVENUE_ACCOUNTS = (4100, 4200)


# ---------------- schemas ----------------
class LineIn(Strict):
    account_id: int = Field(gt=0)
    debit: Decimal = Field(default=Decimal(0), ge=0, le=Decimal('999999999999'))
    credit: Decimal = Field(default=Decimal(0), ge=0, le=Decimal('999999999999'))
    project_id: str | None = Field(default=None, pattern=r'^P[0-9]{3,6}$')
    description: str | None = Field(default=None, max_length=300)


class JournalIn(Strict):
    entry_date: date
    description: str = Field(min_length=1, max_length=300)
    lines: list[LineIn] = Field(min_length=2, max_length=100)


class ReverseIn(Strict):
    entry_date: date
    description: str | None = Field(default=None, max_length=300)


class InvoiceIn(Strict):
    customer_id: int = Field(gt=0)
    project_id: str | None = Field(default=None, pattern=r'^P[0-9]{3,6}$')
    contract_id: int | None = Field(default=None, gt=0)
    milestone_id: int | None = Field(default=None, gt=0)
    issue_date: date
    due_date: date
    description: str | None = Field(default=None, max_length=300)
    subtotal: Decimal = Field(gt=0, le=Decimal('999999999999'))
    vat_exempt: bool = False

    @model_validator(mode='after')
    def dates(self):
        if self.due_date < self.issue_date:
            raise ValueError('due_date ต้องไม่ก่อน issue_date')
        return self


class IssueIn(Strict):
    revenue_account_id: int = Field(default=4100, description='4100 รายได้ค่าพัฒนาซอฟต์แวร์ / 4200 รายได้ค่าบริการดูแลระบบ')


class ReceiptIn(Strict):
    invoice_id: int | None = Field(default=None, gt=0)
    customer_id: int = Field(gt=0)
    received_date: date
    amount: Decimal = Field(gt=0, le=Decimal('999999999999'))
    method: str = Field(pattern='^(CASH|TRANSFER|CHEQUE)$')
    reference_no: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=300)


class BillIn(Strict):
    bill_no: str = Field(min_length=1, max_length=20, pattern=r'^[A-Za-z0-9/_-]+$', description='เลขที่ใบแจ้งหนี้ของผู้ขาย')
    supplier_id: int = Field(gt=0)
    po_id: int | None = Field(default=None, gt=0)
    bill_date: date
    due_date: date
    amount: Decimal = Field(gt=0, le=Decimal('999999999999'))
    expense_account_id: int = Field(default=5700, gt=0)

    @model_validator(mode='after')
    def dates(self):
        if self.due_date < self.bill_date:
            raise ValueError('due_date ต้องไม่ก่อน bill_date')
        return self


class VoucherIn(Strict):
    bill_id: int = Field(gt=0)
    pay_date: date
    amount: Decimal = Field(gt=0, le=Decimal('999999999999'))
    method: str = Field(pattern='^(CASH|TRANSFER|CHEQUE)$')
    note: str | None = Field(default=None, max_length=300)


class VoucherResubmit(Strict):
    pay_date: date
    amount: Decimal = Field(gt=0, le=Decimal('999999999999'))
    method: str = Field(pattern='^(CASH|TRANSFER|CHEQUE)$')
    note: str | None = Field(default=None, max_length=300)


class ExpenseIn(Strict):
    expense_date: date
    category: str = Field(min_length=1, max_length=40)
    amount: Decimal = Field(gt=0, le=Decimal('10000000'))
    description: str | None = Field(default=None, max_length=300)
    project_id: str | None = Field(default=None, pattern=r'^P[0-9]{3,6}$')
    account_id: int = Field(gt=0, description='บัญชีค่าใช้จ่าย (หมวด 5xxx ที่ลงรายการได้)')


# ---------------- accounts / fiscal years / trial balance ----------------
BALANCE_SQL = """SELECT a.account_id, a.account_code, a.account_name, a.account_type, a.parent_account_id, a.is_postable, a.is_active,
                        COALESCE(sum(l.debit), 0)::bigint AS total_debit, COALESCE(sum(l.credit), 0)::bigint AS total_credit
                   FROM accounts a
                   LEFT JOIN journal_lines l ON l.account_id = a.account_id
                    AND EXISTS (SELECT 1 FROM journal_entries j WHERE j.journal_entry_id = l.journal_entry_id AND j.status = 'POSTED'
                                 AND (%(as_of)s::date IS NULL OR j.entry_date <= %(as_of)s::date))
                  GROUP BY a.account_id ORDER BY a.account_code"""
NORMAL_DEBIT = ('ASSET', 'EXPENSE')


def _balances(conn: psycopg.Connection, as_of: date | None) -> list[dict]:
    rows = conn.execute(BALANCE_SQL, {'as_of': as_of}).fetchall()
    for r in rows:
        diff = r['total_debit'] - r['total_credit']
        r['balance'] = diff if r['account_type'] in NORMAL_DEBIT else -diff        # ยอดตามด้านปกติของหมวดบัญชี
    by_id = {r['account_id']: r for r in rows}
    for r in rows:                                                                  # บัญชีคุม = ผลรวมบัญชีย่อย
        if not r['is_postable']:
            kids = [k for k in rows if k['parent_account_id'] == r['account_id']]
            r['balance'] = sum(k['balance'] for k in kids)
    return list(by_id.values())


@router.get('/finance/accounts', summary='ผังบัญชีพร้อมยอดคงเหลือจากรายการที่ POSTED')
def accounts(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('finance:view'))):
    return _balances(conn, None)


@router.get('/finance/fiscal-years', summary='ปีงบประมาณและสถานะเปิด/ปิด')
def fiscal_years(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('finance:view'))):
    return conn.execute("""SELECT f.*, (SELECT count(*) FROM journal_entries j WHERE j.entry_date BETWEEN f.start_date AND f.end_date AND j.status = 'POSTED')::int AS posted_entries,
                                  (SELECT count(*) FROM journal_entries j WHERE j.entry_date BETWEEN f.start_date AND f.end_date AND j.status = 'DRAFT')::int AS draft_entries
                             FROM fiscal_years f ORDER BY f.year_no""").fetchall()


@router.get('/finance/trial-balance', summary='งบทดลอง (ยอดเดบิต = เครดิต เมื่อทุกรายการสมดุล)')
def trial_balance(as_of: date | None = None, conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('finance:view'))):
    rows = [r for r in _balances(conn, as_of) if r['is_postable'] and r['total_debit'] != r['total_credit']]   # แสดงเฉพาะบัญชีที่มียอดคงเหลือ
    for r in rows:
        diff = r['total_debit'] - r['total_credit']
        r['debit_balance'], r['credit_balance'] = (diff, 0) if diff >= 0 else (0, -diff)
    td, tc = sum(r['debit_balance'] for r in rows), sum(r['credit_balance'] for r in rows)
    return {'as_of': as_of, 'rows': rows, 'total_debit': td, 'total_credit': tc, 'balanced': td == tc, 'disclaimer': DISCLAIMER}


@router.get('/finance/summary', summary='ตัวเลขสรุปหน้าบัญชี')
def summary(conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now), _: CurrentUser = Depends(require_access('finance:view'))):
    today = now.date()
    row = conn.execute("""SELECT
        (SELECT COALESCE(sum(outstanding_amount), 0) FROM v_ar_balance)::bigint AS ar_outstanding,
        (SELECT count(*) FROM v_ar_balance v JOIN invoices i USING (invoice_id) WHERE v.outstanding_amount > 0 AND i.due_date < %(t)s)::int AS ar_overdue,
        (SELECT COALESCE(sum(outstanding_amount), 0) FROM v_ap_balance)::bigint AS ap_outstanding,
        (SELECT count(*) FROM journal_entries WHERE status = 'DRAFT')::int AS draft_journals,
        (SELECT count(*) FROM expenses WHERE status = 'APPROVED')::int AS expenses_to_pay""", {'t': today}).fetchone()
    cash = sum(r['balance'] for r in _balances(conn, None) if r['account_id'] in (1100, 1110))
    return {**row, 'cash_balance': cash, 'disclaimer': DISCLAIMER}


# ---------------- journals ----------------
JOURNAL_SELECT = """SELECT j.*, u.username AS created_by, r.entry_no AS reverses_entry_no,
                           (SELECT x.entry_no FROM journal_entries x WHERE x.reverses_entry_id = j.journal_entry_id) AS reversed_by_entry_no,
                           COALESCE((SELECT sum(debit) FROM journal_lines l WHERE l.journal_entry_id = j.journal_entry_id), 0)::bigint AS total_debit,
                           COALESCE((SELECT sum(credit) FROM journal_lines l WHERE l.journal_entry_id = j.journal_entry_id), 0)::bigint AS total_credit
                      FROM journal_entries j LEFT JOIN users u ON u.user_id = j.created_by_user_id
                      LEFT JOIN journal_entries r ON r.journal_entry_id = j.reverses_entry_id"""


def _journal(conn: psycopg.Connection, jid: int) -> dict:
    j = conn.execute(JOURNAL_SELECT + ' WHERE j.journal_entry_id = %s', (jid,)).fetchone()
    if j is None:
        raise HTTPException(404, 'ไม่พบสมุดรายวัน')
    j['lines'] = conn.execute("""SELECT l.*, a.account_code, a.account_name FROM journal_lines l JOIN accounts a USING (account_id)
                                  WHERE l.journal_entry_id = %s ORDER BY l.journal_line_id""", (jid,)).fetchall()
    j['is_balanced'] = j['total_debit'] == j['total_credit'] and j['total_debit'] > 0
    return j


@router.get('/finance/journals', summary='สมุดรายวันทั่วไป')
def list_journals(status: str | None = Query(default=None, pattern='^(DRAFT|POSTED)$'),
                  source_type: str | None = Query(default=None, pattern='^[A-Z_]{3,20}$'),
                  date_from: date | None = None, date_to: date | None = None,
                  conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('finance:view'))):
    sql, params = JOURNAL_SELECT + ' WHERE TRUE', {}
    for key, cond, val in (('status', 'j.status = %(status)s', status), ('source', 'j.source_type = %(source)s', source_type),
                           ('f', 'j.entry_date >= %(f)s', date_from), ('t', 'j.entry_date <= %(t)s', date_to)):
        if val is not None:
            sql += ' AND ' + cond; params[key] = val
    rows = conn.execute(sql + ' ORDER BY j.entry_date DESC, j.journal_entry_id DESC LIMIT 500', params).fetchall()
    for r in rows:
        r['is_balanced'] = r['total_debit'] == r['total_credit'] and r['total_debit'] > 0
    return rows


@router.get('/finance/journals/{journal_id}', summary='สมุดรายวัน 1 รายการพร้อมบรรทัด')
def get_journal(journal_id: int, conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('finance:view'))):
    return _journal(conn, journal_id)


@router.post('/finance/journals', status_code=201, summary='สร้างสมุดรายวันร่าง (DRAFT)')
def create_journal(body: JournalIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser = Depends(require_access('finance:create'))):
    lines = ledger.normalize_lines([ln.model_dump() for ln in body.lines])
    with map_db_errors(), conn.transaction():
        ledger.check_open_year(conn, body.entry_date)
        jid = ledger.insert_draft(conn, user, body.entry_date, body.description, lines)
        j = _journal(conn, jid)
        audit(conn, request, user, 'CREATE', 'journal_entries', j['entry_no'],
              new={'entry_date': body.entry_date, 'debit': j['total_debit'], 'credit': j['total_credit'], 'lines': len(lines)})
    return j


def _draft_manual(conn: psycopg.Connection, jid: int) -> dict:
    j = conn.execute("SELECT * FROM journal_entries WHERE journal_entry_id = %s FOR UPDATE", (jid,)).fetchone()
    if j is None:
        raise HTTPException(404, 'ไม่พบสมุดรายวัน')
    if j['status'] != 'DRAFT':
        raise HTTPException(409, f'สมุดรายวัน {j["entry_no"]} POSTED แล้ว ห้ามแก้ไข/ลบ ให้ใช้รายการกลับบัญชี (Reversal)')
    return j


@router.put('/finance/journals/{journal_id}', summary='แก้ไขสมุดรายวันร่าง (แทนที่บรรทัดทั้งหมด)')
def update_journal(journal_id: int, body: JournalIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser = Depends(require_access('finance:update'))):
    lines = ledger.normalize_lines([ln.model_dump() for ln in body.lines])
    with map_db_errors(), conn.transaction():
        old = _draft_manual(conn, journal_id)
        ledger.check_open_year(conn, body.entry_date)
        ledger.check_lines(conn, lines)
        conn.execute("DELETE FROM journal_lines WHERE journal_entry_id = %s", (journal_id,))
        conn.execute("UPDATE journal_entries SET entry_date = %s, description = %s WHERE journal_entry_id = %s",
                     (body.entry_date, body.description, journal_id))
        ledger.write_lines(conn, journal_id, lines)
        audit(conn, request, user, 'UPDATE', 'journal_entries', old['entry_no'], old={'entry_date': old['entry_date'], 'description': old['description']},
              new={'entry_date': body.entry_date, 'description': body.description, 'lines': len(lines)})
    return _journal(conn, journal_id)


@router.delete('/finance/journals/{journal_id}', status_code=204, summary='ลบสมุดรายวันร่าง (POSTED ลบไม่ได้)')
def delete_journal(journal_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser = Depends(require_access('finance:update'))):
    with map_db_errors(), conn.transaction():
        old = _draft_manual(conn, journal_id)
        lines = conn.execute("SELECT account_id, debit, credit FROM journal_lines WHERE journal_entry_id = %s", (journal_id,)).fetchall()
        conn.execute("DELETE FROM journal_lines WHERE journal_entry_id = %s", (journal_id,))
        conn.execute("DELETE FROM journal_entries WHERE journal_entry_id = %s", (journal_id,))
        audit(conn, request, user, 'DELETE', 'journal_entries', old['entry_no'], old={'entry_date': old['entry_date'], 'description': old['description'], 'lines': lines})


@router.post('/finance/journals/{journal_id}/post', summary='POST สมุดรายวัน (ต้องสมดุล บัญชีลงรายการได้ และอยู่ในปีงบประมาณที่เปิด)')
def post_journal(journal_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                 user: CurrentUser = Depends(require_access('finance:approve'))):
    with map_db_errors(), conn.transaction():
        j = _draft_manual(conn, journal_id)
        if j['created_by_user_id'] == user.user_id:
            raise HTTPException(403, 'ผู้สร้างรายการ POST รายการของตนเองไม่ได้ (แบ่งแยกหน้าที่)')
        ledger.post(conn, request, user, journal_id)
    return _journal(conn, journal_id)


@router.post('/finance/journals/{journal_id}/reverse', status_code=201, summary='กลับรายการด้วย Reversal Entry แบบกระจก')
def reverse_journal(journal_id: int, body: ReverseIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                    user: CurrentUser = Depends(require_access('finance:approve'))):
    with map_db_errors(), conn.transaction():
        rid = ledger.reverse(conn, request, user, journal_id, body.entry_date, body.description)
    return _journal(conn, rid)


# ---------------- AR: invoices / receipts ----------------
INVOICE_SELECT = """SELECT i.*, c.company_name AS customer_name, c.customer_code, p.project_name, k.contract_no, m.milestone_name,
                           v.received_amount::bigint AS received_amount, v.outstanding_amount::bigint AS outstanding_amount,
                           (v.outstanding_amount > 0 AND i.due_date < %(today)s) AS is_overdue
                      FROM invoices i JOIN customers c ON c.customer_id = i.customer_id
                      LEFT JOIN projects p ON p.project_id = i.project_id LEFT JOIN contracts k ON k.contract_id = i.contract_id
                      LEFT JOIN milestones m ON m.milestone_id = i.milestone_id LEFT JOIN v_ar_balance v ON v.invoice_id = i.invoice_id"""


def _invoice(conn: psycopg.Connection, iid: int, today: date) -> dict:
    row = conn.execute(INVOICE_SELECT + ' WHERE i.invoice_id = %(id)s', {'today': today, 'id': iid}).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบใบแจ้งหนี้')
    row['receipts'] = conn.execute("SELECT * FROM receipts WHERE invoice_id = %s ORDER BY received_date, receipt_id", (iid,)).fetchall()
    row['journals'] = conn.execute("SELECT journal_entry_id, entry_no, entry_date, source_type, status FROM journal_entries WHERE source_type = 'INVOICE' AND source_id = %s ORDER BY journal_entry_id",
                                   (str(iid),)).fetchall()
    return row


@router.get('/finance/invoices', summary='ใบแจ้งหนี้ + ยอดคงค้างจาก v_ar_balance')
def list_invoices(status: str | None = Query(default=None, pattern='^(DRAFT|ISSUED|PARTIAL|PAID|OVERDUE|CANCELLED)$'),
                  customer_id: int | None = Query(default=None, gt=0), conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                  _: CurrentUser = Depends(require_access('finance:view'))):
    sql, params = INVOICE_SELECT + ' WHERE TRUE', {'today': now.date()}
    if status:
        sql += ' AND i.status = %(s)s'; params['s'] = status
    if customer_id:
        sql += ' AND i.customer_id = %(c)s'; params['c'] = customer_id
    return conn.execute(sql + ' ORDER BY i.issue_date DESC, i.invoice_id DESC', params).fetchall()


@router.get('/finance/invoices/{invoice_id}', summary='ใบแจ้งหนี้ 1 ใบ พร้อมใบเสร็จและรายการบัญชี')
def get_invoice(invoice_id: int, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                _: CurrentUser = Depends(require_access('finance:view'))):
    return _invoice(conn, invoice_id, now.date())


@router.post('/finance/invoices', status_code=201, summary='สร้างใบแจ้งหนี้ร่าง (VAT จำลองคำนวณด้วย ROUND_HALF_UP)')
def create_invoice(body: InvoiceIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                   user: CurrentUser = Depends(require_access('finance:create'))):
    with map_db_errors(), conn.transaction():
        if conn.execute("SELECT 1 FROM customers WHERE customer_id = %s AND deleted_at IS NULL", (body.customer_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบลูกค้า')
        if body.project_id:
            p = conn.execute("SELECT customer_id FROM projects WHERE project_id = %s AND deleted_at IS NULL", (body.project_id,)).fetchone()
            if p is None or p['customer_id'] != body.customer_id:
                raise HTTPException(422, 'โครงการต้องเป็นของลูกค้ารายเดียวกับใบแจ้งหนี้')
        if body.contract_id:
            k = conn.execute("SELECT customer_id, project_id FROM contracts WHERE contract_id = %s", (body.contract_id,)).fetchone()
            if k is None or k['customer_id'] != body.customer_id or (body.project_id and k['project_id'] and k['project_id'] != body.project_id):
                raise HTTPException(422, 'สัญญาต้องเป็นของลูกค้า (และโครงการ) เดียวกับใบแจ้งหนี้')
        if body.milestone_id:
            m = conn.execute("SELECT project_id FROM milestones WHERE milestone_id = %s", (body.milestone_id,)).fetchone()
            if m is None or m['project_id'] != body.project_id:
                raise HTTPException(422, 'Milestone ต้องอยู่ในโครงการของใบแจ้งหนี้')
        subtotal = to_baht(body.subtotal)
        vat = 0 if body.vat_exempt else percent_of(subtotal, ledger.vat_rate(conn))
        no = ledger.next_doc_no(conn, 'invoices', body.issue_date.year)
        iid = conn.execute("""INSERT INTO invoices (invoice_no, customer_id, project_id, contract_id, milestone_id, issue_date, due_date, description,
                                                    subtotal, vat_amount, total_amount, status)
                              VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'DRAFT') RETURNING invoice_id""",
                           (no, body.customer_id, body.project_id, body.contract_id, body.milestone_id, body.issue_date, body.due_date, body.description,
                            subtotal, vat, subtotal + vat)).fetchone()['invoice_id']
        audit(conn, request, user, 'CREATE', 'invoices', no, new={**body.model_dump(), 'subtotal': subtotal, 'vat_amount': vat, 'total_amount': subtotal + vat})
    return _invoice(conn, iid, now.date())


def _lock_invoice(conn: psycopg.Connection, iid: int) -> dict:
    row = conn.execute("SELECT * FROM invoices WHERE invoice_id = %s FOR UPDATE", (iid,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบใบแจ้งหนี้')
    return row


@router.post('/finance/invoices/{invoice_id}/issue', summary='ออกใบแจ้งหนี้ (DRAFT -> ISSUED) และลงบัญชีลูกหนี้อัตโนมัติ')
def issue_invoice(invoice_id: int, request: Request, body: IssueIn | None = None, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                  user: CurrentUser = Depends(require_access('finance:create'))):
    body = body or IssueIn()
    if body.revenue_account_id not in REVENUE_ACCOUNTS:
        raise HTTPException(422, f'บัญชีรายได้ต้องเป็น {" หรือ ".join(map(str, REVENUE_ACCOUNTS))}')
    with map_db_errors(), conn.transaction():
        inv = _lock_invoice(conn, invoice_id)
        if inv['status'] != 'DRAFT':
            raise HTTPException(409, f'ออกได้เฉพาะใบแจ้งหนี้ร่าง (สถานะตอนนี้ {inv["status"]})')
        lines = [ledger.Line(ledger.AR_ACCOUNT, debit=inv['total_amount'], project_id=inv['project_id'], description='ลูกหนี้การค้า'),
                 ledger.Line(body.revenue_account_id, credit=inv['subtotal'], project_id=inv['project_id'], description='รายได้')]
        if inv['vat_amount']:
            lines.append(ledger.Line(ledger.VAT_OUTPUT, credit=inv['vat_amount'], project_id=inv['project_id'], description='ภาษีขาย (จำลอง)'))
        ledger.record(conn, request, user, inv['issue_date'], f'ตั้งลูกหนี้ {inv["invoice_no"]}', lines, 'INVOICE', invoice_id)
        conn.execute("UPDATE invoices SET status = 'ISSUED' WHERE invoice_id = %s", (invoice_id,))
        audit(conn, request, user, 'ISSUE', 'invoices', inv['invoice_no'], old={'status': 'DRAFT'}, new={'status': 'ISSUED'})
    return _invoice(conn, invoice_id, now.date())


@router.post('/finance/invoices/{invoice_id}/cancel', summary='ยกเลิกใบแจ้งหนี้ (ที่ออกแล้วต้องยังไม่มีการรับเงิน และระบบกลับรายการบัญชีให้)')
def cancel_invoice(invoice_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                   user: CurrentUser = Depends(require_access('finance:approve'))):
    today = now.date()
    with map_db_errors(), conn.transaction():
        inv = _lock_invoice(conn, invoice_id)
        if inv['status'] in ('CANCELLED', 'PAID', 'PARTIAL'):
            raise HTTPException(409, f'ยกเลิกใบแจ้งหนี้สถานะ {inv["status"]} ไม่ได้')
        if conn.execute("SELECT 1 FROM receipts WHERE invoice_id = %s", (invoice_id,)).fetchone():
            raise HTTPException(409, 'ใบแจ้งหนี้มีการรับเงินแล้ว ยกเลิกไม่ได้')
        if inv['status'] != 'DRAFT':
            je = ledger.entry_for(conn, 'INVOICE', invoice_id)
            if je is not None:
                ledger.reverse(conn, request, user, je['journal_entry_id'], max(today, je['entry_date']), f'กลับรายการ: ยกเลิก {inv["invoice_no"]}')
        conn.execute("UPDATE invoices SET status = 'CANCELLED' WHERE invoice_id = %s", (invoice_id,))
        audit(conn, request, user, 'CANCEL', 'invoices', inv['invoice_no'], old={'status': inv['status']}, new={'status': 'CANCELLED'})
    return _invoice(conn, invoice_id, today)


@router.get('/finance/receipts', summary='ใบเสร็จรับเงิน')
def list_receipts(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('finance:view'))):
    return conn.execute("""SELECT r.*, c.company_name AS customer_name, i.invoice_no FROM receipts r JOIN customers c USING (customer_id)
                            LEFT JOIN invoices i ON i.invoice_id = r.invoice_id ORDER BY r.received_date DESC, r.receipt_id DESC""").fetchall()


@router.post('/finance/receipts', status_code=201, summary='รับเงิน (ไม่เกินยอดคงค้างของใบแจ้งหนี้) และลงบัญชีอัตโนมัติ')
def create_receipt(body: ReceiptIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                   user: CurrentUser = Depends(require_access('finance:create'))):
    amount = to_baht(body.amount)
    if amount <= 0:
        raise HTTPException(422, 'จำนวนเงินต้องมากกว่า 0 บาทหลังปัดเศษ')
    if body.received_date > now.date():
        raise HTTPException(422, 'วันที่รับเงินต้องไม่อยู่ในอนาคต')
    with map_db_errors(), conn.transaction():
        if conn.execute("SELECT 1 FROM customers WHERE customer_id = %s AND deleted_at IS NULL", (body.customer_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบลูกค้า')
        inv = None
        if body.invoice_id is not None:
            inv = _lock_invoice(conn, body.invoice_id)
            if inv['customer_id'] != body.customer_id:
                raise HTTPException(422, 'ลูกค้าของใบเสร็จต้องตรงกับลูกค้าของใบแจ้งหนี้')
            if inv['status'] not in ('ISSUED', 'PARTIAL', 'OVERDUE'):
                raise HTTPException(409, f'รับเงินได้เฉพาะใบแจ้งหนี้ที่ออกแล้วและยังค้างชำระ (สถานะตอนนี้ {inv["status"]})')
            if body.received_date < inv['issue_date']:
                raise HTTPException(422, 'วันที่รับเงินต้องไม่ก่อนวันที่ออกใบแจ้งหนี้')
            outstanding = conn.execute("SELECT outstanding_amount::bigint AS outstanding_amount FROM v_ar_balance WHERE invoice_id = %s", (body.invoice_id,)).fetchone()['outstanding_amount']
            if amount > outstanding:
                raise HTTPException(409, {'message': 'จำนวนเงินเกินยอดคงค้างของใบแจ้งหนี้', 'outstanding_amount': outstanding, 'amount': amount})
        no = ledger.next_doc_no(conn, 'receipts', body.received_date.year)
        rid = conn.execute("""INSERT INTO receipts (receipt_no, invoice_id, customer_id, received_date, amount, method, reference_no, note)
                              VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING receipt_id""",
                           (no, body.invoice_id, body.customer_id, body.received_date, amount, body.method, body.reference_no, body.note)).fetchone()['receipt_id']
        credit = ledger.AR_ACCOUNT if inv else ledger.OTHER_INCOME
        ledger.record(conn, request, user, body.received_date, f'รับเงิน {no}' + (f' ชำระ {inv["invoice_no"]}' if inv else ' (ไม่อ้างใบแจ้งหนี้)'),
                      [ledger.Line(ledger.BANK_ACCOUNT, debit=amount, description='รับเงิน'),
                       ledger.Line(credit, credit=amount, project_id=inv['project_id'] if inv else None, description='ล้างลูกหนี้' if inv else 'รายได้อื่น')],
                      'RECEIPT', rid)
        if inv:
            left = conn.execute("SELECT outstanding_amount::bigint AS outstanding_amount FROM v_ar_balance WHERE invoice_id = %s", (inv['invoice_id'],)).fetchone()['outstanding_amount']
            conn.execute("UPDATE invoices SET status = %s WHERE invoice_id = %s", ('PAID' if left == 0 else 'PARTIAL', inv['invoice_id']))
        audit(conn, request, user, 'CREATE', 'receipts', no, new={**body.model_dump(), 'amount': amount})
    return conn.execute("SELECT r.*, i.invoice_no FROM receipts r LEFT JOIN invoices i USING (invoice_id) WHERE r.receipt_id = %s", (rid,)).fetchone()


# ---------------- AP: bills / payment vouchers ----------------
BILL_SELECT = """SELECT b.*, s.supplier_name, s.supplier_code, po.po_no, v.paid_amount::bigint AS paid_amount, v.outstanding_amount::bigint AS outstanding_amount,
                        COALESCE((SELECT sum(pv.amount) FROM payment_vouchers pv JOIN approval_requests ar USING (approval_request_id)
                                   WHERE pv.bill_id = b.bill_id AND ar.status IN ('PENDING','RETURNED')), 0)::bigint AS pending_vouchers
                   FROM bills b JOIN suppliers s ON s.supplier_id = b.supplier_id LEFT JOIN purchase_orders po ON po.po_id = b.po_id
                   LEFT JOIN v_ap_balance v ON v.bill_id = b.bill_id"""


@router.get('/finance/suppliers', summary='ผู้ขาย (ใช้ในฟอร์มเจ้าหนี้)')
def suppliers(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('finance:view'))):
    return conn.execute("SELECT supplier_id, supplier_code, supplier_name FROM suppliers ORDER BY supplier_code").fetchall()


@router.get('/finance/bills', summary='บิลเจ้าหนี้ + ยอดคงค้างจาก v_ap_balance')
def list_bills(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('finance:view'))):
    return conn.execute(BILL_SELECT + ' ORDER BY b.bill_date DESC, b.bill_id DESC').fetchall()


def _expense_account(conn: psycopg.Connection, account_id: int) -> None:
    a = conn.execute("SELECT account_type, is_postable, is_active FROM accounts WHERE account_id = %s", (account_id,)).fetchone()
    if a is None or a['account_type'] != 'EXPENSE' or not a['is_postable'] or not a['is_active']:
        raise HTTPException(422, f'บัญชี {account_id} ต้องเป็นบัญชีค่าใช้จ่ายที่ลงรายการได้')


@router.post('/finance/bills', status_code=201, summary='ตั้งเจ้าหนี้ (OPEN) และลงบัญชีอัตโนมัติ')
def create_bill(body: BillIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                user: CurrentUser = Depends(require_access('finance:create'))):
    amount = to_baht(body.amount)
    with map_db_errors(), conn.transaction():
        if conn.execute("SELECT 1 FROM suppliers WHERE supplier_id = %s", (body.supplier_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบผู้ขาย')
        if body.po_id is not None:
            po = conn.execute("SELECT supplier_id, status FROM purchase_orders WHERE po_id = %s", (body.po_id,)).fetchone()
            if po is None or po['supplier_id'] != body.supplier_id:
                raise HTTPException(422, 'ผู้ขายของบิลต้องตรงกับผู้ขายของใบสั่งซื้อ')
            if po['status'] in ('DRAFT', 'CANCELLED'):
                raise HTTPException(409, 'ใบสั่งซื้อยังไม่อนุมัติหรือถูกยกเลิก')
        _expense_account(conn, body.expense_account_id)
        bid = conn.execute("""INSERT INTO bills (bill_no, supplier_id, po_id, bill_date, due_date, amount) VALUES (%s, %s, %s, %s, %s, %s)
                              RETURNING bill_id""", (body.bill_no, body.supplier_id, body.po_id, body.bill_date, body.due_date, amount)).fetchone()['bill_id']
        ledger.record(conn, request, user, body.bill_date, f'ตั้งเจ้าหนี้ {body.bill_no}',
                      [ledger.Line(body.expense_account_id, debit=amount, description='สินค้า/ค่าใช้จ่าย'),
                       ledger.Line(ledger.AP_ACCOUNT, credit=amount, description='เจ้าหนี้การค้า')], 'PURCHASE', bid)
        audit(conn, request, user, 'CREATE', 'bills', body.bill_no, new={**body.model_dump(), 'amount': amount})
    return conn.execute(BILL_SELECT + ' WHERE b.bill_id = %s', (bid,)).fetchone()


VOUCHER_SELECT = """SELECT pv.*, s.supplier_name, b.bill_no, ar.status AS approval_status, ar.current_step_order
                      FROM payment_vouchers pv JOIN suppliers s ON s.supplier_id = pv.supplier_id LEFT JOIN bills b ON b.bill_id = pv.bill_id
                      LEFT JOIN approval_requests ar ON ar.approval_request_id = pv.approval_request_id"""


@router.get('/finance/payment-vouchers', summary='ใบสำคัญจ่าย')
def list_vouchers(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('finance:view'))):
    return conn.execute(VOUCHER_SELECT + ' ORDER BY pv.pay_date DESC, pv.voucher_id DESC').fetchall()


def _check_voucher_amount(conn: psycopg.Connection, bill_id: int, amount: int, exclude_voucher: int = 0) -> dict:
    bill = conn.execute("SELECT * FROM bills WHERE bill_id = %s FOR UPDATE", (bill_id,)).fetchone()
    if bill is None:
        raise HTTPException(422, 'ไม่พบบิลเจ้าหนี้')
    if bill['status'] not in ('OPEN', 'PARTIAL'):
        raise HTTPException(409, f'บิลสถานะ {bill["status"]} จ่ายเพิ่มไม่ได้')
    outstanding = conn.execute("SELECT outstanding_amount::bigint AS outstanding_amount FROM v_ap_balance WHERE bill_id = %s", (bill_id,)).fetchone()['outstanding_amount']
    if exclude_voucher:
        outstanding += conn.execute("SELECT amount FROM payment_vouchers WHERE voucher_id = %s", (exclude_voucher,)).fetchone()['amount']
    if amount > outstanding:
        raise HTTPException(409, {'message': 'จำนวนเงินเกินยอดคงค้างของบิล (รวมใบสำคัญจ่ายที่รออนุมัติ)', 'outstanding_amount': outstanding, 'amount': amount})
    return bill


@router.post('/finance/payment-vouchers', status_code=201, summary='สร้างใบสำคัญจ่ายและส่งอนุมัติ (Workflow PAYMENT: ผู้จัดการการเงิน -> CEO)')
def create_voucher(body: VoucherIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser = Depends(require_access('finance:create', employee_only=True))):
    amount = to_baht(body.amount)
    with map_db_errors(), conn.transaction():
        bill = _check_voucher_amount(conn, body.bill_id, amount)
        if body.pay_date < bill['bill_date']:
            raise HTTPException(422, 'วันที่จ่ายต้องไม่ก่อนวันที่ของบิล')
        no = ledger.next_doc_no(conn, 'payment_vouchers', body.pay_date.year)
        vid = conn.execute("""INSERT INTO payment_vouchers (voucher_no, bill_id, supplier_id, pay_date, amount, method, note)
                              VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING voucher_id""",
                           (no, body.bill_id, bill['supplier_id'], body.pay_date, amount, body.method, body.note)).fetchone()['voucher_id']
        audit(conn, request, user, 'CREATE', 'payment_vouchers', no, new={**body.model_dump(), 'amount': amount})
        rid = workflow.submit(conn, request, user, 'PAYMENT', 'payment_vouchers', vid, note=f'{no} จ่าย {bill["bill_no"]}')
        conn.execute("UPDATE payment_vouchers SET approval_request_id = %s WHERE voucher_id = %s", (rid, vid))
    return conn.execute(VOUCHER_SELECT + ' WHERE pv.voucher_id = %s', (vid,)).fetchone()


@router.post('/finance/payment-vouchers/{voucher_id}/resubmit', summary='แก้ไขใบสำคัญจ่ายที่ถูกส่งกลับแล้วส่งอนุมัติใหม่')
def resubmit_voucher(voucher_id: int, body: VoucherResubmit, request: Request, conn: psycopg.Connection = Depends(get_conn),
                     user: CurrentUser = Depends(require_access('finance:create', employee_only=True))):
    amount = to_baht(body.amount)
    with map_db_errors(), conn.transaction():
        pv = conn.execute(VOUCHER_SELECT + ' WHERE pv.voucher_id = %s FOR UPDATE OF pv', (voucher_id,)).fetchone()
        if pv is None:
            raise HTTPException(404, 'ไม่พบใบสำคัญจ่าย')
        if pv['approval_status'] != 'RETURNED':
            raise HTTPException(409, 'แก้ไขและส่งใหม่ได้เฉพาะใบสำคัญจ่ายที่ถูกส่งกลับแก้ไข')
        bill = _check_voucher_amount(conn, pv['bill_id'], amount, exclude_voucher=voucher_id)
        if body.pay_date < bill['bill_date']:
            raise HTTPException(422, 'วันที่จ่ายต้องไม่ก่อนวันที่ของบิล')
        conn.execute("UPDATE payment_vouchers SET pay_date = %s, amount = %s, method = %s, note = %s WHERE voucher_id = %s",
                     (body.pay_date, amount, body.method, body.note, voucher_id))
        audit(conn, request, user, 'UPDATE', 'payment_vouchers', pv['voucher_no'], old={'amount': pv['amount'], 'pay_date': pv['pay_date']},
              new={'amount': amount, 'pay_date': body.pay_date})
        workflow.submit(conn, request, user, 'PAYMENT', 'payment_vouchers', voucher_id, existing_request_id=pv['approval_request_id'])
    return conn.execute(VOUCHER_SELECT + ' WHERE pv.voucher_id = %s', (voucher_id,)).fetchone()


def voucher_after_final(conn: psycopg.Connection, request: Request, user: CurrentUser, req: dict, outcome: str) -> None:
    """เรียกจาก Workflow เมื่อใบสำคัญจ่ายได้ผลสุดท้าย
    APPROVED: ลงบัญชี Dr เจ้าหนี้ / Cr ธนาคาร และปรับสถานะบิลตามยอดที่อนุมัติแล้ว
    REJECTED: ถอนใบสำคัญจ่ายที่ไม่เคยจ่ายจริงออก (ข้อมูลเดิมเก็บใน audit_logs และประวัติ Workflow) เพื่อคืนยอดคงค้างใน v_ap_balance"""
    pv = conn.execute("SELECT * FROM payment_vouchers WHERE voucher_id = %s::bigint FOR UPDATE", (req['entity_id'],)).fetchone()
    if pv is None:
        raise HTTPException(409, 'ไม่พบใบสำคัญจ่ายต้นทาง')
    if outcome == 'APPROVED':
        ledger.record(conn, request, user, pv['pay_date'], f'จ่ายเจ้าหนี้ {pv["voucher_no"]}',
                      [ledger.Line(ledger.AP_ACCOUNT, debit=pv['amount'], description='ล้างเจ้าหนี้'),
                       ledger.Line(ledger.BANK_ACCOUNT, credit=pv['amount'], description='โอนเงิน')], 'PAYMENT_VOUCHER', pv['voucher_id'])
        if pv['bill_id']:
            bill = conn.execute("SELECT amount FROM bills WHERE bill_id = %s FOR UPDATE", (pv['bill_id'],)).fetchone()
            approved = conn.execute("""SELECT COALESCE(sum(pv.amount), 0) AS s FROM payment_vouchers pv LEFT JOIN approval_requests ar USING (approval_request_id)
                                        WHERE pv.bill_id = %s AND (pv.approval_request_id IS NULL OR ar.status = 'APPROVED')""", (pv['bill_id'],)).fetchone()['s']
            conn.execute("UPDATE bills SET status = %s WHERE bill_id = %s", ('PAID' if approved >= bill['amount'] else 'PARTIAL', pv['bill_id']))
    elif outcome == 'REJECTED':
        conn.execute("DELETE FROM payment_vouchers WHERE voucher_id = %s", (pv['voucher_id'],))
        audit(conn, request, user, 'DELETE', 'payment_vouchers', pv['voucher_no'], old=pv, new={'reason': 'ไม่อนุมัติ (Workflow PAYMENT)'})


# ---------------- expenses (เบิกค่าใช้จ่าย) ----------------
EXPENSE_SELECT = """SELECT x.*, e.full_name AS claimed_by_name, a.account_code, a.account_name, p.project_name,
                           ar.status AS approval_status, ar.current_step_order
                      FROM expenses x LEFT JOIN employees e ON e.emp_id = x.claimed_by_emp_id LEFT JOIN accounts a ON a.account_id = x.account_id
                      LEFT JOIN projects p ON p.project_id = x.project_id LEFT JOIN approval_requests ar ON ar.approval_request_id = x.approval_request_id"""


@router.get('/finance/expense-accounts', summary='บัญชีค่าใช้จ่ายที่ใช้เบิกได้ (สำหรับฟอร์มของพนักงาน)')
def expense_accounts(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access(employee_only=True))):
    return conn.execute("""SELECT account_id, account_code, account_name FROM accounts
                            WHERE account_type = 'EXPENSE' AND is_postable AND is_active AND account_id NOT IN (5100, 5110, 5600)
                            ORDER BY account_code""").fetchall()


@router.get('/finance/expenses', summary='รายการเบิกค่าใช้จ่าย (mine = ของฉัน, all = ทั้งหมดต้องมี finance:view)')
def list_expenses(scope: str = Query(default='mine', pattern='^(mine|all)$'), status: str | None = Query(default=None, pattern='^(DRAFT|SUBMITTED|APPROVED|REJECTED|PAID)$'),
                  conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    sql, params = EXPENSE_SELECT + ' WHERE TRUE', {}
    if scope == 'all':
        if not user.can('finance:view'):
            raise HTTPException(403, 'ดูรายการเบิกของทุกคนต้องมีสิทธิ์ finance:view')
    else:
        sql += ' AND x.claimed_by_emp_id = %(emp)s'; params['emp'] = user.emp_id
    if status:
        sql += ' AND x.status = %(s)s'; params['s'] = status
    return conn.execute(sql + ' ORDER BY x.expense_date DESC, x.expense_id DESC', params).fetchall()


def _expense_body(conn: psycopg.Connection, body: ExpenseIn, today: date) -> int:
    amount = to_baht(body.amount)
    if amount <= 0:
        raise HTTPException(422, 'จำนวนเงินต้องมากกว่า 0 บาทหลังปัดเศษ')
    if body.expense_date > today:
        raise HTTPException(422, 'วันที่ค่าใช้จ่ายต้องไม่อยู่ในอนาคต')
    if body.account_id in (5100, 5110, 5600):
        raise HTTPException(422, 'บัญชีเงินเดือน/ค่าเสื่อมราคาใช้เบิกไม่ได้')
    _expense_account(conn, body.account_id)
    if body.project_id and conn.execute("SELECT 1 FROM projects WHERE project_id = %s AND deleted_at IS NULL", (body.project_id,)).fetchone() is None:
        raise HTTPException(422, f'ไม่พบโครงการ {body.project_id}')
    return amount


@router.post('/finance/expenses', status_code=201, summary='บันทึกคำขอเบิกค่าใช้จ่าย (DRAFT)')
def create_expense(body: ExpenseIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                   user: CurrentUser = Depends(require_access(employee_only=True))):
    with map_db_errors(), conn.transaction():
        amount = _expense_body(conn, body, now.date())
        no = ledger.next_doc_no(conn, 'expenses', body.expense_date.year)
        xid = conn.execute("""INSERT INTO expenses (expense_no, expense_date, category, amount, description, project_id, claimed_by_emp_id, account_id, status)
                              VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'DRAFT') RETURNING expense_id""",
                           (no, body.expense_date, body.category, amount, body.description, body.project_id, user.emp_id, body.account_id)).fetchone()['expense_id']
        audit(conn, request, user, 'CREATE', 'expenses', no, new={**body.model_dump(), 'amount': amount})
    return conn.execute(EXPENSE_SELECT + ' WHERE x.expense_id = %s', (xid,)).fetchone()


def _own_expense(conn: psycopg.Connection, user: CurrentUser, xid: int) -> dict:
    row = conn.execute("""SELECT x.*, ar.status AS approval_status FROM expenses x LEFT JOIN approval_requests ar USING (approval_request_id)
                           WHERE x.expense_id = %s FOR UPDATE OF x""", (xid,)).fetchone()
    if row is None or row['claimed_by_emp_id'] != user.emp_id:
        raise HTTPException(404, 'ไม่พบรายการเบิก')
    return row


@router.put('/finance/expenses/{expense_id}', summary='แก้ไขคำขอเบิกของตนเอง (เฉพาะ DRAFT)')
def update_expense(expense_id: int, body: ExpenseIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                   user: CurrentUser = Depends(require_access(employee_only=True))):
    with map_db_errors(), conn.transaction():
        old = _own_expense(conn, user, expense_id)
        if old['status'] != 'DRAFT':
            raise HTTPException(409, f'แก้ไขได้เฉพาะรายการร่าง (สถานะตอนนี้ {old["status"]})')
        amount = _expense_body(conn, body, now.date())
        conn.execute("""UPDATE expenses SET expense_date = %s, category = %s, amount = %s, description = %s, project_id = %s, account_id = %s
                         WHERE expense_id = %s""", (body.expense_date, body.category, amount, body.description, body.project_id, body.account_id, expense_id))
        audit(conn, request, user, 'UPDATE', 'expenses', old['expense_no'], old={'amount': old['amount'], 'expense_date': old['expense_date']},
              new={'amount': amount, 'expense_date': body.expense_date})
    return conn.execute(EXPENSE_SELECT + ' WHERE x.expense_id = %s', (expense_id,)).fetchone()


@router.post('/finance/expenses/{expense_id}/submit', summary='ส่งคำขอเบิกเข้า Workflow EXPENSE (หัวหน้างาน -> ผู้จัดการการเงิน)')
def submit_expense(expense_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser = Depends(require_access(employee_only=True))):
    with map_db_errors(), conn.transaction():
        x = _own_expense(conn, user, expense_id)
        if x['status'] != 'DRAFT':
            raise HTTPException(409, f'ส่งได้เฉพาะรายการร่าง (สถานะตอนนี้ {x["status"]})')
        existing = x['approval_request_id'] if x['approval_status'] == 'RETURNED' else None
        rid = workflow.submit(conn, request, user, 'EXPENSE', 'expenses', expense_id, note=x['expense_no'], existing_request_id=existing)
        conn.execute("UPDATE expenses SET status = 'SUBMITTED', approval_request_id = %s WHERE expense_id = %s", (rid, expense_id))
        audit(conn, request, user, 'SUBMIT', 'expenses', x['expense_no'], old={'status': 'DRAFT'}, new={'status': 'SUBMITTED', 'approval_request_id': rid})
    return conn.execute(EXPENSE_SELECT + ' WHERE x.expense_id = %s', (expense_id,)).fetchone()


@router.post('/finance/expenses/{expense_id}/pay', summary='จ่ายเงินเบิกที่อนุมัติแล้ว (APPROVED -> PAID) และลงบัญชีอัตโนมัติ')
def pay_expense(expense_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                user: CurrentUser = Depends(require_access('finance:create'))):
    with map_db_errors(), conn.transaction():
        x = conn.execute("SELECT * FROM expenses WHERE expense_id = %s FOR UPDATE", (expense_id,)).fetchone()
        if x is None:
            raise HTTPException(404, 'ไม่พบรายการเบิก')
        if x['status'] != 'APPROVED':
            raise HTTPException(409, f'จ่ายได้เฉพาะรายการที่อนุมัติแล้ว (สถานะตอนนี้ {x["status"]})')
        if x['claimed_by_emp_id'] == user.emp_id:
            raise HTTPException(403, 'จ่ายเงินเบิกของตนเองไม่ได้ (แบ่งแยกหน้าที่)')
        ledger.record(conn, request, user, now.date(), f'จ่ายค่าใช้จ่าย {x["expense_no"]}',
                      [ledger.Line(x['account_id'], debit=x['amount'], project_id=x['project_id'], description=x['category']),
                       ledger.Line(ledger.BANK_ACCOUNT, credit=x['amount'], description='จ่ายเงิน')], 'EXPENSE', expense_id)
        conn.execute("UPDATE expenses SET status = 'PAID' WHERE expense_id = %s", (expense_id,))
        audit(conn, request, user, 'PAY', 'expenses', x['expense_no'], old={'status': 'APPROVED'}, new={'status': 'PAID'})
    return conn.execute(EXPENSE_SELECT + ' WHERE x.expense_id = %s', (expense_id,)).fetchone()
