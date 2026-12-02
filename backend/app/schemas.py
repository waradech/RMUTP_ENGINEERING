"""Pydantic models ของ API แกน Mini-ERP (ชื่อฟิลด์หลักตรงกับสไลด์อาจารย์)"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

EMP_ID = r'^E[0-9]{3,6}$'
PROJECT_ID = r'^P[0-9]{3,6}$'
EmploymentType = Literal['FULL_TIME', 'CONTRACT', 'PART_TIME', 'INTERN']
ProjectStatus = Literal['PLANNING', 'ACTIVE', 'ON_HOLD', 'COMPLETED', 'CANCELLED']


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


# ---------------- employees ----------------
class EmployeeCreate(Strict):
    emp_id: str = Field(pattern=EMP_ID, examples=['E056'])
    full_name: str = Field(min_length=1, max_length=150)
    position: str = Field(min_length=1, max_length=100, description='ชื่อตำแหน่ง เช่น "Senior Developer" (Backend แมปเป็น position_id)')
    dept_id: int = Field(gt=0)
    hire_date: date
    employment_type: EmploymentType = 'FULL_TIME'
    supervisor_emp_id: str | None = Field(default=None, pattern=EMP_ID)
    email: str | None = Field(default=None, max_length=150, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    phone: str | None = Field(default=None, max_length=30)


class EmployeeOut(BaseModel):
    emp_id: str
    full_name: str
    position: str
    department: str
    dept_id: int
    hire_date: date
    employment_type: str
    status: str
    supervisor_emp_id: str | None = None
    email: str | None = None
    phone: str | None = None
    profile_image_path: str | None = Field(default=None, description="พาธที่บันทึกในฐานข้อมูล เช่น 'avatars/E001.svg'")
    profile_image_url: str | None = Field(default=None, description='URL สำหรับแสดงรูป (null = ไม่มีรูปหรือไฟล์หาย ให้ใช้รูปสำรอง)')


# ---------------- salaries ----------------
class SalaryCreate(Strict):
    base_salary: Decimal = Field(gt=0, description='บาท ปัดเป็นบาทเต็มด้วย ROUND_HALF_UP ก่อนบันทึก')
    effective_date: date
    reason: str | None = Field(default=None, max_length=200)


class SalaryOut(BaseModel):
    salary_id: int
    emp_id: str
    base_salary: int
    effective_date: date
    reason: str | None = None


# ---------------- projects ----------------
class ProjectCreate(Strict):
    project_id: str = Field(pattern=PROJECT_ID, examples=['P011'])
    project_name: str = Field(min_length=1, max_length=200)
    project_value: Decimal = Field(ge=0)
    description: str | None = None
    customer_id: int | None = Field(default=None, gt=0)
    manager_emp_id: str | None = Field(default=None, pattern=EMP_ID)
    budget_amount: Decimal | None = Field(default=None, ge=0)
    start_date: date | None = None
    end_date: date | None = None
    status: ProjectStatus = 'ACTIVE'

    @model_validator(mode='after')
    def check_dates(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError('end_date ต้องไม่ก่อน start_date')
        return self


class ProjectOut(BaseModel):
    project_id: str
    project_name: str
    project_value: int
    customer_id: int | None = None
    manager_emp_id: str | None = None
    budget_amount: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    status: str


class MemberCreate(Strict):
    emp_id: str = Field(pattern=EMP_ID)
    role: str = Field(min_length=1, max_length=60)
    allocation_pct: int = Field(default=100, ge=1, le=100)
    assigned_date: date | None = Field(default=None, description='ไม่ระบุ = วันนี้ (เวลาไทย)')


class MemberOut(BaseModel):
    assignment_id: int
    project_id: str
    emp_id: str
    role: str
    allocation_pct: int
    assigned_date: date
    end_date: date | None = None
    employee_open_allocation_pct: int


class ProjectListItem(ProjectOut):
    customer_name: str | None = None
    manager_name: str | None = None
    active_members: int
    is_late: bool


class ProjectMember(BaseModel):
    assignment_id: int
    emp_id: str
    full_name: str
    role: str
    allocation_pct: int
    assigned_date: date
    end_date: date | None = None
    profile_image_path: str | None = None
    profile_image_url: str | None = None


class ProjectDetail(ProjectListItem):
    description: str | None = None
    progress_pct: int
    members: list[ProjectMember]


class ProjectStatusUpdate(Strict):
    status: ProjectStatus


class ProjectStatusOut(BaseModel):
    project_id: str
    old_status: str
    status: str
    closed_assignments: int = Field(description='จำนวนการมอบหมายที่ระบบปิด end_date ให้อัตโนมัติ (H2 ข้อ ข)')


class CustomerOption(BaseModel):
    customer_id: int
    customer_code: str
    company_name: str
    status: str


class DepartmentOut(BaseModel):
    dept_id: int
    dept_code: str
    dept_name: str
    active_employees: int


class PositionOut(BaseModel):
    position_id: int
    position_name: str
    level_no: int


# ---------------- summary (5 ฟิลด์ตามสไลด์เท่านั้น) ----------------
class SummaryProject(BaseModel):
    model_config = ConfigDict(extra='forbid')
    project_id: str
    project_name: str
    role: str
    value: int


class SummaryOut(BaseModel):
    model_config = ConfigDict(extra='forbid')
    emp_id: str
    full_name: str
    base_salary: int | None
    projects: list[SummaryProject]
    total_project_value: int


# ---------------- auth ----------------
class LoginIn(Strict):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = 'bearer'
    csrf_token: str
    expires_at: str
    username: str
    roles: list[str]


class MeOut(BaseModel):
    user_id: int
    username: str
    display_name: str
    emp_id: str | None
    customer_id: int | None
    roles: list[str]
    permissions: list[str]
