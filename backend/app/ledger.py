"""บัญชีแยกประเภทกลาง: เลขที่เอกสาร และสมุดรายวัน (journal_entries + journal_lines)

กติกา (Service ตรวจก่อนเพื่อให้ข้อความชัด และ trigger ในฐานข้อมูลตรวจซ้ำอีกชั้น)
- สร้างเป็น DRAFT ก่อนเสมอ แล้วค่อย POST
- POST ได้เมื่อ เดบิต = เครดิต > 0, ทุกบรรทัดลงบัญชี is_postable และ is_active, วันที่อยู่ในปีงบประมาณที่ยังไม่ปิด
- รายการที่ POSTED แล้วแก้/ลบไม่ได้: แก้ด้วยรายการกลับบัญชี (REVERSAL) ที่เป็นกระจกของรายการเดิมทุกบรรทัดเท่านั้น
- เงินทุกบรรทัดเป็นบาทเต็ม (Decimal + ROUND_HALF_UP ผ่าน app/money.py)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import psycopg
from fastapi import HTTPException, Request

from .audit import audit
from .money import to_baht
from .security import CurrentUser

# ตารางที่ออกเลขอัตโนมัติ: ชื่อตาราง/คอลัมน์เป็นค่าคงที่ (ไม่ได้มาจากผู้ใช้)
DOC_NUMBERS = {
    'journal_entries': ('entry_no', 'JV', 4), 'invoices': ('invoice_no', 'IV', 4), 'receipts': ('receipt_no', 'RC', 4),
    'payment_vouchers': ('voucher_no', 'PV', 3), 'expenses': ('expense_no', 'EX', 3), 'quotations': ('quotation_no', 'QT', 3),
    'contracts': ('contract_no', 'CT', 3), 'customers': ('customer_code', 'C', 3),
    'purchase_requisitions': ('pr_no', 'PR', 3), 'purchase_orders': ('po_no', 'PO', 3), 'goods_receipts': ('gr_no', 'GR', 3),
    'stock_counts': ('count_no', 'SC', 3), 'support_tickets': ('ticket_no', 'TK', 4), 'assets': ('asset_code', 'AS', 3),
    'documents': ('document_no', 'DOC', 3),
}
AR_ACCOUNT, AP_ACCOUNT, BANK_ACCOUNT, VAT_OUTPUT, OTHER_INCOME = 1200, 2100, 1110, 2200, 4900


def next_doc_no(conn: psycopg.Connection, table: str, year: int | None = None, prefix: str | None = None) -> str:
    """เลขถัดไปรูปแบบ PREFIX-YYYY-NNNN (ลูกค้า: C001) ล็อกด้วย advisory lock ระดับ transaction กันเลขซ้ำ"""
    col, default_prefix, width = DOC_NUMBERS[table]
    prefix = prefix or default_prefix
    head = f'{prefix}-{year}-' if year else prefix
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f'docno:{table}:{head}',))
    rows = conn.execute(f"SELECT {col} AS no FROM {table} WHERE {col} LIKE %s", (head + '%',)).fetchall()
    pattern = re.compile(re.escape(head) + r'([0-9]+)$')
    nums = [int(m.group(1)) for r in rows if (m := pattern.match(r['no']))]
    return f'{head}{(max(nums) if nums else 0) + 1:0{width}d}'


@dataclass(frozen=True)
class Line:
    account_id: int
    debit: int = 0
    credit: int = 0
    project_id: str | None = None
    description: str | None = None


def normalize_lines(raw: list[dict]) -> list[Line]:
    """แปลงจำนวนเงินเป็นบาทเต็ม (ROUND_HALF_UP) และตรวจว่าแต่ละบรรทัดเป็นเดบิตหรือเครดิตอย่างใดอย่างหนึ่ง"""
    lines = []
    for i, r in enumerate(raw, 1):
        d, c = to_baht(r.get('debit') or 0), to_baht(r.get('credit') or 0)
        if d < 0 or c < 0 or (d > 0) == (c > 0):
            raise HTTPException(422, f'บรรทัดที่ {i}: ต้องมีเดบิตหรือเครดิต (มากกว่า 0) อย่างใดอย่างหนึ่ง')
        lines.append(Line(r['account_id'], d, c, r.get('project_id'), r.get('description')))
    return lines


def check_lines(conn: psycopg.Connection, lines: list[Line]) -> None:
    if len(lines) < 2:
        raise HTTPException(422, 'สมุดรายวันต้องมีอย่างน้อย 2 บรรทัด')
    ids = sorted({ln.account_id for ln in lines})
    ok = {r['account_id']: r for r in conn.execute(
        "SELECT account_id, account_code, is_postable, is_active FROM accounts WHERE account_id = ANY(%s)", (ids,)).fetchall()}
    for aid in ids:
        a = ok.get(aid)
        if a is None:
            raise HTTPException(422, f'ไม่พบบัญชี {aid}')
        if not a['is_postable'] or not a['is_active']:
            raise HTTPException(422, f'บัญชี {a["account_code"]} เป็นบัญชีคุมหรือปิดใช้งาน ลงรายการไม่ได้ (is_postable = FALSE)')
    projects = sorted({ln.project_id for ln in lines if ln.project_id})
    if projects:
        found = {r['project_id'] for r in conn.execute("SELECT project_id FROM projects WHERE project_id = ANY(%s)", (projects,)).fetchall()}
        if set(projects) - found:
            raise HTTPException(422, f'ไม่พบโครงการ {", ".join(sorted(set(projects) - found))}')


def totals(lines: list[Line]) -> tuple[int, int]:
    return sum(ln.debit for ln in lines), sum(ln.credit for ln in lines)


def check_balanced(lines: list[Line]) -> None:
    d, c = totals(lines)
    if d != c or d == 0:
        raise HTTPException(422, {'message': 'สมุดรายวันไม่สมดุล (เดบิตต้องเท่ากับเครดิตและมากกว่า 0)', 'debit': d, 'credit': c})


def check_open_year(conn: psycopg.Connection, d: date) -> None:
    fy = conn.execute("SELECT year_no, is_closed FROM fiscal_years WHERE %s BETWEEN start_date AND end_date", (d,)).fetchone()
    if fy is None:
        raise HTTPException(422, f'วันที่ {d.isoformat()} ไม่อยู่ในปีงบประมาณที่ตั้งไว้')
    if fy['is_closed']:
        raise HTTPException(409, f'ปีงบประมาณ {fy["year_no"]} ปิดแล้ว ลงบัญชีวันที่ {d.isoformat()} ไม่ได้')


def insert_draft(conn: psycopg.Connection, user: CurrentUser, entry_date: date, description: str, lines: list[Line],
                 source_type: str = 'MANUAL', source_id: str | int | None = None, reverses: int | None = None) -> int:
    check_lines(conn, lines)
    jid = conn.execute("""INSERT INTO journal_entries (entry_no, entry_date, description, source_type, source_id, reverses_entry_id, created_by_user_id)
                          VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING journal_entry_id""",
                       (next_doc_no(conn, 'journal_entries', entry_date.year), entry_date, description[:300], source_type,
                        None if source_id is None else str(source_id), reverses, user.user_id)).fetchone()['journal_entry_id']
    write_lines(conn, jid, lines)
    return jid


def write_lines(conn: psycopg.Connection, jid: int, lines: list[Line]) -> None:
    for ln in lines:
        conn.execute("INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit, project_id, description) VALUES (%s, %s, %s, %s, %s, %s)",
                     (jid, ln.account_id, ln.debit, ln.credit, ln.project_id, ln.description))


def post(conn: psycopg.Connection, request: Request, user: CurrentUser, jid: int) -> None:
    """DRAFT -> POSTED (ตรวจซ้ำที่ Service แล้ว trigger ตรวจอีกชั้น)"""
    je = conn.execute("SELECT entry_no, entry_date, status FROM journal_entries WHERE journal_entry_id = %s FOR UPDATE", (jid,)).fetchone()
    if je is None:
        raise HTTPException(404, 'ไม่พบสมุดรายวัน')
    if je['status'] != 'DRAFT':
        raise HTTPException(409, f'สมุดรายวัน {je["entry_no"]} POSTED แล้ว')
    lines = [Line(**{k: r[k] for k in ('account_id', 'debit', 'credit', 'project_id', 'description')})
             for r in conn.execute("SELECT * FROM journal_lines WHERE journal_entry_id = %s", (jid,)).fetchall()]
    check_balanced(lines)
    check_lines(conn, lines)
    check_open_year(conn, je['entry_date'])
    conn.execute("UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = %s", (jid,))
    d, _ = totals(lines)
    audit(conn, request, user, 'POST', 'journal_entries', je['entry_no'], old={'status': 'DRAFT'}, new={'status': 'POSTED', 'amount': d})


def record(conn: psycopg.Connection, request: Request, user: CurrentUser, entry_date: date, description: str, lines: list[Line],
           source_type: str, source_id: str | int | None) -> int:
    """สร้างและ POST ทันที (ใช้กับเอกสารย่อย: ใบแจ้งหนี้ ใบเสร็จ เจ้าหนี้ ใบสำคัญจ่าย เบิกค่าใช้จ่าย)"""
    check_balanced(lines)
    check_open_year(conn, entry_date)
    jid = insert_draft(conn, user, entry_date, description, lines, source_type, source_id)
    post(conn, request, user, jid)
    return jid


def reverse(conn: psycopg.Connection, request: Request, user: CurrentUser, jid: int, entry_date: date, description: str | None = None) -> int:
    """สร้างรายการกลับบัญชีแบบกระจก (สลับเดบิต/เครดิตทุกบรรทัด) แล้ว POST"""
    je = conn.execute("SELECT * FROM journal_entries WHERE journal_entry_id = %s FOR UPDATE", (jid,)).fetchone()
    if je is None:
        raise HTTPException(404, 'ไม่พบสมุดรายวัน')
    if je['status'] != 'POSTED':
        raise HTTPException(409, 'กลับรายการได้เฉพาะรายการที่ POSTED แล้ว (รายการ DRAFT แก้ไขหรือลบได้โดยตรง)')
    if je['source_type'] == 'REVERSAL':
        raise HTTPException(409, 'รายการนี้เป็นรายการกลับบัญชีอยู่แล้ว')
    if conn.execute("SELECT 1 FROM journal_entries WHERE reverses_entry_id = %s", (jid,)).fetchone():
        raise HTTPException(409, f'รายการ {je["entry_no"]} ถูกกลับรายการไปแล้ว')
    if entry_date < je['entry_date']:
        raise HTTPException(422, 'วันที่กลับรายการต้องไม่ก่อนวันที่ของรายการเดิม')
    check_open_year(conn, entry_date)
    mirror = [Line(r['account_id'], r['credit'], r['debit'], r['project_id'], f'กลับรายการ: {r["description"] or ""}'[:300])
              for r in conn.execute("SELECT * FROM journal_lines WHERE journal_entry_id = %s ORDER BY journal_line_id", (jid,)).fetchall()]
    rid = insert_draft(conn, user, entry_date, description or f'กลับรายการ {je["entry_no"]}', mirror, 'REVERSAL', je['entry_no'], reverses=jid)
    post(conn, request, user, rid)
    audit(conn, request, user, 'REVERSE', 'journal_entries', je['entry_no'], new={'reversal_entry_id': rid, 'entry_date': entry_date})
    return rid


def entry_for(conn: psycopg.Connection, source_type: str, source_id: str | int) -> dict | None:
    """รายการบัญชีล่าสุดของเอกสารต้นทางที่ยังไม่ถูกกลับรายการ"""
    return conn.execute("""SELECT je.* FROM journal_entries je
                            WHERE je.source_type = %s AND je.source_id = %s AND je.status = 'POSTED'
                              AND NOT EXISTS (SELECT 1 FROM journal_entries r WHERE r.reverses_entry_id = je.journal_entry_id)
                            ORDER BY je.journal_entry_id DESC LIMIT 1""", (source_type, str(source_id))).fetchone()


def vat_rate(conn: psycopg.Connection) -> Decimal:
    row = conn.execute("SELECT rate_value FROM payroll_settings WHERE setting_key = 'vat_rate_pct'").fetchone()
    return Decimal(row['rate_value']) if row and row['rate_value'] is not None else Decimal(7)
