"""หน้าเว็บ (Jinja2)

- หน้าเว็บอยู่ใต้ /app/... แยกจาก JSON API
- เมนูจัดเป็นกลุ่มตามโมดูล และแสดงเฉพาะเมนูที่บัญชีมีสิทธิ์ (ซ่อนเมนูเป็นแค่ความสะดวก: ทุกหน้าตรวจสิทธิ์ที่ server และ API ตรวจซ้ำทุกคำขอ)
- บัญชีลูกค้า (users.customer_id) เห็นเฉพาะกลุ่ม Customer Portal และเปิดหน้าภายในบริษัทไม่ได้
- เปิดครบทุกโมดูล (16 โมดูล + Customer Portal) หน้า portal-* ใช้ template เดียวกัน (portal.html) แยกแท็บตาม key
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from ..db import get_conn
from ..security import CurrentUser, optional_user

APP_DIR = Path(__file__).resolve().parents[1]
FRONTEND_TEMPLATES = APP_DIR.parents[1] / 'frontend' / 'templates'      # partials ที่ใช้ร่วม เช่น partials/icons.html (ไอคอน SVG)
templates = Jinja2Templates(directory=[str(APP_DIR / 'templates'), str(FRONTEND_TEMPLATES)])
router = APIRouter(include_in_schema=False)
DEFAULT_PAGE = '/app/summary'


@dataclass(frozen=True)
class Page:
    key: str
    th: str
    en: str
    perm: str | tuple[str, ...] | None   # None = ไม่ต้องมีสิทธิ์เฉพาะ / tuple = มีอย่างน้อย 1 สิทธิ์
    employee_only: bool = False          # ต้องเป็นบัญชีพนักงาน
    customer: bool = False               # หน้า Customer Portal (เฉพาะบัญชีลูกค้า)
    template: str | None = None          # ไม่ระบุ = <key>.html

    @property
    def path(self) -> str:
        return f'/app/{self.key}'

    @property
    def perms(self) -> tuple[str, ...]:
        return () if self.perm is None else ((self.perm,) if isinstance(self.perm, str) else self.perm)

    def allowed(self, user: CurrentUser) -> bool:
        if self.customer != bool(user.customer_id):
            return False
        if self.employee_only and not user.emp_id:
            return False
        return not self.perms or any(user.can(p) for p in self.perms)

    @property
    def required(self) -> str:
        return ' หรือ '.join(self.perms) or ('บัญชีพนักงาน' if self.employee_only else 'เข้าสู่ระบบ')


# (หัวข้อไทย, หัวข้ออังกฤษ, หน้า) — ครบ 16 โมดูล + Customer Portal
NAV_GROUPS: list[tuple[str, str, list[Page]]] = [
    ('ผู้บริหาร', 'Executive', [
        Page('dashboard', 'Executive Dashboard', 'ภาพรวมบริษัท', 'dashboard:report', employee_only=True),
    ]),
    ('แกน Mini-ERP', 'Core', [
        Page('summary', 'สรุปข้อมูลพนักงาน', 'Employee Summary', 'salary:view'),
        Page('employees', 'พนักงานและเงินเดือน', 'Employees & Salary', 'employee:view'),
        Page('projects', 'โครงการและการมอบหมาย', 'Projects & Assignments', 'project:view'),
    ]),
    ('บุคคลและเวลาทำงาน', 'HRM · Attendance · Leave', [
        Page('hr', 'ประวัติตำแหน่งและแผนก', 'Position & Department History', 'employee:view', employee_only=True),
        Page('attendance', 'ลงเวลาเข้า-ออกงาน', 'Attendance (Simulated GPS)', 'attendance:view', employee_only=True),
        Page('leave', 'การลาและวันลาคงเหลือ', 'Leave & Balance', 'leave:view', employee_only=True),
    ]),
    ('โครงการ ขาย และการเงิน', 'Projects · CRM · Finance', [
        Page('project-work', 'งานในโครงการ', 'Milestones · Tasks · Timesheets', 'task:view', employee_only=True),
        Page('crm', 'ลูกค้าและการขาย', 'CRM & Sales', 'crm:view', employee_only=True),
        Page('finance', 'บัญชีและการเงิน', 'Accounting & Finance', 'finance:view', employee_only=True),
    ]),
    ('จัดซื้อ คลัง และทรัพย์สิน', 'Procurement · Inventory · Assets', [
        Page('procurement', 'จัดซื้อ', 'PR · PO · Goods Receipt', ('procurement:view', 'procurement:create'), employee_only=True),
        Page('inventory', 'คลังสินค้า', 'Stock · Movements · Counts', 'inventory:view', employee_only=True),
        Page('assets', 'ทรัพย์สิน', 'Assets · Maintenance · Transfers', 'asset:view', employee_only=True),
    ]),
    ('Workflow และเอกสาร', 'Approvals · Documents', [
        Page('approvals', 'กล่องงานอนุมัติ', 'Approval Inbox', None, employee_only=True),
        Page('expenses', 'เบิกค่าใช้จ่ายของฉัน', 'My Expense Claims', None, employee_only=True),
        Page('documents', 'เอกสาร', 'Documents & Versions', 'document:view', employee_only=True),
    ]),
    ('บริการและการสื่อสาร', 'Helpdesk · Communications', [
        Page('helpdesk', 'Helpdesk', 'IT Support Tickets', 'helpdesk:view', employee_only=True),
        Page('communications', 'ประกาศและแจ้งเตือน', 'Announcements · Notifications', None, employee_only=True),
    ]),
    ('เงินเดือน (จำลอง)', 'Payroll Simulator', [
        Page('payroll', 'รอบเงินเดือนและค่าตั้ง', 'Payroll Runs & Rates', 'payroll:view', employee_only=True),
        Page('payslips', 'สลิปเงินเดือนของฉัน', 'My Payslips', None, employee_only=True),
    ]),
    ('รายงานและผู้ดูแลระบบ', 'Reports · Administration', [
        Page('reports', 'รายงาน', 'Reports & CSV Export', 'report:view', employee_only=True),
        Page('admin', 'ผู้ดูแลระบบ', 'Users · Roles · Audit Log', ('admin_user:view', 'audit:view'), employee_only=True),
    ]),
    ('Customer Portal', 'สำหรับลูกค้า', [
        Page('portal', 'บริษัทของฉัน', 'My Company', 'portal:view', customer=True, template='portal.html'),
        Page('portal-projects', 'โครงการและสัญญา', 'Projects & Contracts', 'portal:view', customer=True, template='portal.html'),
        Page('portal-quotations', 'ใบเสนอราคา', 'Quotations', 'portal:view', customer=True, template='portal.html'),
        Page('portal-invoices', 'ใบแจ้งหนี้และใบเสร็จ', 'Invoices & Receipts', 'portal:view', customer=True, template='portal.html'),
        Page('portal-tickets', 'คำร้องและ Ticket', 'Requests & Tickets', 'portal:view', customer=True, template='portal.html'),
    ]),
]
PAGES: dict[str, Page] = {p.key: p for _, _, items in NAV_GROUPS for p in items}

# ไอคอน (ชื่อ symbol ใน frontend/templates/partials/icons.html) ของกลุ่มเมนูและแต่ละหน้า
GROUP_ICONS = {'ผู้บริหาร': 'trend', 'แกน Mini-ERP': 'layers', 'บุคคลและเวลาทำงาน': 'idcard', 'โครงการ ขาย และการเงิน': 'briefcase',
               'จัดซื้อ คลัง และทรัพย์สิน': 'cart', 'Workflow และเอกสาร': 'flow', 'บริการและการสื่อสาร': 'message',
               'เงินเดือน (จำลอง)': 'banknote', 'รายงานและผู้ดูแลระบบ': 'shield', 'Customer Portal': 'building'}
PAGE_ICONS = {'dashboard': 'grid', 'summary': 'idcard', 'employees': 'users', 'projects': 'folder', 'hr': 'history', 'attendance': 'clock',
              'leave': 'calendar', 'project-work': 'kanban', 'crm': 'briefcase', 'finance': 'coins', 'procurement': 'cart', 'inventory': 'box',
              'assets': 'monitor', 'approvals': 'approve', 'expenses': 'receipt', 'documents': 'file', 'helpdesk': 'headset',
              'communications': 'megaphone', 'payroll': 'banknote', 'payslips': 'receipt', 'reports': 'chart', 'admin': 'shield',
              'portal': 'building', 'portal-projects': 'folder', 'portal-quotations': 'file', 'portal-invoices': 'receipt', 'portal-tickets': 'message'}


def safe_next(target: str | None) -> str:
    """อนุญาตเฉพาะ path ภายในระบบ (กัน open redirect เช่น //evil.example หรือ https://...)"""
    if not target or not target.startswith('/') or target.startswith('//') or '\\' in target or '://' in target:
        return DEFAULT_PAGE
    return target


def page_user(request: Request, conn: psycopg.Connection = Depends(get_conn)) -> CurrentUser | None:
    return optional_user(request, conn)


def nav_for(user: CurrentUser, active: str) -> list[dict]:
    groups = []
    for th, en, items in NAV_GROUPS:
        links = [dict(key=p.key, path=p.path, th=p.th, en=p.en, active=p.key == active, icon=PAGE_ICONS.get(p.key, 'arrow'))
                 for p in items if p.allowed(user)]
        if links:
            groups.append(dict(th=th, en=en, links=links, icon=GROUP_ICONS.get(th, 'grid'), active=any(link['active'] for link in links)))
    return groups


def _render(request: Request, user: CurrentUser, page: Page, status_code: int = 200):
    template = 'page_denied.html' if status_code == 403 else (page.template or f'{page.key}.html')
    return templates.TemplateResponse(request, template, {
        'user': user, 'active': page.key, 'nav': nav_for(user, page.key), 'page_th': page.th, 'page_en': page.en,
        'required_perm': page.required, 'is_customer': bool(user.customer_id),
        'can': {p: True for p in sorted(user.permissions)},
    }, status_code=status_code)


def _page(page: Page):
    def handler(request: Request, user: CurrentUser | None = Depends(page_user)):
        if user is None:
            return RedirectResponse(f'/login?next={quote(safe_next(request.url.path + ("?" + request.url.query if request.url.query else "")), safe="/?=&")}', 303)
        if page.allowed(user):
            return _render(request, user, page)
        portal = first_page(user)
        if user.customer_id and portal != page.path and any(p.path == portal and p.allowed(user) for p in PAGES.values()):
            return RedirectResponse(portal, 303)          # บัญชีลูกค้าเปิดหน้าภายใน -> กลับไป Customer Portal
        return _render(request, user, page, 403)
    handler.__name__ = f'page_{page.key.replace("-", "_")}'
    return handler


for _page_def in PAGES.values():
    router.add_api_route(_page_def.path, _page(_page_def), methods=['GET'])


def first_page(user: CurrentUser) -> str:
    return next((p.path for p in PAGES.values() if p.allowed(user) and p.key != 'dashboard'),
                next((p.path for p in PAGES.values() if p.allowed(user)), DEFAULT_PAGE))


@router.get('/')
def root(user: CurrentUser | None = Depends(page_user)):
    if user is None:
        return RedirectResponse('/login', 303)
    return RedirectResponse(first_page(user), 303)


@router.get('/login')
def login_page(request: Request, next: str | None = None, user: CurrentUser | None = Depends(page_user)):
    target = safe_next(next)
    if user is not None:
        return RedirectResponse(target, 303)
    return templates.TemplateResponse(request, 'login.html', {'next': target})
