"""RMUTP ENGINEERING ERP API + หน้าเว็บ (ระบบจำลองเพื่อการศึกษา)

รัน (จากโฟลเดอร์รากของโปรเจกต์):
    .venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
หน้าเว็บ: http://127.0.0.1:8000/   เอกสาร API อัตโนมัติ: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import psycopg
from fastapi import Depends, FastAPI, Request
from fastapi.staticfiles import StaticFiles

from . import media
from .db import get_conn
from .routers import (admin, approvals, assets, attendance, auth, communications, crm, dashboard, documents, employees, finance, helpdesk, hr,
                      inventory, leave, pages, payroll, portal, procurement, project_work, projects, reports)
from .routers.pages import APP_DIR

app = FastAPI(
    title='RMUTP ENGINEERING ERP API',
    version='1.0.0',
    description='ระบบ ERP จำลองเพื่อการศึกษา (ข้อมูลสมมติทั้งหมด ไม่ใช่ระบบสำหรับใช้งานจริง)',
)
app.mount('/static', StaticFiles(directory=str(APP_DIR / 'static')), name='static')
app.include_router(auth.router)
app.include_router(employees.router)
app.include_router(projects.router)
app.include_router(hr.router)               # ส่วน B ชุดที่ 1: HRM, ลงเวลา, การลา, Workflow, Payroll
app.include_router(attendance.router)
app.include_router(leave.router)
app.include_router(approvals.router)
app.include_router(payroll.router)
app.include_router(project_work.router)     # ส่วน B ชุดที่ 2: งานในโครงการ, CRM, บัญชีและการเงิน
app.include_router(crm.router)
app.include_router(finance.router)
for _r in (procurement, inventory, assets, documents, helpdesk, communications, portal, admin, dashboard, reports):   # ส่วน B ชุดที่ 3
    app.include_router(_r.router)
app.include_router(pages.router)
app.include_router(media.router)        # /media/... รูปโปรไฟล์จาก frontend/static (ต้องล็อกอิน)

# หน้าเว็บของระบบใช้เฉพาะไฟล์ของตัวเอง (ไม่มี CDN/inline script) จึงใช้ CSP แบบเข้มได้
# /docs ของ FastAPI โหลด Swagger UI จาก CDN จึงยกเว้น
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; "
       "form-action 'self'; frame-ancestors 'none'; base-uri 'self'; object-src 'none'")
CSP_EXEMPT = ('/docs', '/redoc', '/openapi.json')


@app.middleware('http')
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith(CSP_EXEMPT):
        response.headers.setdefault('Content-Security-Policy', CSP)
        response.headers.setdefault('X-Frame-Options', 'DENY')
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('Referrer-Policy', 'same-origin')
    if request.url.path.startswith(('/app', '/auth', '/employees', '/projects', '/departments', '/positions', '/customers',
                                       '/attendance', '/leave', '/approvals', '/payroll', '/crm', '/finance', '/timesheets',
                                       '/tasks', '/milestones', '/work', '/procurement', '/inventory', '/assets',
                                       '/documents', '/helpdesk', '/announcements', '/notifications', '/portal', '/admin', '/dashboard', '/reports')):
        response.headers.setdefault('Cache-Control', 'no-store')
    elif request.url.path.startswith('/static/'):
        # JS/CSS/รูปของระบบ: ให้เบราว์เซอร์ถามเซิร์ฟเวอร์ทุกครั้ง (ใช้ ETag ตอบ 304 ได้) กันใช้ไฟล์รุ่นเก่าจาก heuristic cache
        # (เคยทำให้ HTML รุ่นใหม่ทำงานกับ api.js/admin.js รุ่นเก่า ปุ่มกดแล้วไม่ทำงาน)
        response.headers.setdefault('Cache-Control', 'no-cache')
    return response


@app.get('/health', tags=['system'], summary='ตรวจการเชื่อมต่อฐานข้อมูลและเขตเวลา')
def health(conn: psycopg.Connection = Depends(get_conn)):
    row = conn.execute("SELECT current_database() AS database, current_setting('TimeZone') AS timezone, "
                       "current_setting('client_encoding') AS client_encoding, CURRENT_DATE AS today").fetchone()
    return {'status': 'ok', **row}
