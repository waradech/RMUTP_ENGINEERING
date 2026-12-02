"""ยืนยันตัวตนและสิทธิ์

- รหัสผ่าน: PBKDF2-SHA256 รูปแบบ `pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>` (ตรงกับ sql/demo_data.sql) ใช้ hashlib ของ stdlib
- Session: token สุ่ม 32 ไบต์ ฐานข้อมูลเก็บเฉพาะ SHA-256 ของ token (user_sessions.token_hash)
- ช่องทางส่ง token 2 แบบ
  1) `Authorization: Bearer <token>`: สำหรับ API client และ pytest (browser ไม่ส่งให้อัตโนมัติ จึงไม่เสี่ยง CSRF)
  2) cookie `rmutp_session` (HttpOnly, SameSite=Lax): สำหรับหน้าเว็บ คำขอที่เปลี่ยนข้อมูล (POST/PUT/PATCH/DELETE)
     ต้องส่ง header `X-CSRF-Token` ที่ตรงกับ csrf_token ของ session (CSRF Protection ตาม MASTER_PROMPT ข้อ 11)
- RBAC: สิทธิ์มาจาก user_roles -> role_permissions -> permissions และตรวจที่ Backend ทุกครั้ง
- CORE_API_REQUIRE_AUTH=false ปิดการบังคับล็อกอินของ API แกน (เพื่อสาธิตตามสไลด์เท่านั้น)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field

import psycopg
from fastapi import Depends, HTTPException, Request

from .config import Settings, get_settings
from .db import get_conn

PBKDF2_ALGO = 'pbkdf2_sha256'
PBKDF2_ITERATIONS = 600_000
SESSION_COOKIE = 'rmutp_session'
CSRF_HEADER = 'X-CSRF-Token'
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}
_DUMMY_HASH = None


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return f'{PBKDF2_ALGO}${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}'


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_b64, hash_b64 = stored.split('$')
        if algo != PBKDF2_ALGO:
            return False
        salt, expected = base64.b64decode(salt_b64, validate=True), base64.b64decode(hash_b64, validate=True)
        dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk, expected)


def dummy_verify(password: str) -> None:
    """ใช้เวลาเท่าการตรวจรหัสผ่านจริงเมื่อไม่พบ username (ลดการเดาว่ามีบัญชีนี้หรือไม่จากเวลาตอบกลับ)"""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password('dummy-password')
    verify_password(password, _DUMMY_HASH)


def new_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


@dataclass
class CurrentUser:
    user_id: int
    username: str
    emp_id: str | None
    customer_id: int | None
    display_name: str
    csrf_token: str
    via_cookie: bool = False
    roles: set[str] = field(default_factory=set)
    permissions: set[str] = field(default_factory=set)

    def can(self, perm_code: str) -> bool:
        return perm_code in self.permissions


def load_user_from_token(conn: psycopg.Connection, token: str) -> CurrentUser | None:
    row = conn.execute(
        """SELECT u.user_id, u.username, u.emp_id, u.customer_id, s.csrf_token,
                  COALESCE(e.full_name, c.company_name, u.username) AS display_name
             FROM user_sessions s
             JOIN users u ON u.user_id = s.user_id
             LEFT JOIN employees e ON e.emp_id = u.emp_id
             LEFT JOIN customers c ON c.customer_id = u.customer_id
            WHERE s.token_hash = %s AND s.revoked_at IS NULL AND s.expires_at > now() AND u.is_active""",
        (token_hash(token),)).fetchone()
    if row is None:
        return None
    perms = conn.execute(
        """SELECT r.role_code, p.perm_code
             FROM user_roles ur JOIN roles r ON r.role_id = ur.role_id
             LEFT JOIN role_permissions rp ON rp.role_id = r.role_id
             LEFT JOIN permissions p ON p.permission_id = rp.permission_id
            WHERE ur.user_id = %s""", (row['user_id'],)).fetchall()
    return CurrentUser(row['user_id'], row['username'], row['emp_id'], row['customer_id'], row['display_name'], row['csrf_token'],
                       roles={p['role_code'] for p in perms}, permissions={p['perm_code'] for p in perms if p['perm_code']})


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(' ')
    return value.strip() if scheme.lower() == 'bearer' and value.strip() else None


def request_token(request: Request) -> tuple[str | None, bool]:
    """คืน (token, มาจาก cookie หรือไม่) โดย Bearer header มีลำดับก่อน cookie"""
    bearer = _bearer(request.headers.get('authorization'))
    if bearer:
        return bearer, False
    cookie = request.cookies.get(SESSION_COOKIE)
    return (cookie, True) if cookie else (None, False)


def optional_user(request: Request, conn: psycopg.Connection) -> CurrentUser | None:
    token, via_cookie = request_token(request)
    user = load_user_from_token(conn, token) if token else None
    if user is not None:
        user.via_cookie = via_cookie
    return user


def _unauthorized() -> HTTPException:
    return HTTPException(401, 'ต้องเข้าสู่ระบบก่อน (token ไม่ถูกต้องหรือหมดอายุ)', headers={'WWW-Authenticate': 'Bearer'})


def enforce_csrf(request: Request, user: CurrentUser) -> None:
    if user.via_cookie and request.method.upper() not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER) or ''
        if not hmac.compare_digest(sent, user.csrf_token):
            raise HTTPException(403, 'CSRF token ไม่ถูกต้อง (คำขอที่ใช้ session cookie ต้องส่ง X-CSRF-Token)')


def get_current_user(request: Request, conn: psycopg.Connection = Depends(get_conn)) -> CurrentUser:
    user = optional_user(request, conn)
    if user is None:
        raise _unauthorized()
    enforce_csrf(request, user)
    return user


def require_permission(perm_code: str):
    """Dependency ตรวจสิทธิ์ ถ้า CORE_API_REQUIRE_AUTH=false จะคืน None (ไม่บังคับล็อกอิน)"""
    def dependency(request: Request, conn: psycopg.Connection = Depends(get_conn),
                   settings: Settings = Depends(get_settings)) -> CurrentUser | None:
        if not settings.require_auth:
            return None
        user = get_current_user(request, conn)
        if not user.can(perm_code):
            raise HTTPException(403, f'ไม่มีสิทธิ์ {perm_code}')
        return user
    dependency.__name__ = f'require_{perm_code.replace(":", "_")}'
    return dependency


def require_access(perm_code: str | None = None, employee_only: bool = False):
    """Dependency ของโมดูลเสริม (ส่วน B): บังคับล็อกอินเสมอ ไม่ขึ้นกับ CORE_API_REQUIRE_AUTH
    perm_code = สิทธิ์ที่ต้องมี (None = แค่ล็อกอิน) / employee_only = ต้องเป็นบัญชีพนักงาน (ไม่ใช่บัญชีลูกค้า)"""
    def dependency(request: Request, conn: psycopg.Connection = Depends(get_conn)) -> CurrentUser:
        user = get_current_user(request, conn)
        if employee_only and not user.emp_id:
            raise HTTPException(403, 'ใช้ได้เฉพาะบัญชีพนักงาน')
        if perm_code and not user.can(perm_code):
            raise HTTPException(403, f'ไม่มีสิทธิ์ {perm_code}')
        return user
    dependency.__name__ = f'access_{(perm_code or "login").replace(":", "_")}{"_emp" if employee_only else ""}'
    return dependency
