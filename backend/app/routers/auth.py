"""เข้าสู่ระบบ / ออกจากระบบ / ข้อมูลผู้ใช้ปัจจุบัน"""
from __future__ import annotations

import secrets

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..audit import client_ip
from ..config import Settings, get_settings
from ..db import get_conn
from ..schemas import LoginIn, MeOut, TokenOut
from ..security import SESSION_COOKIE, CurrentUser, dummy_verify, get_current_user, new_token, request_token, token_hash, verify_password

router = APIRouter(prefix='/auth', tags=['auth'])


@router.post('/login', response_model=TokenOut)
def login(body: LoginIn, request: Request, response: Response, conn: psycopg.Connection = Depends(get_conn),
          settings: Settings = Depends(get_settings)):
    ip, agent = client_ip(request), (request.headers.get('user-agent') or '')[:300]
    result: TokenOut | None = None
    token = None
    failure = 'ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง'
    # บันทึกผลทุกครั้ง (login_history, failed_login_count) แล้วค่อยตอบ error หลัง transaction จบ เพื่อไม่ให้ประวัติถูก rollback
    with conn.transaction():
        u = conn.execute(
            """SELECT user_id, username, password_hash, is_active, failed_login_count,
                      (locked_until IS NOT NULL AND locked_until > now()) AS locked
                 FROM users WHERE lower(username) = lower(%s) FOR UPDATE""", (body.username,)).fetchone()
        ok = False
        if u is None:
            dummy_verify(body.password)
        elif not u['is_active']:
            failure = 'บัญชีนี้ถูกปิดการใช้งาน'
        elif u['locked']:
            failure = 'บัญชีถูกล็อกชั่วคราวเพราะเข้าสู่ระบบผิดหลายครั้ง'
        elif verify_password(body.password, u['password_hash']):
            ok = True
        else:
            conn.execute(
                """UPDATE users SET failed_login_count = failed_login_count + 1,
                          locked_until = CASE WHEN failed_login_count + 1 >= %(max)s THEN now() + make_interval(mins => %(lock)s) END
                    WHERE user_id = %(uid)s""",
                {'max': settings.login_max_attempts, 'lock': settings.login_lock_minutes, 'uid': u['user_id']})
        conn.execute("INSERT INTO login_history (user_id, username_tried, success, ip_address, user_agent) VALUES (%s, %s, %s, %s, %s)",
                     (u['user_id'] if u else None, body.username[:50], ok, ip, agent))
        if ok:
            token, thash = new_token()
            csrf = secrets.token_hex(32)
            conn.execute("UPDATE users SET failed_login_count = 0, locked_until = NULL, last_login_at = now() WHERE user_id = %s", (u['user_id'],))
            s = conn.execute(
                """INSERT INTO user_sessions (token_hash, user_id, csrf_token, expires_at)
                   VALUES (%s, %s, %s, now() + make_interval(mins => %s)) RETURNING expires_at""",
                (thash, u['user_id'], csrf, settings.session_ttl_minutes)).fetchone()
            roles = [r['role_code'] for r in conn.execute(
                "SELECT r.role_code FROM user_roles ur JOIN roles r USING (role_id) WHERE ur.user_id = %s ORDER BY r.role_id", (u['user_id'],))]
            result = TokenOut(access_token=token, csrf_token=csrf, expires_at=s['expires_at'].isoformat(), username=u['username'], roles=roles)
    if result is None:
        raise HTTPException(401, failure, headers={'WWW-Authenticate': 'Bearer'})
    # หน้าเว็บใช้ cookie แบบ HttpOnly (JavaScript อ่านไม่ได้); API client ใช้ access_token ใน body ได้เหมือนเดิม
    # secure=False เพราะระบบสาธิตรันผ่าน http://127.0.0.1 (ถ้าขึ้น https ให้ตั้งเป็น True)
    response.set_cookie(SESSION_COOKIE, token, max_age=settings.session_ttl_minutes * 60, httponly=True, samesite='lax', secure=False, path='/')
    return result


@router.post('/logout', status_code=204)
def logout(request: Request, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(get_current_user)):
    token, _ = request_token(request)
    with conn.transaction():
        conn.execute("UPDATE user_sessions SET revoked_at = now() WHERE token_hash = %s AND revoked_at IS NULL", (token_hash(token),))
    resp = Response(status_code=204)
    resp.delete_cookie(SESSION_COOKIE, path='/')
    return resp


@router.get('/me', response_model=MeOut)
def me(user: CurrentUser = Depends(get_current_user)):
    return MeOut(user_id=user.user_id, username=user.username, display_name=user.display_name, emp_id=user.emp_id,
                 customer_id=user.customer_id, roles=sorted(user.roles), permissions=sorted(user.permissions))
