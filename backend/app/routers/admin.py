"""ผู้ดูแลระบบ: Audit Log, ประวัติเข้าสู่ระบบ, บัญชีผู้ใช้ และการกำหนด Role

สิทธิ์
- audit:view          ดู audit_logs และ login_history
- admin_user:view     ดูบัญชีผู้ใช้และ Role
- admin_user:update   ปลดล็อก / ปิด / เปิดบัญชี (ปิดบัญชีแล้วเพิกถอน session ทันที)
- admin_role:update   กำหนด Role ของบัญชี
- admin_user:create   สร้างบัญชีใหม่ (ต้องมี admin_role:update ด้วยเพราะเป็นการกำหนด Role ไปพร้อมกัน)
- รีเซ็ตรหัสผ่าน ใช้ admin_user:update (ตั้ง hash ใหม่ ปลดล็อก และเพิกถอน session เดิมทั้งหมดของบัญชีนั้น)
รหัสผ่าน: hash ด้วย security.hash_password (PBKDF2-SHA256 ชุดเดียวกับการเข้าสู่ระบบ) ไม่เก็บ/ไม่บันทึกรหัสผ่านดิบใน Audit Log
กติกาป้องกัน
- ห้ามแก้บัญชีของตนเอง (กันผู้ดูแลล็อกตัวเองออกหรือเพิ่มสิทธิ์ตัวเอง)
- เฉพาะ SUPER_ADMIN ให้/ถอด Role SUPER_ADMIN หรือ SYSTEM_ADMIN และแก้บัญชีที่เป็น SUPER_ADMIN ได้
- บัญชีลูกค้ามีได้เฉพาะ Role CUSTOMER และบัญชีพนักงานห้ามมี Role CUSTOMER
- เปิดบัญชีของพนักงานที่พ้นสภาพไม่ได้
"""
from __future__ import annotations

from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import ConfigDict, Field

from ..audit import audit
from ..db import get_conn
from ..errors import map_db_errors
from ..schemas import Strict
from ..security import CurrentUser, hash_password, require_access

router = APIRouter(tags=['admin'])
PRIVILEGED = {'SUPER_ADMIN', 'SYSTEM_ADMIN'}
USERNAME_RE = r'^[a-z0-9][a-z0-9._-]{2,49}$'          # ตัวพิมพ์เล็ก ตัวเลข . _ - ยาว 3-50 (ไม่มีช่องว่าง/อักขระพิเศษที่ใช้แทรกคำสั่งได้)


class RolesIn(Strict):
    role_codes: list[str] = Field(min_length=1, max_length=10)


def password_problem(password: str, username: str) -> str | None:
    """เกณฑ์รหัสผ่านของระบบ: 8-128 ตัวอักษร มีทั้งตัวอักษรและตัวเลข ไม่มีช่องว่างหัวท้าย และไม่มีชื่อผู้ใช้อยู่ในรหัสผ่าน"""
    if len(password) < 8:
        return 'รหัสผ่านต้องมีอย่างน้อย 8 ตัวอักษร'
    if len(password) > 128:
        return 'รหัสผ่านยาวเกิน 128 ตัวอักษร'
    if password != password.strip():
        return 'รหัสผ่านต้องไม่ขึ้นต้นหรือลงท้ายด้วยช่องว่าง'
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        return 'รหัสผ่านต้องมีทั้งตัวอักษรและตัวเลข'
    if username and username.lower() in password.lower():
        return 'รหัสผ่านต้องไม่มีชื่อผู้ใช้อยู่ในรหัสผ่าน'
    return None


class UserCreateIn(Strict):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)     # ห้ามตัดช่องว่างของรหัสผ่านเงียบ ๆ (ตรวจและปฏิเสธแทน)
    username: str = Field(min_length=3, max_length=50, pattern=USERNAME_RE)
    password: str = Field(min_length=8, max_length=128)
    emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')
    customer_id: int | None = Field(default=None, ge=1)
    role_codes: list[str] = Field(min_length=1, max_length=10)


class PasswordResetIn(Strict):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)
    password: str = Field(min_length=8, max_length=128)


def _esc(q: str) -> str:
    return '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


@router.get('/admin/audit-logs', summary='Audit Log (append-only)')
def audit_logs(entity_table: str | None = Query(default=None, max_length=60, pattern=r'^[a-z_]+$'), action: str | None = Query(default=None, max_length=30),
               username: str | None = Query(default=None, max_length=50), date_from: date | None = None, date_to: date | None = None,
               limit: int = Query(default=200, ge=1, le=1000), conn: psycopg.Connection = Depends(get_conn),
               _: CurrentUser = Depends(require_access('audit:view'))):
    sql, params = """SELECT a.audit_id, a.created_at, a.action, a.entity_table, a.entity_id, a.old_data, a.new_data, host(a.ip_address) AS ip_address,
                            u.username FROM audit_logs a LEFT JOIN users u ON u.user_id = a.user_id WHERE TRUE""", {}
    for key, cond, val in (('t', 'a.entity_table = %(t)s', entity_table), ('a', 'a.action = %(a)s', action and action.upper()),
                           ('u', r"u.username ILIKE %(u)s ESCAPE '\'", username and _esc(username)),
                           ('f', "a.created_at >= %(f)s::date", date_from), ('to', "a.created_at < %(to)s::date + 1", date_to)):
        if val:
            sql += ' AND ' + cond; params[key] = val
    params['lim'] = limit
    rows = conn.execute(sql + ' ORDER BY a.created_at DESC, a.audit_id DESC LIMIT %(lim)s', params).fetchall()
    tables = [r['entity_table'] for r in conn.execute("SELECT DISTINCT entity_table FROM audit_logs ORDER BY 1").fetchall()]
    return {'rows': rows, 'tables': tables}


@router.get('/admin/login-history', summary='ประวัติการเข้าสู่ระบบ (สำเร็จ/ล้มเหลว)')
def login_history(username: str | None = Query(default=None, max_length=50), success: bool | None = None,
                  limit: int = Query(default=200, ge=1, le=1000), conn: psycopg.Connection = Depends(get_conn),
                  _: CurrentUser = Depends(require_access('audit:view'))):
    sql, params = """SELECT login_id, logged_at, username_tried, success, host(ip_address) AS ip_address, user_agent FROM login_history WHERE TRUE""", {}
    if username:
        sql += r" AND username_tried ILIKE %(u)s ESCAPE '\'"; params['u'] = _esc(username)
    if success is not None:
        sql += ' AND success = %(s)s'; params['s'] = success
    params['lim'] = limit
    rows = conn.execute(sql + ' ORDER BY logged_at DESC, login_id DESC LIMIT %(lim)s', params).fetchall()
    failed24 = conn.execute("SELECT count(*)::int AS n FROM login_history WHERE NOT success AND logged_at > now() - interval '24 hours'").fetchone()['n']
    return {'rows': rows, 'failed_last_24h': failed24}


USER_SELECT = """SELECT u.user_id, u.username, u.emp_id, u.customer_id, COALESCE(e.full_name, c.company_name) AS display_name, d.dept_name,
                        e.status AS employee_status, u.is_active, u.deactivated_at, u.failed_login_count, u.last_login_at,
                        (u.locked_until IS NOT NULL AND u.locked_until > now()) AS is_locked, u.locked_until,
                        COALESCE(array_agg(r.role_code ORDER BY r.role_code) FILTER (WHERE r.role_code IS NOT NULL), '{}') AS roles
                   FROM users u LEFT JOIN employees e ON e.emp_id = u.emp_id LEFT JOIN departments d ON d.dept_id = e.dept_id
                   LEFT JOIN customers c ON c.customer_id = u.customer_id LEFT JOIN user_roles ur ON ur.user_id = u.user_id
                   LEFT JOIN roles r ON r.role_id = ur.role_id"""


@router.get('/admin/users', summary='บัญชีผู้ใช้ทั้งหมดพร้อม Role และสถานะล็อก')
def users(q: str | None = Query(default=None, max_length=100), role: str | None = Query(default=None, pattern=r'^[A-Z_]{2,30}$'),
          status: str | None = Query(default=None, pattern='^(active|inactive|locked)$'),
          conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('admin_user:view'))):
    sql, params = USER_SELECT + ' WHERE TRUE', {}
    if q:
        sql += r" AND (u.username ILIKE %(q)s ESCAPE '\' OR e.full_name ILIKE %(q)s ESCAPE '\' OR u.emp_id ILIKE %(q)s ESCAPE '\')"; params['q'] = _esc(q)
    if status == 'active':
        sql += ' AND u.is_active'
    elif status == 'inactive':
        sql += ' AND NOT u.is_active'
    elif status == 'locked':
        sql += ' AND u.locked_until > now()'
    sql += ' GROUP BY u.user_id, e.full_name, c.company_name, d.dept_name, e.status'
    if role:
        sql += ' HAVING %(role)s = ANY(array_agg(r.role_code))'; params['role'] = role
    rows = conn.execute(sql + ' ORDER BY u.customer_id NULLS FIRST, u.emp_id, u.username', params).fetchall()
    roles = conn.execute("""SELECT r.role_code, r.role_name_th, r.role_name_en, count(rp.permission_id)::int AS permissions,
                                   (SELECT count(*) FROM user_roles ur WHERE ur.role_id = r.role_id)::int AS users
                              FROM roles r LEFT JOIN role_permissions rp ON rp.role_id = r.role_id GROUP BY r.role_id ORDER BY r.role_id""").fetchall()
    return {'users': rows, 'roles': roles}


def _one_user(conn: psycopg.Connection, user_id: int) -> dict:
    return conn.execute(USER_SELECT + ' WHERE u.user_id = %s GROUP BY u.user_id, e.full_name, c.company_name, d.dept_name, e.status', (user_id,)).fetchone()


@router.get('/admin/users/options', summary='ตัวเลือกสำหรับฟอร์มสร้างบัญชี: พนักงานที่ยังไม่มีบัญชี ลูกค้า และ Role')
def user_options(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('admin_user:create'))):
    employees = conn.execute("""SELECT e.emp_id, e.full_name, d.dept_name, p.position_name, e.status FROM employees e
                                  JOIN departments d ON d.dept_id = e.dept_id JOIN positions p ON p.position_id = e.position_id
                                 WHERE e.deleted_at IS NULL AND e.status <> 'TERMINATED'
                                   AND NOT EXISTS (SELECT 1 FROM users u WHERE u.emp_id = e.emp_id) ORDER BY e.emp_id""").fetchall()
    customers = conn.execute("""SELECT c.customer_id, c.customer_code, c.company_name,
                                       (SELECT count(*) FROM users u WHERE u.customer_id = c.customer_id)::int AS accounts
                                  FROM customers c WHERE c.deleted_at IS NULL ORDER BY c.customer_code""").fetchall()
    roles = conn.execute("SELECT role_code, role_name_th, role_name_en FROM roles ORDER BY role_id").fetchall()
    return {'employees': employees, 'customers': customers, 'roles': roles}


@router.post('/admin/users', status_code=201, summary='สร้างบัญชีผู้ใช้ใหม่ (ผูกพนักงานหรือลูกค้าอย่างใดอย่างหนึ่ง) พร้อม Role เริ่มต้น')
def create_user(body: UserCreateIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                actor: CurrentUser = Depends(require_access('admin_user:create'))):
    if not actor.can('admin_role:update'):
        raise HTTPException(403, 'ต้องมีสิทธิ์ admin_role:update เพื่อกำหนด Role ให้บัญชีใหม่')
    if (body.emp_id is None) == (body.customer_id is None):
        raise HTTPException(422, 'เลือกผูกบัญชีกับพนักงาน หรือ ลูกค้า อย่างใดอย่างหนึ่งเท่านั้น')
    problem = password_problem(body.password, body.username)
    if problem:
        raise HTTPException(422, problem)
    wanted = sorted(set(body.role_codes))
    if body.customer_id and wanted != ['CUSTOMER']:
        raise HTTPException(422, 'บัญชีลูกค้ามีได้เฉพาะ Role CUSTOMER')
    if body.emp_id and 'CUSTOMER' in wanted:
        raise HTTPException(422, 'บัญชีพนักงานกำหนด Role CUSTOMER ไม่ได้')
    if set(wanted) & PRIVILEGED and 'SUPER_ADMIN' not in actor.roles:
        raise HTTPException(403, f'เฉพาะ SUPER_ADMIN ให้ Role {", ".join(sorted(set(wanted) & PRIVILEGED))} ได้')
    password_hash = hash_password(body.password)          # hash ก่อนเปิด transaction (PBKDF2 ใช้เวลา ไม่ถือล็อกนาน)
    with map_db_errors(), conn.transaction():
        found = {r['role_code']: r['role_id'] for r in conn.execute("SELECT role_id, role_code FROM roles WHERE role_code = ANY(%s)", (wanted,)).fetchall()}
        missing = set(wanted) - set(found)
        if missing:
            raise HTTPException(422, f'ไม่พบ Role: {", ".join(sorted(missing))}')
        if conn.execute("SELECT 1 FROM users WHERE lower(username) = lower(%s)", (body.username,)).fetchone():
            raise HTTPException(409, f'ชื่อผู้ใช้ {body.username} ถูกใช้แล้ว')
        if body.emp_id:
            emp = conn.execute("SELECT status, deleted_at FROM employees WHERE emp_id = %s FOR SHARE", (body.emp_id,)).fetchone()
            if emp is None or emp['deleted_at'] is not None:
                raise HTTPException(422, f'ไม่พบพนักงาน {body.emp_id}')
            if emp['status'] == 'TERMINATED':
                raise HTTPException(409, f'พนักงาน {body.emp_id} พ้นสภาพแล้ว สร้างบัญชีไม่ได้')
            if conn.execute("SELECT 1 FROM users WHERE emp_id = %s", (body.emp_id,)).fetchone():
                raise HTTPException(409, f'พนักงาน {body.emp_id} มีบัญชีผู้ใช้อยู่แล้ว')
        else:
            cust = conn.execute("SELECT deleted_at FROM customers WHERE customer_id = %s FOR SHARE", (body.customer_id,)).fetchone()
            if cust is None or cust['deleted_at'] is not None:
                raise HTTPException(422, f'ไม่พบลูกค้า #{body.customer_id}')
        user_id = conn.execute("INSERT INTO users (username, password_hash, emp_id, customer_id) VALUES (%s, %s, %s, %s) RETURNING user_id",
                               (body.username, password_hash, body.emp_id, body.customer_id)).fetchone()['user_id']
        for code in wanted:
            conn.execute("INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s)", (user_id, found[code]))
        audit(conn, request, actor, 'CREATE', 'users', body.username,           # ไม่บันทึกรหัสผ่านหรือ hash
              new={'user_id': user_id, 'username': body.username, 'emp_id': body.emp_id, 'customer_id': body.customer_id, 'roles': wanted})
    return _one_user(conn, user_id)


@router.post('/admin/users/{user_id}/reset-password', summary='ตั้งรหัสผ่านใหม่ให้บัญชี ปลดล็อก และเพิกถอน session เดิม')
def reset_password(user_id: int, body: PasswordResetIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   actor: CurrentUser = Depends(require_access('admin_user:update'))):
    with map_db_errors(), conn.transaction():
        t = _target(conn, actor, user_id)
        problem = password_problem(body.password, t['username'])
        if problem:
            raise HTTPException(422, problem)
        conn.execute("UPDATE users SET password_hash = %s, failed_login_count = 0, locked_until = NULL WHERE user_id = %s",
                     (hash_password(body.password), user_id))
        revoked = conn.execute("UPDATE user_sessions SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL", (user_id,)).rowcount
        audit(conn, request, actor, 'RESET_PASSWORD', 'users', t['username'],
              old={'is_locked': t['is_locked'], 'failed_login_count': t['failed_login_count']},
              new={'password': 'changed', 'is_locked': False, 'failed_login_count': 0, 'sessions_revoked': revoked})
    return _one_user(conn, user_id)


def _target(conn: psycopg.Connection, actor: CurrentUser, user_id: int) -> dict:
    row = conn.execute(USER_SELECT + ' WHERE u.user_id = %s GROUP BY u.user_id, e.full_name, c.company_name, d.dept_name, e.status', (user_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบบัญชีผู้ใช้')
    if row['user_id'] == actor.user_id:
        raise HTTPException(403, 'แก้ไขบัญชีของตนเองไม่ได้ (ให้ผู้ดูแลคนอื่นดำเนินการ)')
    if 'SUPER_ADMIN' in row['roles'] and 'SUPER_ADMIN' not in actor.roles:
        raise HTTPException(403, 'เฉพาะ SUPER_ADMIN แก้ไขบัญชี SUPER_ADMIN ได้')
    conn.execute("SELECT 1 FROM users WHERE user_id = %s FOR UPDATE", (user_id,))
    return row


@router.put('/admin/users/{user_id}/roles', summary='กำหนด Role ของบัญชี (แทนที่ทั้งชุด)')
def set_roles(user_id: int, body: RolesIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
              actor: CurrentUser = Depends(require_access('admin_role:update'))):
    wanted = sorted(set(body.role_codes))
    with map_db_errors(), conn.transaction():
        t = _target(conn, actor, user_id)
        found = {r['role_code']: r['role_id'] for r in conn.execute("SELECT role_id, role_code FROM roles WHERE role_code = ANY(%s)", (wanted,)).fetchall()}
        missing = set(wanted) - set(found)
        if missing:
            raise HTTPException(422, f'ไม่พบ Role: {", ".join(sorted(missing))}')
        changed_priv = (set(wanted) ^ set(t['roles'])) & PRIVILEGED
        if changed_priv and 'SUPER_ADMIN' not in actor.roles:
            raise HTTPException(403, f'เฉพาะ SUPER_ADMIN ให้หรือถอด Role {", ".join(sorted(changed_priv))} ได้')
        if t['customer_id'] and wanted != ['CUSTOMER']:
            raise HTTPException(422, 'บัญชีลูกค้ามีได้เฉพาะ Role CUSTOMER')
        if t['emp_id'] and 'CUSTOMER' in wanted:
            raise HTTPException(422, 'บัญชีพนักงานกำหนด Role CUSTOMER ไม่ได้')
        conn.execute("DELETE FROM user_roles WHERE user_id = %s", (user_id,))
        for code in wanted:
            conn.execute("INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s)", (user_id, found[code]))
        audit(conn, request, actor, 'SET_ROLES', 'users', t['username'], old={'roles': t['roles']}, new={'roles': wanted})
    return conn.execute(USER_SELECT + ' WHERE u.user_id = %s GROUP BY u.user_id, e.full_name, c.company_name, d.dept_name, e.status', (user_id,)).fetchone()


@router.post('/admin/users/{user_id}/unlock', summary='ปลดล็อกบัญชีที่ใส่รหัสผ่านผิดเกินกำหนด')
def unlock(user_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), actor: CurrentUser = Depends(require_access('admin_user:update'))):
    with map_db_errors(), conn.transaction():
        t = _target(conn, actor, user_id)
        if not t['is_locked'] and not t['failed_login_count']:
            raise HTTPException(409, 'บัญชีนี้ไม่ได้ถูกล็อก')
        conn.execute("UPDATE users SET failed_login_count = 0, locked_until = NULL WHERE user_id = %s", (user_id,))
        audit(conn, request, actor, 'UNLOCK', 'users', t['username'], old={'failed_login_count': t['failed_login_count'], 'locked_until': t['locked_until']},
              new={'failed_login_count': 0, 'locked_until': None})
    return conn.execute(USER_SELECT + ' WHERE u.user_id = %s GROUP BY u.user_id, e.full_name, c.company_name, d.dept_name, e.status', (user_id,)).fetchone()


@router.post('/admin/users/{user_id}/deactivate', summary='ปิดบัญชี (soft) และเพิกถอน session ทั้งหมดของบัญชีนั้น')
def deactivate(user_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), actor: CurrentUser = Depends(require_access('admin_user:update'))):
    with map_db_errors(), conn.transaction():
        t = _target(conn, actor, user_id)
        if not t['is_active']:
            raise HTTPException(409, 'บัญชีนี้ถูกปิดอยู่แล้ว')
        conn.execute("UPDATE users SET is_active = FALSE, deactivated_at = now() WHERE user_id = %s", (user_id,))
        revoked = conn.execute("UPDATE user_sessions SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL", (user_id,)).rowcount
        audit(conn, request, actor, 'DEACTIVATE', 'users', t['username'], old={'is_active': True}, new={'is_active': False, 'sessions_revoked': revoked})
    return conn.execute(USER_SELECT + ' WHERE u.user_id = %s GROUP BY u.user_id, e.full_name, c.company_name, d.dept_name, e.status', (user_id,)).fetchone()


@router.post('/admin/users/{user_id}/activate', summary='เปิดบัญชีอีกครั้ง')
def activate(user_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), actor: CurrentUser = Depends(require_access('admin_user:update'))):
    with map_db_errors(), conn.transaction():
        t = _target(conn, actor, user_id)
        if t['is_active']:
            raise HTTPException(409, 'บัญชีนี้เปิดใช้งานอยู่แล้ว')
        if t['employee_status'] == 'TERMINATED':
            raise HTTPException(409, 'พนักงานพ้นสภาพแล้ว เปิดบัญชีไม่ได้')
        conn.execute("UPDATE users SET is_active = TRUE, deactivated_at = NULL, failed_login_count = 0, locked_until = NULL WHERE user_id = %s", (user_id,))
        audit(conn, request, actor, 'ACTIVATE', 'users', t['username'], old={'is_active': False}, new={'is_active': True})
    return conn.execute(USER_SELECT + ' WHERE u.user_id = %s GROUP BY u.user_id, e.full_name, c.company_name, d.dept_name, e.status', (user_id,)).fetchone()
