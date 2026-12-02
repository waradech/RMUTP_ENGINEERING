"""CRM & งานขาย: ลูกค้า ผู้ติดต่อ ประวัติการติดต่อ Leads Opportunities (Pipeline) ใบเสนอราคา และสัญญา

สิทธิ์: crm:view ดู / crm:create เพิ่ม / crm:update แก้ไข / crm:delete ยกเลิก (soft delete)
ใบเสนอราคา
- ยอดแต่ละบรรทัด = ปัด(จำนวน x ราคาต่อหน่วย) ด้วย Decimal + ROUND_HALF_UP, ยอดรวม = ผลรวมบรรทัด,
  VAT = ปัด(ยอดรวม x อัตรา VAT จำลอง) และยอดสุทธิ = ยอดรวม + VAT (ตารางไม่เก็บยอดซ้ำ คำนวณจากรายการเสมอ)
- DRAFT -> ส่งอนุมัติผ่าน Workflow QUOTATION (SALES_MANAGER) -> อนุมัติแล้วเป็น SENT -> ACCEPTED / REJECTED / EXPIRED
- แก้ไขได้เฉพาะ DRAFT ที่ไม่ได้รออนุมัติ; ถูกส่งกลับแก้ไขยังเป็น DRAFT แก้แล้วส่งใหม่ได้
"""
from __future__ import annotations

from datetime import date, datetime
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

router = APIRouter(tags=['crm'])
STAGES = ('PROSPECT', 'QUALIFICATION', 'PROPOSAL', 'NEGOTIATION', 'WON', 'LOST')
LEAD_FLOW = {'NEW': {'CONTACTED', 'QUALIFIED', 'LOST'}, 'CONTACTED': {'QUALIFIED', 'LOST'}, 'QUALIFIED': {'LOST'}}
CONTRACT_FLOW = {'DRAFT': {'ACTIVE', 'TERMINATED'}, 'ACTIVE': {'COMPLETED', 'TERMINATED'}}


# ---------------- การคำนวณยอดใบเสนอราคา (pure) ----------------
def line_total(quantity: Decimal, unit_price: int) -> int:
    return to_baht(Decimal(quantity) * Decimal(unit_price))


def quote_totals(items: list[dict], vat_rate: Decimal) -> dict:
    subtotal = sum((line_total(i['quantity'], i['unit_price']) for i in items), 0)
    vat = percent_of(subtotal, vat_rate)
    return {'subtotal': subtotal, 'vat_rate_pct': vat_rate, 'vat_amount': vat, 'total_amount': subtotal + vat}


# ---------------- schemas ----------------
class CustomerIn(Strict):
    company_name: str = Field(min_length=1, max_length=200)
    tax_id: str | None = Field(default=None, max_length=20, pattern=r'^[0-9-]*$')
    industry: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=150, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    status: str = Field(default='PROSPECT', pattern='^(ACTIVE|INACTIVE|PROSPECT)$')


class CustomerPatch(Strict):
    company_name: str | None = Field(default=None, min_length=1, max_length=200)
    tax_id: str | None = Field(default=None, max_length=20, pattern=r'^[0-9-]*$')
    industry: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=150, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    status: str | None = Field(default=None, pattern='^(ACTIVE|INACTIVE|PROSPECT)$')


class ContactIn(Strict):
    full_name: str = Field(min_length=1, max_length=150)
    job_title: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=150, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    phone: str | None = Field(default=None, max_length=30)
    is_primary: bool = False


class ContactPatch(Strict):
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    job_title: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=150, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    phone: str | None = Field(default=None, max_length=30)
    is_primary: bool | None = None


class InteractionIn(Strict):
    interaction_type: str = Field(pattern='^(CALL|EMAIL|MEETING|NOTE)$')
    subject: str = Field(min_length=1, max_length=200)
    detail: str | None = Field(default=None, max_length=4000)
    contact_id: int | None = Field(default=None, gt=0)
    interacted_at: datetime | None = Field(default=None, description='ไม่ระบุ = ตอนนี้')


class LeadIn(Strict):
    company_name: str = Field(min_length=1, max_length=200)
    contact_name: str | None = Field(default=None, max_length=150)
    email: str | None = Field(default=None, max_length=150, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    phone: str | None = Field(default=None, max_length=30)
    source: str | None = Field(default=None, max_length=50)
    owner_emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')


class LeadPatch(Strict):
    status: str | None = Field(default=None, pattern='^(NEW|CONTACTED|QUALIFIED|LOST)$')
    contact_name: str | None = Field(default=None, max_length=150)
    email: str | None = Field(default=None, max_length=150, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    phone: str | None = Field(default=None, max_length=30)
    owner_emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')


class OpportunityIn(Strict):
    customer_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    stage: str = Field(default='PROSPECT', pattern='^(PROSPECT|QUALIFICATION|PROPOSAL|NEGOTIATION)$')
    expected_value: Decimal = Field(default=Decimal(0), ge=0)
    probability_pct: int = Field(default=10, ge=0, le=100)
    expected_close_date: date | None = None
    owner_emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')


class ConvertIn(Strict):
    customer_id: int | None = Field(default=None, gt=0, description='ไม่ระบุ = สร้างลูกค้าใหม่จากข้อมูล Lead')
    title: str = Field(min_length=1, max_length=200)
    expected_value: Decimal = Field(default=Decimal(0), ge=0)
    probability_pct: int = Field(default=20, ge=0, le=100)
    expected_close_date: date | None = None


class OpportunityPatch(Strict):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    stage: str | None = Field(default=None, pattern='^(PROSPECT|QUALIFICATION|PROPOSAL|NEGOTIATION|WON|LOST)$')
    expected_value: Decimal | None = Field(default=None, ge=0)
    probability_pct: int | None = Field(default=None, ge=0, le=100)
    expected_close_date: date | None = None
    owner_emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')


class QuoteItemIn(Strict):
    service_id: int | None = Field(default=None, gt=0)
    description: str = Field(min_length=1, max_length=300)
    quantity: Decimal = Field(gt=0, le=Decimal('99999999.99'), decimal_places=2)
    unit_price: Decimal | None = Field(default=None, ge=0, description='ไม่ระบุ = ราคาจาก services_catalog (ปัดเป็นบาทเต็ม)')


class QuotationIn(Strict):
    customer_id: int = Field(gt=0)
    opportunity_id: int | None = Field(default=None, gt=0)
    issue_date: date
    valid_until: date | None = None
    items: list[QuoteItemIn] = Field(min_length=1, max_length=50)

    @model_validator(mode='after')
    def dates(self):
        if self.valid_until and self.valid_until < self.issue_date:
            raise ValueError('valid_until ต้องไม่ก่อน issue_date')
        return self


class QuoteResult(Strict):
    status: str = Field(pattern='^(ACCEPTED|REJECTED|EXPIRED)$')


class ContractIn(Strict):
    customer_id: int = Field(gt=0)
    quotation_id: int | None = Field(default=None, gt=0)
    project_id: str | None = Field(default=None, pattern=r'^P[0-9]{3,6}$')
    start_date: date
    end_date: date | None = None
    contract_value: Decimal | None = Field(default=None, ge=0, description='ไม่ระบุ = ยอดก่อน VAT ของใบเสนอราคา')
    status: str = Field(default='DRAFT', pattern='^(DRAFT|ACTIVE)$')

    @model_validator(mode='after')
    def dates(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError('end_date ต้องไม่ก่อน start_date')
        return self


class ContractPatch(Strict):
    status: str | None = Field(default=None, pattern='^(ACTIVE|COMPLETED|TERMINATED)$')
    end_date: date | None = None
    contract_value: Decimal | None = Field(default=None, ge=0)


# ---------------- helpers ----------------
def _customer(conn: psycopg.Connection, cid: int, lock: bool = False) -> dict:
    row = conn.execute('SELECT * FROM customers WHERE customer_id = %s AND deleted_at IS NULL' + (' FOR UPDATE' if lock else ''), (cid,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบลูกค้า')
    return row


def _active_emp(conn: psycopg.Connection, emp_id: str | None) -> None:
    if emp_id and conn.execute("SELECT 1 FROM employees WHERE emp_id = %s AND status = 'ACTIVE' AND deleted_at IS NULL", (emp_id,)).fetchone() is None:
        raise HTTPException(422, f'ไม่พบพนักงานที่ทำงานอยู่ {emp_id}')


def _apply(conn: psycopg.Connection, table: str, pk: str, pk_value, new: dict) -> None:
    """UPDATE จาก dict ที่ผ่าน Pydantic แล้ว (ชื่อคอลัมน์มาจาก schema ไม่ได้มาจากผู้ใช้โดยตรง)"""
    sets = ', '.join(f'{k} = %({k})s' for k in new)
    conn.execute(f'UPDATE {table} SET {sets} WHERE {pk} = %(__pk)s', {**new, '__pk': pk_value})


def weighted(value: int, pct: int) -> int:
    return to_baht(Decimal(value) * Decimal(pct) / 100)


# ---------------- customers ----------------
CUSTOMER_LIST = """
SELECT c.customer_id, c.customer_code, c.company_name, c.industry, c.phone, c.email, c.status,
       (SELECT count(*) FROM customer_contacts x WHERE x.customer_id = c.customer_id AND x.deleted_at IS NULL)::int AS contacts,
       (SELECT count(*) FROM opportunities o WHERE o.customer_id = c.customer_id AND o.stage NOT IN ('WON','LOST'))::int AS open_opportunities,
       COALESCE((SELECT sum(o.expected_value) FROM opportunities o WHERE o.customer_id = c.customer_id AND o.stage NOT IN ('WON','LOST')), 0)::bigint AS pipeline_value,
       (SELECT count(*) FROM contracts k WHERE k.customer_id = c.customer_id AND k.status = 'ACTIVE')::int AS active_contracts,
       (SELECT max(i.interacted_at) FROM interaction_logs i WHERE i.customer_id = c.customer_id) AS last_interaction
  FROM customers c WHERE c.deleted_at IS NULL"""


@router.get('/crm/customers', summary='รายชื่อลูกค้า')
def list_customers(q: str | None = Query(default=None, max_length=100), status: str | None = Query(default=None, pattern='^(ACTIVE|INACTIVE|PROSPECT)$'),
                   conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('crm:view'))):
    sql, params = CUSTOMER_LIST, {}
    if q:
        sql += r" AND (c.company_name ILIKE %(q)s ESCAPE '\' OR c.customer_code ILIKE %(q)s ESCAPE '\')"
        params['q'] = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    if status:
        sql += ' AND c.status = %(status)s'; params['status'] = status
    return conn.execute(sql + ' ORDER BY c.customer_code', params).fetchall()


@router.get('/crm/customers/{customer_id}', summary='รายละเอียดลูกค้า: ผู้ติดต่อ ประวัติการติดต่อ โอกาสขาย ใบเสนอราคา สัญญา โครงการ')
def get_customer(customer_id: int, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access('crm:view'))):
    c = _customer(conn, customer_id)
    c['contacts'] = conn.execute("SELECT * FROM customer_contacts WHERE customer_id = %s AND deleted_at IS NULL ORDER BY is_primary DESC, contact_id",
                                 (customer_id,)).fetchall()
    c['interactions'] = conn.execute("""SELECT i.*, e.full_name AS emp_name, x.full_name AS contact_name FROM interaction_logs i
                                          LEFT JOIN employees e ON e.emp_id = i.emp_id LEFT JOIN customer_contacts x ON x.contact_id = i.contact_id
                                         WHERE i.customer_id = %s ORDER BY i.interacted_at DESC LIMIT 100""", (customer_id,)).fetchall()
    c['opportunities'] = conn.execute(OPP_SELECT + ' WHERE o.customer_id = %s ORDER BY o.created_at DESC', (customer_id,)).fetchall()
    c['quotations'] = [_with_totals(conn, q) for q in conn.execute(QUOTE_SELECT + ' WHERE q.customer_id = %s ORDER BY q.issue_date DESC', (customer_id,)).fetchall()]
    c['contracts'] = conn.execute(CONTRACT_SELECT + ' WHERE k.customer_id = %s ORDER BY k.start_date DESC', (customer_id,)).fetchall()
    c['projects'] = conn.execute("SELECT project_id, project_name, status, project_value FROM projects WHERE customer_id = %s AND deleted_at IS NULL ORDER BY project_id",
                                 (customer_id,)).fetchall()
    return c


@router.post('/crm/customers', status_code=201, summary='เพิ่มลูกค้า')
def create_customer(body: CustomerIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                    user: CurrentUser = Depends(require_access('crm:create'))):
    with map_db_errors(), conn.transaction():
        code = ledger.next_doc_no(conn, 'customers')
        cid = conn.execute("""INSERT INTO customers (customer_code, company_name, tax_id, industry, address, phone, email, status)
                              VALUES (%(code)s, %(company_name)s, %(tax_id)s, %(industry)s, %(address)s, %(phone)s, %(email)s, %(status)s)
                              RETURNING customer_id""", {**body.model_dump(), 'code': code}).fetchone()['customer_id']
        audit(conn, request, user, 'CREATE', 'customers', cid, new={'customer_code': code, **body.model_dump()})
    return get_customer(cid, conn, user)


@router.patch('/crm/customers/{customer_id}', summary='แก้ไขข้อมูลลูกค้า')
def update_customer(customer_id: int, body: CustomerPatch, request: Request, conn: psycopg.Connection = Depends(get_conn),
                    user: CurrentUser = Depends(require_access('crm:update'))):
    new = body.model_dump(exclude_unset=True)
    if not new:
        raise HTTPException(422, 'ไม่มีข้อมูลที่จะแก้ไข')
    if new.get('company_name', 1) is None or new.get('status', 1) is None:
        raise HTTPException(422, 'company_name และ status ต้องไม่เป็นค่าว่าง')
    with map_db_errors(), conn.transaction():
        old = _customer(conn, customer_id, lock=True)
        _apply(conn, 'customers', 'customer_id', customer_id, new)
        audit(conn, request, user, 'UPDATE', 'customers', customer_id, old={k: old[k] for k in new}, new=new)
    return get_customer(customer_id, conn, user)


# ---------------- contacts / interactions ----------------
def _set_primary(conn: psycopg.Connection, customer_id: int, contact_id: int) -> None:
    conn.execute("UPDATE customer_contacts SET is_primary = FALSE WHERE customer_id = %s AND contact_id <> %s AND is_primary", (customer_id, contact_id))


@router.post('/crm/customers/{customer_id}/contacts', status_code=201, summary='เพิ่มผู้ติดต่อ')
def add_contact(customer_id: int, body: ContactIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                user: CurrentUser = Depends(require_access('crm:create'))):
    with map_db_errors(), conn.transaction():
        _customer(conn, customer_id, lock=True)
        row = conn.execute("""INSERT INTO customer_contacts (customer_id, full_name, job_title, email, phone, is_primary)
                              VALUES (%(cid)s, %(full_name)s, %(job_title)s, %(email)s, %(phone)s, %(is_primary)s) RETURNING *""",
                           {**body.model_dump(), 'cid': customer_id}).fetchone()
        if body.is_primary:
            _set_primary(conn, customer_id, row['contact_id'])
        audit(conn, request, user, 'CREATE', 'customer_contacts', row['contact_id'], new=row)
    return row


def _contact(conn: psycopg.Connection, contact_id: int) -> dict:
    row = conn.execute("""SELECT x.* FROM customer_contacts x JOIN customers c USING (customer_id)
                           WHERE x.contact_id = %s AND x.deleted_at IS NULL AND c.deleted_at IS NULL FOR UPDATE OF x""", (contact_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบผู้ติดต่อ')
    return row


@router.patch('/crm/contacts/{contact_id}', summary='แก้ไขผู้ติดต่อ')
def update_contact(contact_id: int, body: ContactPatch, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser = Depends(require_access('crm:update'))):
    new = body.model_dump(exclude_unset=True)
    if not new or new.get('full_name', 1) is None or new.get('is_primary', 1) is None:
        raise HTTPException(422, 'ไม่มีข้อมูลที่จะแก้ไข หรือส่งค่าว่างในช่องบังคับ')
    with map_db_errors(), conn.transaction():
        old = _contact(conn, contact_id)
        _apply(conn, 'customer_contacts', 'contact_id', contact_id, new)
        if new.get('is_primary'):
            _set_primary(conn, old['customer_id'], contact_id)
        audit(conn, request, user, 'UPDATE', 'customer_contacts', contact_id, old={k: old[k] for k in new}, new=new)
        return conn.execute("SELECT * FROM customer_contacts WHERE contact_id = %s", (contact_id,)).fetchone()


@router.delete('/crm/contacts/{contact_id}', status_code=204, summary='ยกเลิกผู้ติดต่อ (soft delete ประวัติการติดต่อยังอยู่)')
def delete_contact(contact_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser = Depends(require_access('crm:delete'))):
    with map_db_errors(), conn.transaction():
        old = _contact(conn, contact_id)
        conn.execute("UPDATE customer_contacts SET deleted_at = now(), is_primary = FALSE WHERE contact_id = %s", (contact_id,))
        audit(conn, request, user, 'DELETE', 'customer_contacts', contact_id, old=old)


@router.post('/crm/customers/{customer_id}/interactions', status_code=201, summary='บันทึกประวัติการติดต่อ')
def add_interaction(customer_id: int, body: InteractionIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                    user: CurrentUser = Depends(require_access('crm:create', employee_only=True))):
    at = body.interacted_at or now
    if at.tzinfo is None:
        raise HTTPException(422, 'interacted_at ต้องระบุเขตเวลา เช่น 2026-11-30T10:00:00+07:00')
    if at > now:
        raise HTTPException(422, 'บันทึกการติดต่อล่วงหน้าไม่ได้')
    with map_db_errors(), conn.transaction():
        _customer(conn, customer_id)
        if body.contact_id is not None and conn.execute("SELECT 1 FROM customer_contacts WHERE contact_id = %s AND customer_id = %s AND deleted_at IS NULL",
                                                        (body.contact_id, customer_id)).fetchone() is None:
            raise HTTPException(422, 'ผู้ติดต่อไม่ได้อยู่ในลูกค้ารายนี้')
        row = conn.execute("""INSERT INTO interaction_logs (customer_id, contact_id, emp_id, interaction_type, subject, detail, interacted_at)
                              VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
                           (customer_id, body.contact_id, user.emp_id, body.interaction_type, body.subject, body.detail, at)).fetchone()
        audit(conn, request, user, 'CREATE', 'interaction_logs', row['interaction_id'], new=row)
    return row


# ---------------- leads ----------------
LEAD_SELECT = """SELECT l.*, e.full_name AS owner_name, c.customer_code AS converted_customer_code
                   FROM leads l LEFT JOIN employees e ON e.emp_id = l.owner_emp_id LEFT JOIN customers c ON c.customer_id = l.converted_customer_id"""


@router.get('/crm/leads', summary='Leads')
def list_leads(status: str | None = Query(default=None, pattern='^(NEW|CONTACTED|QUALIFIED|LOST|CONVERTED)$'),
               conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('crm:view'))):
    sql, params = LEAD_SELECT, {}
    if status:
        sql += ' WHERE l.status = %(s)s'; params['s'] = status
    return conn.execute(sql + ' ORDER BY l.created_at DESC, l.lead_id DESC', params).fetchall()


@router.post('/crm/leads', status_code=201, summary='เพิ่ม Lead')
def create_lead(body: LeadIn, request: Request, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access('crm:create'))):
    with map_db_errors(), conn.transaction():
        _active_emp(conn, body.owner_emp_id)
        lid = conn.execute("""INSERT INTO leads (company_name, contact_name, email, phone, source, owner_emp_id)
                              VALUES (%(company_name)s, %(contact_name)s, %(email)s, %(phone)s, %(source)s, %(owner)s) RETURNING lead_id""",
                           {**body.model_dump(), 'owner': body.owner_emp_id or user.emp_id}).fetchone()['lead_id']
        audit(conn, request, user, 'CREATE', 'leads', lid, new=body.model_dump())
    return conn.execute(LEAD_SELECT + ' WHERE l.lead_id = %s', (lid,)).fetchone()


def _lead(conn: psycopg.Connection, lead_id: int) -> dict:
    row = conn.execute("SELECT * FROM leads WHERE lead_id = %s FOR UPDATE", (lead_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบ Lead')
    if row['status'] in ('LOST', 'CONVERTED'):
        raise HTTPException(409, f'Lead นี้สิ้นสุดแล้ว ({row["status"]})')
    return row


@router.patch('/crm/leads/{lead_id}', summary='อัปเดต Lead (NEW -> CONTACTED -> QUALIFIED หรือ LOST)')
def update_lead(lead_id: int, body: LeadPatch, request: Request, conn: psycopg.Connection = Depends(get_conn),
                user: CurrentUser = Depends(require_access('crm:update'))):
    new = body.model_dump(exclude_unset=True)
    if not new or new.get('status', 1) is None:
        raise HTTPException(422, 'ไม่มีข้อมูลที่จะแก้ไข')
    with map_db_errors(), conn.transaction():
        old = _lead(conn, lead_id)
        if 'status' in new and new['status'] != old['status'] and new['status'] not in LEAD_FLOW[old['status']]:
            raise HTTPException(409, f'เปลี่ยนสถานะ Lead จาก {old["status"]} เป็น {new["status"]} ไม่ได้')
        _active_emp(conn, new.get('owner_emp_id'))
        _apply(conn, 'leads', 'lead_id', lead_id, new)
        audit(conn, request, user, 'UPDATE', 'leads', lead_id, old={k: old[k] for k in new}, new=new)
    return conn.execute(LEAD_SELECT + ' WHERE l.lead_id = %s', (lead_id,)).fetchone()


@router.post('/crm/leads/{lead_id}/convert', status_code=201, summary='แปลง Lead ที่ QUALIFIED เป็นลูกค้า + Opportunity')
def convert_lead(lead_id: int, body: ConvertIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                 user: CurrentUser = Depends(require_access('crm:create'))):
    with map_db_errors(), conn.transaction():
        lead = _lead(conn, lead_id)
        if lead['status'] != 'QUALIFIED':
            raise HTTPException(409, 'แปลงได้เฉพาะ Lead ที่ผ่านการคัดกรองแล้ว (QUALIFIED)')
        if body.customer_id:
            cid = _customer(conn, body.customer_id)['customer_id']
        else:
            code = ledger.next_doc_no(conn, 'customers')
            cid = conn.execute("""INSERT INTO customers (customer_code, company_name, phone, email, status) VALUES (%s, %s, %s, %s, 'PROSPECT')
                                  RETURNING customer_id""", (code, lead['company_name'], lead['phone'], lead['email'])).fetchone()['customer_id']
            if lead['contact_name']:
                conn.execute("INSERT INTO customer_contacts (customer_id, full_name, email, phone, is_primary) VALUES (%s, %s, %s, %s, TRUE)",
                             (cid, lead['contact_name'], lead['email'], lead['phone']))
            audit(conn, request, user, 'CREATE', 'customers', cid, new={'customer_code': code, 'from_lead': lead_id})
        oid = conn.execute("""INSERT INTO opportunities (customer_id, lead_id, title, stage, expected_value, probability_pct, expected_close_date, owner_emp_id)
                              VALUES (%s, %s, %s, 'QUALIFICATION', %s, %s, %s, %s) RETURNING opportunity_id""",
                           (cid, lead_id, body.title, to_baht(body.expected_value), body.probability_pct, body.expected_close_date,
                            lead['owner_emp_id'] or user.emp_id)).fetchone()['opportunity_id']
        conn.execute("UPDATE leads SET status = 'CONVERTED', converted_customer_id = %s WHERE lead_id = %s", (cid, lead_id))
        audit(conn, request, user, 'CONVERT', 'leads', lead_id, old={'status': 'QUALIFIED'}, new={'status': 'CONVERTED', 'customer_id': cid, 'opportunity_id': oid})
    return {'lead': conn.execute(LEAD_SELECT + ' WHERE l.lead_id = %s', (lead_id,)).fetchone(), 'customer_id': cid, 'opportunity_id': oid}


# ---------------- opportunities / pipeline ----------------
OPP_SELECT = """SELECT o.*, c.company_name AS customer_name, e.full_name AS owner_name FROM opportunities o
                  JOIN customers c ON c.customer_id = o.customer_id LEFT JOIN employees e ON e.emp_id = o.owner_emp_id"""


@router.get('/crm/opportunities', summary='Opportunities + สรุป Sales Pipeline ตามขั้น (มูลค่าคาดการณ์และมูลค่าถ่วงน้ำหนักโอกาสปิดการขาย)')
def pipeline(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('crm:view'))):
    rows = conn.execute(OPP_SELECT + ' ORDER BY o.expected_close_date NULLS LAST, o.opportunity_id').fetchall()
    for r in rows:
        r['weighted_value'] = weighted(r['expected_value'], r['probability_pct'])
    stages = []
    for s in STAGES:
        items = [r for r in rows if r['stage'] == s]
        stages.append({'stage': s, 'count': len(items), 'expected_value': sum(r['expected_value'] for r in items),
                       'weighted_value': sum(r['weighted_value'] for r in items)})
    open_rows = [r for r in rows if r['stage'] not in ('WON', 'LOST')]
    return {'opportunities': rows, 'stages': stages, 'open_expected_value': sum(r['expected_value'] for r in open_rows),
            'open_weighted_value': sum(r['weighted_value'] for r in open_rows)}


@router.post('/crm/opportunities', status_code=201, summary='เพิ่ม Opportunity')
def create_opportunity(body: OpportunityIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                       user: CurrentUser = Depends(require_access('crm:create'))):
    with map_db_errors(), conn.transaction():
        _customer(conn, body.customer_id)
        _active_emp(conn, body.owner_emp_id)
        oid = conn.execute("""INSERT INTO opportunities (customer_id, title, stage, expected_value, probability_pct, expected_close_date, owner_emp_id)
                              VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING opportunity_id""",
                           (body.customer_id, body.title, body.stage, to_baht(body.expected_value), body.probability_pct, body.expected_close_date,
                            body.owner_emp_id or user.emp_id)).fetchone()['opportunity_id']
        audit(conn, request, user, 'CREATE', 'opportunities', oid, new=body.model_dump())
    return conn.execute(OPP_SELECT + ' WHERE o.opportunity_id = %s', (oid,)).fetchone()


@router.patch('/crm/opportunities/{opportunity_id}', summary='อัปเดต Opportunity (ย้ายขั้นใน Pipeline)')
def update_opportunity(opportunity_id: int, body: OpportunityPatch, request: Request, conn: psycopg.Connection = Depends(get_conn),
                       user: CurrentUser = Depends(require_access('crm:update'))):
    new = body.model_dump(exclude_unset=True)
    if not new or any(new.get(k, 1) is None for k in ('title', 'stage', 'expected_value', 'probability_pct')):
        raise HTTPException(422, 'ไม่มีข้อมูลที่จะแก้ไข หรือส่งค่าว่างในช่องบังคับ')
    with map_db_errors(), conn.transaction():
        old = conn.execute("SELECT * FROM opportunities WHERE opportunity_id = %s FOR UPDATE", (opportunity_id,)).fetchone()
        if old is None:
            raise HTTPException(404, 'ไม่พบ Opportunity')
        if old['stage'] in ('WON', 'LOST'):
            raise HTTPException(409, f'Opportunity ปิดแล้ว ({old["stage"]}) แก้ไขไม่ได้')
        if 'expected_value' in new:
            new['expected_value'] = to_baht(new['expected_value'])
        if new.get('stage') == 'WON':
            new['probability_pct'] = 100
        elif new.get('stage') == 'LOST':
            new['probability_pct'] = 0
        _active_emp(conn, new.get('owner_emp_id'))
        _apply(conn, 'opportunities', 'opportunity_id', opportunity_id, new)
        audit(conn, request, user, 'UPDATE', 'opportunities', opportunity_id, old={k: old[k] for k in new}, new=new)
    row = conn.execute(OPP_SELECT + ' WHERE o.opportunity_id = %s', (opportunity_id,)).fetchone()
    row['weighted_value'] = weighted(row['expected_value'], row['probability_pct'])
    return row


@router.get('/crm/services', summary='รายการสินค้าและบริการ (services_catalog)')
def services(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('crm:view'))):
    return conn.execute("SELECT * FROM services_catalog WHERE is_active ORDER BY service_code").fetchall()


# ---------------- quotations ----------------
QUOTE_SELECT = """SELECT q.*, c.company_name AS customer_name, e.full_name AS created_by_name, o.title AS opportunity_title,
                         ar.status AS approval_status, ar.current_step_order
                    FROM quotations q JOIN customers c ON c.customer_id = q.customer_id
                    LEFT JOIN employees e ON e.emp_id = q.created_by_emp_id LEFT JOIN opportunities o ON o.opportunity_id = q.opportunity_id
                    LEFT JOIN approval_requests ar ON ar.approval_request_id = q.approval_request_id"""


def _with_totals(conn: psycopg.Connection, q: dict, items: list[dict] | None = None) -> dict:
    items = items if items is not None else conn.execute(
        """SELECT i.*, s.service_code FROM quotation_items i LEFT JOIN services_catalog s ON s.service_id = i.service_id
            WHERE i.quotation_id = %s ORDER BY i.quotation_item_id""", (q['quotation_id'],)).fetchall()
    for i in items:
        i['line_total'] = line_total(i['quantity'], i['unit_price'])
    q.update(quote_totals(items, ledger.vat_rate(conn)))
    q['items'] = items
    q['editable'] = q['status'] == 'DRAFT' and q.get('approval_status') != 'PENDING'
    return q


def _quotation(conn: psycopg.Connection, qid: int) -> dict:
    row = conn.execute(QUOTE_SELECT + ' WHERE q.quotation_id = %s', (qid,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบใบเสนอราคา')
    return _with_totals(conn, row)


@router.get('/crm/quotations', summary='ใบเสนอราคา (พร้อมยอดรวม VAT)')
def list_quotations(status: str | None = Query(default=None, pattern='^(DRAFT|SENT|ACCEPTED|REJECTED|EXPIRED)$'),
                    conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('crm:view'))):
    sql, params = QUOTE_SELECT, {}
    if status:
        sql += ' WHERE q.status = %(s)s'; params['s'] = status
    return [_with_totals(conn, q) for q in conn.execute(sql + ' ORDER BY q.issue_date DESC, q.quotation_id DESC', params).fetchall()]


@router.get('/crm/quotations/{quotation_id}', summary='ใบเสนอราคา 1 ใบ')
def get_quotation(quotation_id: int, conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('crm:view'))):
    return _quotation(conn, quotation_id)


def _prepare_items(conn: psycopg.Connection, items: list[QuoteItemIn]) -> list[dict]:
    out = []
    for n, it in enumerate(items, 1):
        price = it.unit_price
        if it.service_id is not None:
            svc = conn.execute("SELECT unit_price, is_active FROM services_catalog WHERE service_id = %s", (it.service_id,)).fetchone()
            if svc is None or not svc['is_active']:
                raise HTTPException(422, f'บรรทัดที่ {n}: ไม่พบบริการ service_id = {it.service_id}')
            price = svc['unit_price'] if price is None else price
        if price is None:
            raise HTTPException(422, f'บรรทัดที่ {n}: ต้องระบุ unit_price เมื่อไม่ได้เลือกบริการจากรายการ')
        out.append({'service_id': it.service_id, 'description': it.description, 'quantity': it.quantity, 'unit_price': to_baht(price)})
    return out


def _check_opportunity(conn: psycopg.Connection, opp_id: int | None, customer_id: int) -> None:
    if opp_id is not None:
        o = conn.execute("SELECT customer_id FROM opportunities WHERE opportunity_id = %s", (opp_id,)).fetchone()
        if o is None or o['customer_id'] != customer_id:
            raise HTTPException(422, 'Opportunity ต้องเป็นของลูกค้ารายเดียวกับใบเสนอราคา')


def _write_items(conn: psycopg.Connection, qid: int, items: list[dict]) -> None:
    conn.execute("DELETE FROM quotation_items WHERE quotation_id = %s", (qid,))
    for it in items:
        conn.execute("INSERT INTO quotation_items (quotation_id, service_id, description, quantity, unit_price) VALUES (%s, %s, %s, %s, %s)",
                     (qid, it['service_id'], it['description'], it['quantity'], it['unit_price']))


@router.post('/crm/quotations', status_code=201, summary='สร้างใบเสนอราคา (DRAFT)')
def create_quotation(body: QuotationIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                     user: CurrentUser = Depends(require_access('crm:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        _customer(conn, body.customer_id)
        _check_opportunity(conn, body.opportunity_id, body.customer_id)
        items = _prepare_items(conn, body.items)
        no = ledger.next_doc_no(conn, 'quotations', body.issue_date.year)
        qid = conn.execute("""INSERT INTO quotations (quotation_no, opportunity_id, customer_id, issue_date, valid_until, status, created_by_emp_id)
                              VALUES (%s, %s, %s, %s, %s, 'DRAFT', %s) RETURNING quotation_id""",
                           (no, body.opportunity_id, body.customer_id, body.issue_date, body.valid_until, user.emp_id)).fetchone()['quotation_id']
        _write_items(conn, qid, items)
        q = _quotation(conn, qid)
        audit(conn, request, user, 'CREATE', 'quotations', no, new={'customer_id': body.customer_id, 'items': len(items),
                                                                  'subtotal': q['subtotal'], 'total_amount': q['total_amount']})
    return q


def _lock_quotation(conn: psycopg.Connection, qid: int) -> dict:
    row = conn.execute("""SELECT q.*, ar.status AS approval_status FROM quotations q
                            LEFT JOIN approval_requests ar ON ar.approval_request_id = q.approval_request_id
                           WHERE q.quotation_id = %s FOR UPDATE OF q""", (qid,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบใบเสนอราคา')
    return row


@router.put('/crm/quotations/{quotation_id}', summary='แก้ไขใบเสนอราคา (เฉพาะ DRAFT ที่ไม่ได้รออนุมัติ)')
def update_quotation(quotation_id: int, body: QuotationIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                     user: CurrentUser = Depends(require_access('crm:update'))):
    with map_db_errors(), conn.transaction():
        old = _lock_quotation(conn, quotation_id)
        if old['status'] != 'DRAFT' or old['approval_status'] == 'PENDING':
            raise HTTPException(409, 'แก้ไขได้เฉพาะใบเสนอราคาร่างที่ยังไม่ได้ส่งอนุมัติ')
        if body.customer_id != old['customer_id']:
            raise HTTPException(422, 'เปลี่ยนลูกค้าของใบเสนอราคาไม่ได้ ให้สร้างใบใหม่')
        _check_opportunity(conn, body.opportunity_id, body.customer_id)
        before = _quotation(conn, quotation_id)
        items = _prepare_items(conn, body.items)
        conn.execute("UPDATE quotations SET opportunity_id = %s, issue_date = %s, valid_until = %s WHERE quotation_id = %s",
                     (body.opportunity_id, body.issue_date, body.valid_until, quotation_id))
        _write_items(conn, quotation_id, items)
        q = _quotation(conn, quotation_id)
        audit(conn, request, user, 'UPDATE', 'quotations', old['quotation_no'], old={'subtotal': before['subtotal'], 'items': len(before['items'])},
              new={'subtotal': q['subtotal'], 'items': len(items)})
    return q


@router.post('/crm/quotations/{quotation_id}/submit', summary='ส่งใบเสนอราคาเข้า Workflow อนุมัติ (QUOTATION)')
def submit_quotation(quotation_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                     user: CurrentUser = Depends(require_access('crm:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        q = _lock_quotation(conn, quotation_id)
        if q['status'] != 'DRAFT' or q['approval_status'] == 'PENDING':
            raise HTTPException(409, 'ส่งอนุมัติได้เฉพาะใบเสนอราคาร่างที่ยังไม่ได้รออนุมัติ')
        if not conn.execute("SELECT 1 FROM quotation_items WHERE quotation_id = %s", (quotation_id,)).fetchone():
            raise HTTPException(409, 'ใบเสนอราคาไม่มีรายการ')
        existing = q['approval_request_id'] if q['approval_status'] == 'RETURNED' else None
        rid = workflow.submit(conn, request, user, 'QUOTATION', 'quotations', quotation_id, note=q['quotation_no'], existing_request_id=existing)
        conn.execute("UPDATE quotations SET approval_request_id = %s WHERE quotation_id = %s", (rid, quotation_id))
    return _quotation(conn, quotation_id)


@router.post('/crm/quotations/{quotation_id}/result', summary='บันทึกผลจากลูกค้า (SENT -> ACCEPTED / REJECTED / EXPIRED)')
def quotation_result(quotation_id: int, body: QuoteResult, request: Request, conn: psycopg.Connection = Depends(get_conn),
                     user: CurrentUser = Depends(require_access('crm:update'))):
    with map_db_errors(), conn.transaction():
        q = _lock_quotation(conn, quotation_id)
        if q['status'] != 'SENT':
            raise HTTPException(409, 'บันทึกผลได้เฉพาะใบเสนอราคาที่ส่งลูกค้าแล้ว (SENT ผ่านการอนุมัติ)')
        conn.execute("UPDATE quotations SET status = %s WHERE quotation_id = %s", (body.status, quotation_id))
        if body.status == 'ACCEPTED' and q['opportunity_id']:
            conn.execute("""UPDATE opportunities SET stage = 'WON', probability_pct = 100
                             WHERE opportunity_id = %s AND stage NOT IN ('WON','LOST')""", (q['opportunity_id'],))
        audit(conn, request, user, 'UPDATE', 'quotations', q['quotation_no'], old={'status': 'SENT'}, new={'status': body.status})
    return _quotation(conn, quotation_id)


# ---------------- contracts ----------------
CONTRACT_SELECT = """SELECT k.*, c.company_name AS customer_name, q.quotation_no, p.project_name FROM contracts k
                       JOIN customers c ON c.customer_id = k.customer_id LEFT JOIN quotations q ON q.quotation_id = k.quotation_id
                       LEFT JOIN projects p ON p.project_id = k.project_id"""


@router.get('/crm/contracts', summary='สัญญา')
def list_contracts(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('crm:view'))):
    return conn.execute(CONTRACT_SELECT + ' ORDER BY k.start_date DESC, k.contract_id DESC').fetchall()


@router.post('/crm/contracts', status_code=201, summary='สร้างสัญญา (อ้างใบเสนอราคาที่ลูกค้ายอมรับได้)')
def create_contract(body: ContractIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                    user: CurrentUser = Depends(require_access('crm:create'))):
    with map_db_errors(), conn.transaction():
        _customer(conn, body.customer_id)
        value = to_baht(body.contract_value) if body.contract_value is not None else None
        if body.quotation_id is not None:
            q = conn.execute("SELECT customer_id, status FROM quotations WHERE quotation_id = %s", (body.quotation_id,)).fetchone()
            if q is None or q['customer_id'] != body.customer_id:
                raise HTTPException(422, 'ใบเสนอราคาต้องเป็นของลูกค้ารายเดียวกับสัญญา')
            if q['status'] != 'ACCEPTED':
                raise HTTPException(409, 'สร้างสัญญาได้จากใบเสนอราคาที่ลูกค้ายอมรับแล้ว (ACCEPTED) เท่านั้น')
            if value is None:
                value = _quotation(conn, body.quotation_id)['subtotal']
        if value is None:
            raise HTTPException(422, 'ต้องระบุ contract_value เมื่อไม่ได้อ้างใบเสนอราคา')
        if body.project_id is not None:
            p = conn.execute("SELECT customer_id FROM projects WHERE project_id = %s AND deleted_at IS NULL", (body.project_id,)).fetchone()
            if p is None or p['customer_id'] != body.customer_id:
                raise HTTPException(422, 'โครงการต้องเป็นของลูกค้ารายเดียวกับสัญญา')
        no = ledger.next_doc_no(conn, 'contracts', body.start_date.year)
        kid = conn.execute("""INSERT INTO contracts (contract_no, customer_id, project_id, quotation_id, start_date, end_date, contract_value, status)
                              VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING contract_id""",
                           (no, body.customer_id, body.project_id, body.quotation_id, body.start_date, body.end_date, value, body.status)).fetchone()['contract_id']
        audit(conn, request, user, 'CREATE', 'contracts', no, new={**body.model_dump(), 'contract_value': value})
    return conn.execute(CONTRACT_SELECT + ' WHERE k.contract_id = %s', (kid,)).fetchone()


@router.patch('/crm/contracts/{contract_id}', summary='เปลี่ยนสถานะ/วันสิ้นสุดสัญญา (DRAFT -> ACTIVE -> COMPLETED / TERMINATED)')
def update_contract(contract_id: int, body: ContractPatch, request: Request, conn: psycopg.Connection = Depends(get_conn),
                    user: CurrentUser = Depends(require_access('crm:update'))):
    new = body.model_dump(exclude_unset=True)
    if not new or new.get('status', 1) is None or new.get('contract_value', 1) is None:
        raise HTTPException(422, 'ไม่มีข้อมูลที่จะแก้ไข')
    with map_db_errors(), conn.transaction():
        old = conn.execute("SELECT * FROM contracts WHERE contract_id = %s FOR UPDATE", (contract_id,)).fetchone()
        if old is None:
            raise HTTPException(404, 'ไม่พบสัญญา')
        if old['status'] in ('COMPLETED', 'TERMINATED'):
            raise HTTPException(409, f'สัญญาสิ้นสุดแล้ว ({old["status"]}) แก้ไขไม่ได้')
        if 'status' in new and new['status'] != old['status'] and new['status'] not in CONTRACT_FLOW[old['status']]:
            raise HTTPException(409, f'เปลี่ยนสถานะสัญญาจาก {old["status"]} เป็น {new["status"]} ไม่ได้')
        if 'contract_value' in new:
            if old['status'] != 'DRAFT':
                raise HTTPException(409, 'แก้มูลค่าสัญญาได้เฉพาะสัญญาร่าง')
            new['contract_value'] = to_baht(new['contract_value'])
        end = new.get('end_date', old['end_date'])
        if end and end < old['start_date']:
            raise HTTPException(422, 'end_date ต้องไม่ก่อน start_date')
        _apply(conn, 'contracts', 'contract_id', contract_id, new)
        audit(conn, request, user, 'UPDATE', 'contracts', old['contract_no'], old={k: old[k] for k in new}, new=new)
    return conn.execute(CONTRACT_SELECT + ' WHERE k.contract_id = %s', (contract_id,)).fetchone()
